"""Tăng cường dữ liệu (data augmentation) cho ảnh khuôn mặt ĐÃ CĂN CHỈNH (160x160, RGB).

Các phép biến đổi: lật ngang, đổi độ sáng/độ tương phản/gamma, xoay nhỏ (±12 độ, giữ
kích thước, viền phản chiếu), làm mờ Gaussian nhẹ, thêm nhiễu Gaussian. Có seed nên chạy
lại cho cùng kết quả.

Dùng như module:
    rng = np.random.default_rng(666)
    imgs = augment_image(img, rng)          # mỗi phép 1 ảnh
    imgs = augment_variants(img, 5, rng)    # 5 ảnh, mỗi ảnh tổ hợp ngẫu nhiên vài phép

Dùng từ dòng lệnh (chạy ở thư mục source):
    python src/augment.py Dataset/processed Dataset/processed_aug --per_image 5 --seed 666
Thư mục ra có cùng cấu trúc thư mục lớp, gồm ảnh gốc và ảnh tên_aug1.png ... tên_augN.png,
dùng thẳng cho classifier.py TRAIN.
"""

from __future__ import absolute_import
from __future__ import division
from __future__ import print_function

import argparse
import os
import shutil
import sys

import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

IMAGE_EXTS = ('.png', '.jpg', '.jpeg', '.bmp')
MAX_ANGLE = 12.0


def _rng(rng):
    # Nhận Generator hoặc số nguyên (seed)
    if isinstance(rng, np.random.Generator):
        return rng
    return np.random.default_rng(rng)


def to_rgb_uint8(img):
    # Ảnh xám -> 3 kênh, bỏ kênh alpha
    img = np.asarray(img)
    if img.ndim == 2:
        img = np.stack([img] * 3, axis=-1)
    if img.shape[2] == 4:
        img = img[:, :, :3]
    return img.astype(np.uint8)


def flip(img, rng=None):
    return np.ascontiguousarray(img[:, ::-1, :])


def brightness_contrast(img, rng):
    # Độ sáng, độ tương phản và gamma. Prewhiten của FaceNet triệt tiêu phần lớn thay đổi
    # tuyến tính nên thêm gamma (phi tuyến) để ảnh mới thực sự khác.
    pil = Image.fromarray(img)
    pil = ImageEnhance.Brightness(pil).enhance(rng.uniform(0.7, 1.3))
    pil = ImageEnhance.Contrast(pil).enhance(rng.uniform(0.7, 1.3))
    out = np.asarray(pil).astype(np.float32) / 255.0
    out = np.power(out, rng.uniform(0.75, 1.35))
    return np.clip(out * 255.0 + 0.5, 0, 255).astype(np.uint8)


def rotate(img, rng):
    h, w = img.shape[:2]
    angle = rng.uniform(-MAX_ANGLE, MAX_ANGLE)
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REFLECT_101)


def blur(img, rng):
    pil = Image.fromarray(img).filter(ImageFilter.GaussianBlur(radius=rng.uniform(0.5, 1.2)))
    return np.asarray(pil).astype(np.uint8)


def noise(img, rng):
    out = img.astype(np.float32) + rng.normal(0.0, rng.uniform(3.0, 8.0), img.shape)
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


OPS = [flip, brightness_contrast, rotate, blur, noise]
RANDOM_OPS = [brightness_contrast, rotate, blur, noise]


def augment_image(img_uint8_rgb, rng):
    """Mỗi phép biến đổi cho 1 ảnh (5 ảnh, cùng kích thước, uint8 RGB)."""
    rng = _rng(rng)
    img = to_rgb_uint8(img_uint8_rgb)
    return [op(img, rng) for op in OPS]


def augment_variants(img, n, rng):
    """n ảnh ngẫu nhiên: lật ngang với xác suất 0.5 rồi áp 1-3 phép còn lại theo thứ tự ngẫu nhiên."""
    rng = _rng(rng)
    img = to_rgb_uint8(img)
    out = []
    for _ in range(n):
        aug = flip(img) if rng.random() < 0.5 else img
        k = int(rng.integers(1, 4))
        for i in rng.permutation(len(RANDOM_OPS))[:k]:
            aug = RANDOM_OPS[i](aug, rng)
        out.append(aug)
    return out


def list_classes(data_dir):
    # (tên lớp, [đường dẫn ảnh]) theo thứ tự tên, bỏ file lẻ như bounding_boxes_*.txt
    classes = []
    for name in sorted(os.listdir(data_dir)):
        cls_dir = os.path.join(data_dir, name)
        if not os.path.isdir(cls_dir):
            continue
        paths = [os.path.join(cls_dir, f) for f in sorted(os.listdir(cls_dir))
                 if f.lower().endswith(IMAGE_EXTS)]
        classes.append((name, paths))
    return classes


def load_rgb(path):
    with Image.open(path) as im:
        return np.asarray(im.convert('RGB'))


def main(args):
    in_dir = os.path.abspath(os.path.expanduser(args.input_dir))
    out_dir = os.path.abspath(os.path.expanduser(args.output_dir))
    if not os.path.isdir(in_dir):
        sys.exit('Không thấy thư mục vào: %s' % in_dir)
    if out_dir == in_dir or out_dir.startswith(in_dir + os.sep):
        sys.exit('Thư mục ra phải nằm ngoài thư mục vào (tránh ghi đè ảnh gốc / sinh lớp lạ)')

    rng = np.random.default_rng(args.seed)
    n_orig = n_aug = 0
    for name, paths in list_classes(in_dir):
        cls_out = os.path.join(out_dir, name)
        os.makedirs(cls_out, exist_ok=True)
        for path in paths:
            shutil.copy2(path, os.path.join(cls_out, os.path.basename(path)))
            stem = os.path.splitext(os.path.basename(path))[0]
            for k, aug in enumerate(augment_variants(load_rgb(path), args.per_image, rng), 1):
                Image.fromarray(aug).save(os.path.join(cls_out, '%s_aug%d.png' % (stem, k)))
            n_orig += 1
            n_aug += args.per_image
        print('%-12s %3d ảnh gốc -> %3d ảnh' % (name, len(paths), len(paths) * (args.per_image + 1)))
    print('Tổng: %d ảnh gốc + %d ảnh tăng cường -> %s' % (n_orig, n_aug, out_dir))


def parse_arguments(argv):
    parser = argparse.ArgumentParser(description='Tăng cường dữ liệu ảnh khuôn mặt đã căn chỉnh')
    parser.add_argument('input_dir', help='Thư mục ảnh đã căn chỉnh (mỗi lớp 1 thư mục con)')
    parser.add_argument('output_dir', help='Thư mục ra (ảnh gốc + ảnh tăng cường)')
    parser.add_argument('--per_image', type=int, default=5, help='Số ảnh tăng cường cho mỗi ảnh gốc')
    parser.add_argument('--seed', type=int, default=666, help='Seed ngẫu nhiên')
    return parser.parse_args(argv)


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass
    main(parse_arguments(sys.argv[1:]))
