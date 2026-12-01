#!/usr/bin/env python3
"""
LAB 5 - RASPBERRY PI: CHỤP ẢNH KHUÔN MẶT LÀM DỮ LIỆU TRAIN BẰNG CAMERA CSI
Môn học: Công nghệ Internet of Things Hiện đại - UIT (NT532.R12 - Nhóm 10)

- Ảnh train và ảnh nhận diện lấy từ cùng camera, cùng độ phân giải (mặc định 640x480 như
  pi_client.py) để điều kiện ánh sáng, màu, góc máy giống nhau.
- Lưu <out>/<name>/<name>_NNN.jpg, đánh số tiếp nếu thư mục đã có ảnh.
- Tự động: chụp --count ảnh, mỗi ảnh cách nhau --interval giây. Thủ công (--manual): SPACE
  chụp, q thoát (--headless thì Enter chụp, q + Enter thoát).
- Trong lúc chụp nên đổi tư thế: nhìn thẳng, nghiêng trái/phải, ngước lên/cúi xuống, đổi
  biểu cảm, có/không đeo kính.
- Xong chép thư mục <name> sang laptop: LAB5/source/Dataset/raw/<name>, ví dụ:
    scp -r Dataset/raw/<name> <user>@<IP laptop>:<...>/LAB5/source/Dataset/raw/

CÀI ĐẶT: sudo apt install -y python3-picamera2 python3-opencv python3-numpy
CHẠY:
  python3 capture.py --name khoa                   # 40 ảnh, mỗi 0.7 s, có cửa sổ (qua VNC)
  python3 capture.py --name khoa --manual          # SPACE chụp, q thoát
  python3 capture.py --name khoa --headless --count 30
  SSH không có màn hình sẽ tự chuyển --headless.
"""

import argparse
import os
import re
import sys
import time

import cv2
import numpy as np

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(SCRIPT_DIR, "Dataset", "raw")
CAMERA_WARMUP_S = 1.0  # chờ camera tự chỉnh sáng (AE/AWB) sau khi start
JPEG_QUALITY = 95
NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")  # không dấu, không khoảng trắng
POSE_HINTS = ["Nhin thang", "Nghieng trai", "Nghieng phai", "Nguoc len", "Cui xuong",
              "Cuoi / doi bieu cam"]  # cv2.putText không hiện được tiếng Việt có dấu


class PiCamera:
    """Camera CSI qua Picamera2. Định dạng 'RGB888' trả mảng theo thứ tự BGR, dùng thẳng với OpenCV."""

    def __init__(self, width, height):
        try:
            from picamera2 import Picamera2
        except ImportError as error:
            raise SystemExit(f"Không nạp được picamera2 ({error}). "
                             "Cài: sudo apt install -y python3-picamera2") from error
        self._cam = Picamera2()
        config = self._cam.create_preview_configuration(
            main={"size": (width, height), "format": "RGB888"})
        self._cam.configure(config)
        self._cam.start()
        time.sleep(CAMERA_WARMUP_S)

    def read(self):
        return np.ascontiguousarray(self._cam.capture_array("main"))

    def close(self):
        self._cam.stop()
        self._cam.close()


def next_index(folder, name):
    """Số thứ tự tiếp theo sau các file <name>_NNN.jpg đã có."""
    pattern = re.compile(rf"^{re.escape(name)}_(\d+)\.jpg$", re.IGNORECASE)
    numbers = [int(m.group(1)) for m in map(pattern.match, os.listdir(folder)) if m]
    return max(numbers, default=0) + 1


def save(frame, folder, name, index):
    path = os.path.join(folder, f"{name}_{index:03d}.jpg")
    if not cv2.imwrite(path, frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]):
        raise SystemExit(f"Không ghi được {path}")
    return path


def draw_overlay(frame, taken, count, manual):
    """Vẽ bộ đếm và gợi ý tư thế lên bản sao của khung hình (ảnh lưu không có chữ)."""
    view = frame.copy()
    hint = POSE_HINTS[(taken // 5) % len(POSE_HINTS)]  # mỗi 5 ảnh đổi gợi ý
    cv2.putText(view, f"Da chup {taken}/{count}", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    cv2.putText(view, f"Tu the: {hint}", (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
    keys = "SPACE: chup | q: thoat" if manual else "q: thoat"
    cv2.putText(view, keys, (10, view.shape[0] - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    return view


def parse_args():
    p = argparse.ArgumentParser(description="Chụp ảnh khuôn mặt bằng Pi Camera làm dữ liệu train")
    p.add_argument("--name", required=True, help="tên thư mục của người (không dấu, không khoảng trắng)")
    p.add_argument("--count", type=int, default=40, help="số ảnh cần chụp (mặc định 40)")
    p.add_argument("--interval", type=float, default=0.7, help="giãn cách giữa 2 ảnh ở chế độ tự động, giây")
    p.add_argument("--manual", action="store_true", help="chụp thủ công: SPACE chụp, q thoát")
    p.add_argument("--out", default=DEFAULT_OUT, help="thư mục gốc lưu ảnh (mặc định Dataset/raw cạnh script)")
    p.add_argument("--width", type=int, default=640)
    p.add_argument("--height", type=int, default=480)
    p.add_argument("--headless", action="store_true", help="không mở cửa sổ")
    args = p.parse_args()
    if not NAME_PATTERN.match(args.name):
        p.error("--name chỉ gồm chữ không dấu, số, '_' hoặc '-', không có khoảng trắng (vd: nguyenvana)")
    if args.count <= 0 or args.interval < 0:
        p.error("--count phải > 0 và --interval phải >= 0")
    # không có màn hình (SSH không -X) thì cv2.imshow lỗi GTK -> tự chuyển headless
    if not args.headless and sys.platform.startswith("linux") and \
            not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("Không có màn hình (DISPLAY), tự chuyển sang --headless")
        args.headless = True
    return args


def main():
    args = parse_args()
    folder = os.path.join(args.out, args.name)
    os.makedirs(folder, exist_ok=True)
    index = next_index(folder, args.name)
    camera = PiCamera(args.width, args.height)
    window = "Lab5 - Capture"
    print(f"Lưu vào {folder}, bắt đầu từ {args.name}_{index:03d}.jpg")

    taken = 0
    last_shot = 0.0
    try:
        while taken < args.count:
            if args.headless and args.manual:
                if input(f"[{taken}/{args.count}] Enter để chụp, q để thoát: ").strip().lower() == "q":
                    break
            frame = camera.read()
            if args.headless:
                shoot = args.manual or time.monotonic() - last_shot >= args.interval
            else:
                cv2.imshow(window, draw_overlay(frame, taken, args.count, args.manual))
                key = cv2.waitKey(1) & 0xFF
                if key == ord("q"):
                    break
                shoot = key == ord(" ") if args.manual else time.monotonic() - last_shot >= args.interval

            if shoot:
                path = save(frame, folder, args.name, index)
                last_shot = time.monotonic()
                index += 1
                taken += 1
                print(f"[{taken}/{args.count}] {path}")
            elif args.headless:
                time.sleep(0.02)
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        camera.close()
        if not args.headless:
            cv2.destroyAllWindows()
    print(f"Đã chụp {taken} ảnh vào {folder}")


if __name__ == "__main__":
    sys.exit(main())
