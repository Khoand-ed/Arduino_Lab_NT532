from __future__ import absolute_import
from __future__ import division
from __future__ import print_function

from flask import Flask
from flask import request, jsonify
from flask_cors import CORS, cross_origin
import tensorflow as tf
import argparse
import facenet
import os
import sys
import time
import binascii
import pickle
import align.detect_face
import numpy as np
import cv2
import base64
from PIL import Image

# Console Windows có thể không dùng UTF-8
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

MINSIZE = 20
THRESHOLD = [0.6, 0.7, 0.7]
FACTOR = 0.709
INPUT_IMAGE_SIZE = 160

# Thư mục src/ và thư mục gốc source/ (chạy được từ cwd bất kỳ)
SRC_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(SRC_DIR)


def parse_arguments(argv):
    parser = argparse.ArgumentParser(description='Edge server nhận diện khuôn mặt (FaceNet + SVM)')
    parser.add_argument('--host', type=str, default='0.0.0.0', help='Địa chỉ lắng nghe')
    parser.add_argument('--port', type=int, default=8000, help='Cổng HTTP')
    parser.add_argument('--threshold', type=float, default=0.7,
                        help='Xác suất tối thiểu, thấp hơn thì trả về Unknown')
    parser.add_argument('--margin', type=int, default=32,
                        help='Lề quanh khung mặt khi cắt (giống lúc align)')
    parser.add_argument('--classifier', type=str, default='Models/facemodel.pkl', help='File SVM (.pkl)')
    parser.add_argument('--model', type=str, default='Models/20180402-114759.pb', help='Model FaceNet (.pb)')
    return parser.parse_args(argv)


def resolve_path(path):
    # Đường dẫn tương đối tính từ thư mục gốc source/
    return path if os.path.isabs(path) else os.path.join(ROOT_DIR, path)


# Chỉ đọc tham số dòng lệnh khi chạy trực tiếp, import thì dùng mặc định
args = parse_arguments(sys.argv[1:] if __name__ == '__main__' else [])
CLASSIFIER_PATH = resolve_path(args.classifier)
FACENET_MODEL_PATH = resolve_path(args.model)

# Load The Custom Classifier
with open(CLASSIFIER_PATH, 'rb') as file:
    model, class_names = pickle.load(file)
print("Custom Classifier, Successfully loaded")

with tf.Graph().as_default():

    # Cai dat GPU neu co
    gpu_options = tf.compat.v1.GPUOptions(per_process_gpu_memory_fraction=0.6)
    sess = tf.compat.v1.Session(config=tf.compat.v1.ConfigProto(gpu_options=gpu_options, log_device_placement=False))

    with sess.as_default():
        # Load the model
        print('Loading feature extraction model')
        facenet.load_model(FACENET_MODEL_PATH)

        # Get input and output tensors
        images_placeholder = tf.compat.v1.get_default_graph().get_tensor_by_name("input:0")
        embeddings = tf.compat.v1.get_default_graph().get_tensor_by_name("embeddings:0")
        phase_train_placeholder = tf.compat.v1.get_default_graph().get_tensor_by_name("phase_train:0")
        embedding_size = embeddings.get_shape()[1]

        pnet, rnet, onet = align.detect_face.create_mtcnn(sess, os.path.join(SRC_DIR, 'align'))


def decode_image(b64_string):
    # base64 -> ảnh RGB (H, W, 3); None nếu không giải mã được
    try:
        data = base64.b64decode(b64_string)
    except (binascii.Error, ValueError):
        return None
    buf = np.frombuffer(data, dtype=np.uint8)
    if buf.size == 0:
        return None
    frame = cv2.imdecode(buf, cv2.IMREAD_COLOR)  # luôn 3 kênh, kể cả JPEG xám
    if frame is None:
        return None
    return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)  # model được train bằng ảnh RGB


def recognize(frame, threshold=None, margin=None):
    """Nhận diện mọi khuôn mặt trong ảnh RGB, trả về (kết quả, thời gian từng bước)."""
    threshold = args.threshold if threshold is None else threshold
    margin = args.margin if margin is None else margin
    timing = {}

    t0 = time.perf_counter()
    bounding_boxes, _ = align.detect_face.detect_face(frame, MINSIZE, pnet, rnet, onet, THRESHOLD, FACTOR)
    timing['detect_ms'] = (time.perf_counter() - t0) * 1000

    faces_found = bounding_boxes.shape[0]
    timing['embed_ms'] = 0.0
    timing['classify_ms'] = 0.0
    result = {'name': 'Unknown', 'prob': 0.0, 'num_faces': faces_found, 'faces': []}
    if faces_found == 0:
        return result, timing

    # Cắt và chuẩn hoá giống hệt lúc align + train
    img_h, img_w = frame.shape[0:2]
    det = bounding_boxes[:, 0:4]
    boxes = []
    batch = np.zeros((faces_found, INPUT_IMAGE_SIZE, INPUT_IMAGE_SIZE, 3))
    t0 = time.perf_counter()
    for i in range(faces_found):
        bb = np.zeros(4, dtype=np.int32)
        bb[0] = np.maximum(det[i][0] - margin / 2, 0)
        bb[1] = np.maximum(det[i][1] - margin / 2, 0)
        bb[2] = np.minimum(det[i][2] + margin / 2, img_w)
        bb[3] = np.minimum(det[i][3] + margin / 2, img_h)
        cropped = frame[bb[1]:bb[3], bb[0]:bb[2], :]
        scaled = Image.fromarray(cropped).resize((INPUT_IMAGE_SIZE, INPUT_IMAGE_SIZE), Image.BILINEAR)
        batch[i] = facenet.prewhiten(np.asarray(scaled))
        # Khung trả về: không có margin, giới hạn trong ảnh
        boxes.append([int(max(det[i][0], 0)), int(max(det[i][1], 0)),
                      int(min(det[i][2], img_w)), int(min(det[i][3], img_h))])

    # Tất cả khuôn mặt chạy chung 1 lần sess.run
    feed_dict = {images_placeholder: batch, phase_train_placeholder: False}
    emb_array = sess.run(embeddings, feed_dict=feed_dict)
    timing['embed_ms'] = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    predictions = model.predict_proba(emb_array)
    best_class_indices = np.argmax(predictions, axis=1)
    best_class_probabilities = predictions[np.arange(len(best_class_indices)), best_class_indices]
    timing['classify_ms'] = (time.perf_counter() - t0) * 1000

    for i in range(faces_found):
        prob = float(best_class_probabilities[i])
        name = class_names[best_class_indices[i]] if prob >= threshold else 'Unknown'
        result['faces'].append({'name': name, 'prob': prob, 'box': boxes[i]})

    # Kết quả chính = khuôn mặt lớn nhất
    largest = max(result['faces'], key=lambda f: (f['box'][2] - f['box'][0]) * (f['box'][3] - f['box'][1]))
    result['name'] = largest['name']
    result['prob'] = largest['prob']
    return result, timing


def warm_up():
    # Chạy thử 1 lần để request đầu tiên không bị chậm (~4 s)
    dummy = np.zeros((480, 640, 3), dtype=np.uint8)  # cỡ khung hình Pi Camera
    align.detect_face.detect_face(dummy, MINSIZE, pnet, rnet, onet, THRESHOLD, FACTOR)
    # Ảnh đen không có mặt nên RNet/ONet chưa chạy, gọi thẳng 1 lần
    rnet(np.zeros((1, 24, 24, 3)))
    onet(np.zeros((1, 48, 48, 3)))
    sess.run(embeddings, feed_dict={images_placeholder: np.zeros((1, INPUT_IMAGE_SIZE, INPUT_IMAGE_SIZE, 3)),
                                    phase_train_placeholder: False})
    print('Warm-up xong, sẵn sàng nhận request')


app = Flask(__name__)
CORS(app)


@app.route('/')
@cross_origin()
def index():
    return "OK!"


@app.route('/health')
@cross_origin()
def health():
    return jsonify(status='ok', classes=list(class_names), threshold=args.threshold)


@app.route('/recog', methods=['POST'])
@cross_origin()
def upload_img_file():
    # base 64 (w, h giữ lại cho client cũ, không dùng); đọc body trước khi bấm giờ để server_ms không tính thời gian truyền
    f = request.form.get('image')
    t_start = time.perf_counter()
    if not f:
        return jsonify(error='Thiếu trường image'), 400

    t0 = time.perf_counter()
    frame = decode_image(f)
    decode_ms = (time.perf_counter() - t0) * 1000
    if frame is None:
        return jsonify(error='Không giải mã được ảnh (base64 JPEG/PNG)'), 400

    try:
        result, timing = recognize(frame)
    except Exception as e:
        print('Lỗi nhận diện: {}'.format(e))
        return jsonify(error='Lỗi nhận diện: {}'.format(e)), 500

    timing['decode_ms'] = decode_ms
    result['timing'] = timing
    print("Name: {}, Probability: {:.3f}, Faces: {}".format(result['name'], result['prob'], result['num_faces']))

    result['server_ms'] = (time.perf_counter() - t_start) * 1000
    response = jsonify(result)
    response.headers['X-Server-Ms'] = '{:.2f}'.format(result['server_ms'])
    return response


if __name__ == '__main__':
    warm_up()
    print('Server lắng nghe {}:{}. Nếu Pi bị timeout: mở Windows Firewall cho TCP {} (Private + Public), '
          'vd. netsh advfirewall firewall add rule name="Lab5 Flask {}" dir=in action=allow protocol=TCP localport={} (chạy admin)'
          .format(args.host, args.port, args.port, args.port, args.port))
    app.run(debug=False, threaded=True, host=args.host, port=args.port)
