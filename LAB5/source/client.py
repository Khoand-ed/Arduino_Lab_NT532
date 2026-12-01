import argparse
import base64
import json
import os
import sys
import time

import requests

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding='utf-8', errors='replace')  # console Windows


# Function to encode image to Base64
def encode_image_to_base64(image_path):
    with open(image_path, "rb") as image_file:
        encoded_image = base64.b64encode(image_file.read()).decode('utf-8')
    return encoded_image


parser = argparse.ArgumentParser(description='Gửi ảnh lên server /recog và đo thời gian')
parser.add_argument('--url', default='http://127.0.0.1:8000/recog', help='URL API nhận diện')
parser.add_argument('--image', default='Dataset/raw/vanhau/OIP.jpg',
                    help='Ảnh cần nhận diện (tương đối tính từ thư mục source/)')
args = parser.parse_args()

image_path = args.image if os.path.isabs(args.image) else os.path.join(ROOT_DIR, args.image)
encoded_image_data = encode_image_to_base64(image_path)

# Parameters to send in the POST request (w, h server không dùng)
data = {
    'image': encoded_image_data,
    'w': 100,  #  width
    'h': 100   #  height
}

# Sending the POST request, đo thời gian khứ hồi
t0 = time.perf_counter()
response = requests.post(args.url, data=data, timeout=30)
rtt_ms = (time.perf_counter() - t0) * 1000

# Printing the response
print("Response from server (HTTP {}):".format(response.status_code))
try:
    print(json.dumps(response.json(), indent=2, ensure_ascii=False))
except ValueError:
    print(response.text)
print("Thời gian khứ hồi: {:.1f} ms".format(rtt_ms))
