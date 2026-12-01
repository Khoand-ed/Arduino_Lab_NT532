"""Đánh giá độ chính xác trên tập kiểm tra tách riêng (held-out), có và không có tăng cường dữ liệu.

- Nạp FaceNet 1 lần, tính embedding cho mọi ảnh đã căn chỉnh và cho các ảnh tăng cường của
  từng ảnh (tiền xử lý như facenet.load_data: RGB, prewhiten, crop giữa 160x160).
- Lặp --repeats lần, mỗi lần chia ngẫu nhiên theo từng lớp (--test_ratio, ít nhất 1 ảnh
  train và 1 ảnh test mỗi lớp) rồi huấn luyện SVC(kernel='linear', probability=True) như
  classifier.py trên (a) ảnh train, (b) ảnh train + ảnh tăng cường của CHÍNH ảnh train.
  Ảnh test và ảnh tăng cường của ảnh test không bao giờ dùng để huấn luyện.
- Dự đoán = lớp có xác suất lớn nhất (như classifier.py CLASSIFY); xác suất < --threshold
  thì coi là "Unknown" (cùng quy tắc với server). In thêm độ chính xác theo SVC.predict
  (siêu phẳng, không qua xác suất) để so: khi mỗi lớp quá ít ảnh, xác suất Platt (CV 5 phần
  bên trong SVC) có thể đảo nhãn dù siêu phẳng vẫn phân loại đúng.

Chạy ở thư mục source:
    python src/evaluate.py Dataset/processed Models/20180402-114759.pb --repeats 5 --csv results/eval.csv
"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function

import argparse
import csv
import os
import sys

import numpy as np
import tensorflow as tf
from PIL import Image
from sklearn.svm import SVC

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import facenet  # noqa: E402
from augment import augment_variants, list_classes, load_rgb  # noqa: E402

SETTINGS = [('goc', 'Không tăng cường'), ('aug', 'Có tăng cường')]


def preprocess(img, image_size):
    # Giống facenet.load_data(paths, False, False, image_size)
    if img.shape[0] < image_size or img.shape[1] < image_size:
        img = np.asarray(Image.fromarray(img).resize((image_size, image_size), Image.BILINEAR))
    return facenet.crop(facenet.prewhiten(img), False, image_size)


def embed_all(images, model, image_size, batch_size):
    with tf.Graph().as_default():
        with tf.compat.v1.Session() as sess:
            facenet.load_model(model)
            graph = tf.compat.v1.get_default_graph()
            images_placeholder = graph.get_tensor_by_name('input:0')
            embeddings = graph.get_tensor_by_name('embeddings:0')
            phase_train_placeholder = graph.get_tensor_by_name('phase_train:0')
            out = np.zeros((len(images), embeddings.get_shape()[1]))
            for start in range(0, len(images), batch_size):
                batch = np.stack([preprocess(im, image_size) for im in images[start:start + batch_size]])
                out[start:start + len(batch)] = sess.run(
                    embeddings, feed_dict={images_placeholder: batch, phase_train_placeholder: False})
    return out


def split(labels, test_ratio, rng):
    # Chia theo từng lớp: ít nhất 1 test, ít nhất 1 train
    train_idx, test_idx = [], []
    for c in np.unique(labels):
        idx = rng.permutation(np.where(labels == c)[0])
        n_test = min(max(1, int(round(len(idx) * test_ratio))), len(idx) - 1)
        test_idx.extend(idx[:n_test])
        train_idx.extend(idx[n_test:])
    return np.array(sorted(train_idx)), np.array(sorted(test_idx))


def run_once(x_train, y_train, x_test, seed):
    np.random.seed(seed)  # SVC(probability=True) dùng np.random cho Platt scaling
    model = SVC(kernel='linear', probability=True)
    model.fit(x_train, y_train)
    proba = model.predict_proba(x_test)
    best = np.argmax(proba, axis=1)
    pred = model.classes_[best]
    prob = proba[np.arange(len(best)), best]
    return pred, prob, model.predict(x_test)


def main(args):
    rng_aug = np.random.default_rng(args.seed)
    class_names, labels, images = [], [], []
    for name, paths in list_classes(os.path.expanduser(args.data_dir)):
        if len(paths) < 2:
            print('[!] Bỏ qua lớp "%s": chỉ có %d ảnh (cần >= 2)' % (name, len(paths)))
            continue
        class_names.append(name.replace('_', ' '))
        for p in paths:
            labels.append(len(class_names) - 1)
            images.append(load_rgb(p))
    if len(class_names) < 2:
        sys.exit('Cần ít nhất 2 lớp có >= 2 ảnh để đánh giá')
    labels = np.array(labels)
    n_img, n_cls = len(images), len(class_names)
    print('Lớp: %d (%s) | ảnh: %d | tăng cường: %d ảnh/ảnh gốc'
          % (n_cls, ', '.join(class_names), n_img, args.aug_per_image))

    # Ảnh tăng cường của ảnh i nằm ở aug_owner == i
    aug_images, aug_owner = [], []
    for i, img in enumerate(images):
        for a in augment_variants(img, args.aug_per_image, rng_aug):
            aug_images.append(a)
            aug_owner.append(i)
    aug_owner = np.array(aug_owner, dtype=int)

    print('Tính embedding cho %d ảnh...' % (n_img + len(aug_images)))
    emb = embed_all(images + aug_images, args.model, args.image_size, args.batch_size)
    emb_orig, emb_aug = emb[:n_img], emb[n_img:]

    acc = {k: [] for k, _ in SETTINGS}
    unk = {k: [] for k, _ in SETTINGS}
    acc_thr = {k: [] for k, _ in SETTINGS}
    acc_svm = {k: [] for k, _ in SETTINGS}
    conf = {k: np.zeros((n_cls, n_cls), dtype=int) for k, _ in SETTINGS}
    unk_cnt = {k: np.zeros(n_cls, dtype=int) for k, _ in SETTINGS}
    rows = []
    for r in range(args.repeats):
        seed = args.seed + r
        train_idx, test_idx = split(labels, args.test_ratio, np.random.default_rng(seed))
        y_test = labels[test_idx]
        aug_sel = np.isin(aug_owner, train_idx)
        data = {
            'goc': (emb_orig[train_idx], labels[train_idx]),
            'aug': (np.vstack([emb_orig[train_idx], emb_aug[aug_sel]]),
                    np.concatenate([labels[train_idx], labels[aug_owner[aug_sel]]])),
        }
        line = []
        for key, _ in SETTINGS:
            x_train, y_train = data[key]
            pred, prob, pred_svm = run_once(x_train, y_train, emb_orig[test_idx], seed)
            correct = pred == y_test
            known = prob >= args.threshold
            acc[key].append(correct.mean())
            unk[key].append(1.0 - known.mean())
            acc_thr[key].append((correct & known).mean())
            acc_svm[key].append((pred_svm == y_test).mean())
            for t, p, k in zip(y_test, pred, known):
                conf[key][t, p] += 1
                unk_cnt[key][t] += int(not k)
            rows.append([r + 1, seed, key, len(y_train), len(y_test),
                         '%.4f' % acc[key][-1], '%.4f' % unk[key][-1], '%.4f' % acc_thr[key][-1], '%.4f' % acc_svm[key][-1]])
            line.append('%s %.3f' % (key, acc[key][-1]))
        print('Lần %d (seed %d): train %d, test %d | %s'
              % (r + 1, seed, len(train_idx), len(test_idx), ' | '.join(line)))

    width = max(8, max(len(n) for n in class_names))
    for key, title in SETTINGS:
        print('\n== %s ==' % title)
        print('Độ chính xác: %.1f%% ± %.1f%%  (Unknown ở ngưỡng %.2f: %.1f%%, đúng và >= ngưỡng: %.1f%%)'
              % (100 * np.mean(acc[key]), 100 * np.std(acc[key]), args.threshold,
                 100 * np.mean(unk[key]), 100 * np.mean(acc_thr[key])))
        print('Theo SVC.predict (không qua xác suất): %.1f%% ± %.1f%%'
              % (100 * np.mean(acc_svm[key]), 100 * np.std(acc_svm[key])))
        print('Theo lớp (cộng dồn %d lần):' % args.repeats)
        for c, name in enumerate(class_names):
            total = conf[key][c].sum()
            print('  %-*s %3d/%-3d = %5.1f%%  Unknown %d'
                  % (width, name, conf[key][c, c], total, 100.0 * conf[key][c, c] / total, unk_cnt[key][c]))
        print('Ma trận nhầm lẫn (hàng = thật, cột = dự đoán):')
        print('  %-*s ' % (width, '') + ' '.join('%*s' % (width, n) for n in class_names))
        for c, name in enumerate(class_names):
            print('  %-*s ' % (width, name) + ' '.join('%*d' % (width, v) for v in conf[key][c]))

    if args.csv:
        csv_path = os.path.expanduser(args.csv)
        if os.path.dirname(csv_path):
            os.makedirs(os.path.dirname(csv_path), exist_ok=True)
        with open(csv_path, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['run', 'seed', 'setting', 'n_train', 'n_test', 'accuracy', 'unknown_rate',
                        'accuracy_with_threshold', 'accuracy_svc_predict'])
            w.writerows(rows)
        print('\nĐã lưu kết quả từng lần vào %s' % csv_path)


def parse_arguments(argv):
    parser = argparse.ArgumentParser(description='Đánh giá nhận diện khuôn mặt trên tập test tách riêng')
    parser.add_argument('data_dir', nargs='?', default='Dataset/processed',
                        help='Thư mục ảnh đã căn chỉnh (mỗi lớp 1 thư mục con)')
    parser.add_argument('model', nargs='?', default='Models/20180402-114759.pb',
                        help='Mô hình FaceNet (.pb)')
    parser.add_argument('--test_ratio', type=float, default=0.3, help='Tỉ lệ ảnh test mỗi lớp')
    parser.add_argument('--repeats', type=int, default=5, help='Số lần chia train/test')
    parser.add_argument('--aug_per_image', type=int, default=5, help='Số ảnh tăng cường cho mỗi ảnh train')
    parser.add_argument('--threshold', type=float, default=0.7, help='Ngưỡng xác suất, thấp hơn là Unknown')
    parser.add_argument('--seed', type=int, default=666, help='Seed ngẫu nhiên')
    parser.add_argument('--image_size', type=int, default=160, help='Kích thước ảnh vào FaceNet')
    parser.add_argument('--batch_size', type=int, default=100, help='Số ảnh mỗi lần chạy FaceNet')
    parser.add_argument('--csv', help='Lưu kết quả từng lần ra file CSV')
    return parser.parse_args(argv)


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass
    main(parse_arguments(sys.argv[1:]))
