# BÁO CÁO & HƯỚNG DẪN THỰC HÀNH LAB 5: XÂY DỰNG ỨNG DỤNG AI CƠ BẢN TRONG MÔ HÌNH IOT
**Môn học:** Công nghệ Internet of Things Hiện đại (NT532) - UIT  
**Giảng viên hướng dẫn:** Phan Trung Phát (phatpt@uit.edu.vn)  

> **Lớp:** NT532.R12 – **Nhóm 10**
>
> **Ứng dụng:** nhận diện khuôn mặt bằng **MTCNN + FaceNet + SVM** (mã nguồn FaceNet của David Sandberg do đề cung cấp, chạy bằng TensorFlow qua `tf.compat.v1`).
>
> **Thiết bị:** **Raspberry Pi 4** + **Pi Camera v2.1** (cổng CSI, Raspberry Pi OS Bookworm, Picamera2) làm **client**; **laptop Windows 11** làm **edge server** (Flask). Hai bên trao đổi qua **HTTP** trong mạng LAN.

---

## MỤC LỤC
1. [Tổng quan & kiến trúc](#1-tổng-quan--kiến-trúc)
2. [Cấu trúc thư mục](#2-cấu-trúc-thư-mục)
3. [Cài môi trường trên laptop](#3-cài-môi-trường-trên-laptop)
4. [Chuẩn bị dữ liệu, tăng cường và huấn luyện (yêu cầu 1)](#4-chuẩn-bị-dữ-liệu-tăng-cường-và-huấn-luyện-yêu-cầu-1)
5. [Edge server Flask và các lỗi đã sửa (yêu cầu 2, 4)](#5-edge-server-flask-và-các-lỗi-đã-sửa-yêu-cầu-2-4)
6. [Raspberry Pi client và đo thời gian (yêu cầu 2, 3)](#6-raspberry-pi-client-và-đo-thời-gian-yêu-cầu-2-3)
7. [Kiểm thử không cần Raspberry Pi](#7-kiểm-thử-không-cần-raspberry-pi)
8. [Checklist ảnh chụp cho báo cáo](#8-checklist-ảnh-chụp-cho-báo-cáo)
9. [Lỗi thường gặp](#9-lỗi-thường-gặp)
10. [Tài liệu tham khảo](#10-tài-liệu-tham-khảo)

---

## 1. TỔNG QUAN & KIẾN TRÚC

### 1.1. Mô hình IoT (Hình 1 trong đề)

```
 ┌──────────────────────────────┐                         ┌──────────────── Laptop (edge server) ────────────────┐
 │ Raspberry Pi 4               │  POST /recog            │ src/face_rec_flask.py (Flask, cổng 8000)             │
 │ + Pi Camera v2.1 (CSI)       │  form: image=<base64>   │                                                      │
 │                              │────────────────────────►│ 1. base64 -> JPEG -> ảnh RGB                         │
 │ raspberry/pi_client.py       │                         │ 2. MTCNN (P-Net, R-Net, O-Net): tìm khung mặt        │
 │  chụp 640x480 -> JPEG ->     │                         │ 3. Cắt mặt (±margin/2), resize 160x160, prewhiten    │
 │  base64 -> gửi, đo thời gian │◄────────────────────────│ 4. FaceNet: mỗi mặt -> vector 512 chiều              │
 │  vẽ khung + tên lên ảnh      │  JSON {name, prob,      │ 5. SVM (Models/facemodel.pkl): vector -> tên + xác   │
 │  ghi CSV                     │   faces, server_ms,...} │    suất; < ngưỡng 0.7 -> "Unknown"                   │
 └──────────────────────────────┘                         └──────────────────────────────────────────────────────┘
```

Pi chỉ chụp ảnh và gửi đi, toàn bộ phần AI chạy trên laptop. Lý do: FaceNet (Inception-ResNet v1, file `.pb` khoảng 96 MB) và TensorFlow nặng so với Pi; laptop xử lý một ảnh chưa tới 100 ms trên CPU.

### 1.2. Pipeline nhận diện

| Bước | Thành phần | Làm gì |
| :---: | :--- | :--- |
| 1 | **MTCNN** (`src/align/detect_face.py`, trọng số `det1.npy`–`det3.npy`) | 3 mạng nối tiếp: P-Net quét ảnh ở nhiều tỉ lệ để đề xuất khung, R-Net lọc lại, O-Net cho khung cuối và 5 điểm mốc. Ngưỡng `[0.6, 0.7, 0.7]`, mặt nhỏ nhất 20 px |
| 2 | **Căn chỉnh** | Cắt khung mặt mở rộng `margin/2` mỗi phía (mặc định margin 32 px), giới hạn trong ảnh, resize **160x160** bằng PIL `BILINEAR` |
| 3 | **FaceNet** (`Models/20180402-114759.pb`) | `facenet.prewhiten` (trừ trung bình, chia độ lệch chuẩn), chạy qua mạng, lấy tensor `embeddings:0`: vector **512 chiều** đã chuẩn hóa L2. Ảnh cùng người cho vector gần nhau |
| 4 | **SVM** (`Models/facemodel.pkl`) | `SVC(kernel='linear', probability=True)` của scikit-learn, train trên vector của ảnh nhóm. `predict_proba` cho xác suất từng lớp (Platt scaling); lớp có xác suất lớn nhất là kết quả |

### 1.3. Các yêu cầu của đề và nơi thực hiện

| # | Yêu cầu | Thực hiện | Vị trí |
| :---: | :--- | :--- | :--- |
| 1 | Độ chính xác > 60% với các thành viên; tăng cường dữ liệu để tăng độ chính xác | Chụp ảnh từng thành viên bằng chính camera của Pi, căn chỉnh, tăng cường (lật, sáng/tương phản/gamma, xoay, mờ, nhiễu), train SVM, đánh giá trên ảnh không dùng để train, so sánh có/không tăng cường | `raspberry/capture.py`, `source/src/align_dataset_mtcnn.py`, `source/src/augment.py`, `source/src/classifier.py`, `source/src/evaluate.py` |
| 2 | Pi + camera làm client, laptop làm edge server | Pi chụp bằng Picamera2, gửi HTTP POST lên Flask server trên laptop, nhận JSON và vẽ kết quả | `raspberry/pi_client.py`, `source/src/face_rec_flask.py` |
| 3 | Hàm đo tổng thời gian nhận diện từ lúc Pi gửi ảnh đến lúc nhận kết quả | `recognize()` trong `pi_client.py` đo `rtt_ms`; server trả thêm `server_ms` và thời gian từng bước; ghi CSV và in thống kê mean/median/min/max/p95 | `raspberry/pi_client.py`, `source/src/face_rec_flask.py`, `source/client.py` |
| 4 | Giải thích mã nguồn | Mục 1.2, 4, 5, 6 của tài liệu này | — |

---

## 2. CẤU TRÚC THƯ MỤC

```
LAB5/
├── README.md                          # Tài liệu này
├── Lab 5 - Xây Dựng Ứng Dụng AI Trong Mô Hình IoT Với Raspberry Pi.pdf
├── .gitignore
├── raspberry/                         # Chép sang Raspberry Pi
│   ├── capture.py                     # Chụp ảnh khuôn mặt làm dữ liệu train (yêu cầu 1)
│   └── pi_client.py                   # Client: chụp -> gửi server -> đo thời gian (yêu cầu 2, 3)
└── source/                            # Chạy trên laptop (cwd khi chạy lệnh)
    ├── requirements.txt               # Phiên bản đã chốt (Python 3.10, TF 2.10.1)
    ├── client.py                      # Client mẫu của đề: gửi 1 file ảnh, in JSON + thời gian khứ hồi
    ├── src/
    │   ├── face_rec_flask.py          # Edge server Flask: POST /recog, GET /health (đã sửa lỗi, mục 5)
    │   ├── align_dataset_mtcnn.py     # Căn chỉnh: Dataset/raw -> Dataset/processed (160x160)
    │   ├── augment.py                 # Tăng cường dữ liệu (nhóm viết thêm)
    │   ├── classifier.py              # TRAIN / CLASSIFY SVM trên vector FaceNet
    │   ├── evaluate.py                # Đánh giá trên ảnh tách riêng, có/không tăng cường (nhóm viết thêm)
    │   ├── facenet.py                 # Hàm dùng chung: load_model, load_data, prewhiten, ...
    │   └── align/detect_face.py       # MTCNN (+ det1.npy, det2.npy, det3.npy)
    ├── Models/                        # [git-ignored] tải từ Google Drive của đề
    │   ├── 20180402-114759.pb         # FaceNet (frozen graph)
    │   ├── model-20180402-114759.*    # checkpoint (không bắt buộc khi chạy)
    │   └── facemodel.pkl              # SVM, sinh ra bởi classifier.py TRAIN
    └── Dataset/                       # [git-ignored] ảnh khuôn mặt là dữ liệu cá nhân
        ├── raw/<tên>/*.jpg            # Ảnh gốc, mỗi người 1 thư mục
        ├── processed/<tên>/*.png      # Ảnh mặt đã căn chỉnh 160x160
        └── processed_aug/<tên>/*.png  # processed + ảnh tăng cường (dùng để TRAIN)
```

**Các file bị git bỏ qua** (xem `.gitignore`):
- `source/Models/*.pb`, `*.ckpt*`, `*.meta`: FaceNet đã huấn luyện sẵn, vượt giới hạn 100 MB/file của GitHub. **Tải từ link Google Drive của đề:** https://drive.google.com/file/d/1XMinp7dLQOyEqZzmL7W1zELq_aj5439Q/view?usp=sharing, giải nén (nếu là file nén) rồi chép `20180402-114759.pb` vào `source/Models/`.
- `source/Models/*.pkl`: SVM, sinh lại bằng `classifier.py TRAIN`.
- `source/Dataset/`, `source/results/`, `raspberry/Dataset/`, `raspberry/results/`: ảnh khuôn mặt và kết quả đo.
- `.venv/`, `__pycache__/`.

---

## 3. CÀI MÔI TRƯỜNG TRÊN LAPTOP

### 3.1. Cài bằng uv (khuyến nghị)
[uv](https://docs.astral.sh/uv/) tự tải Python 3.10 riêng, không đụng tới Python đang có trên máy. Mở PowerShell:

```powershell
# Cài uv (một lần)
winget install --id=astral-sh.uv -e

cd LAB5\source
uv python install 3.10
uv venv --python 3.10 .venv
uv pip install -r requirements.txt
```
`uv pip install` tự cài vào `.venv` trong thư mục hiện tại.

Kiểm tra:
```powershell
.venv\Scripts\python -c "import tensorflow as tf, numpy, sklearn; print(tf.__version__, numpy.__version__, sklearn.__version__)"
```
Kết quả đúng: `2.10.1 1.26.4 1.4.2`.

Từ đây mọi lệnh Python trên laptop đều chạy bằng `.venv\Scripts\python` với **thư mục làm việc là `LAB5/source`** (hoặc chạy `.venv\Scripts\activate` rồi dùng `python`). Trên Git Bash thì dùng `.venv/Scripts/python`.

### 3.2. Vì sao chốt Python 3.10 + TensorFlow 2.10.1
`requirements.txt` gốc của đề không ghi phiên bản. Cài thẳng trên Python 3.13 sẽ ra TensorFlow mới nhất + numpy 2, và gặp:

| Vấn đề | Chi tiết |
| :--- | :--- |
| numpy 2 bỏ `np.fromstring` ở chế độ nhị phân | `face_rec_flask.py` gốc dùng hàm này để đọc ảnh, nên mọi request đều lỗi **500** |
| Lỗi đường dẫn dài khi `pip install tensorflow` | Một số file của TensorFlow có đường dẫn vượt 260 ký tự của Windows. uv không bị lỗi này; nếu dùng pip thì phải bật *LongPathsEnabled* hoặc để thư mục dự án ở đường dẫn ngắn |
| Chậm hơn | Nhóm đo TF 2.22 chậm hơn khoảng **4–5 lần** so với TF 2.10 với cùng graph `tf.compat.v1` này |

TensorFlow 2.10 là bản cuối hỗ trợ GPU trên Windows native, nhưng ở lab này **chỉ dùng CPU** (không cần cài CUDA): mỗi ảnh xử lý chưa tới 100 ms. Các phiên bản `numpy 1.26.4`, `scikit-learn 1.4.2`, `protobuf 3.19.6`, `opencv-python 4.10.0.84` được chốt để tương thích với TF 2.10 và đọc được `facemodel.pkl`.

### 3.3. Không dùng uv
Cài **Python 3.10** (64-bit) từ python.org, sau đó:
```powershell
cd LAB5\source
py -3.10 -m venv .venv
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
```

---

## 4. CHUẨN BỊ DỮ LIỆU, TĂNG CƯỜNG VÀ HUẤN LUYỆN (YÊU CẦU 1)

Tóm tắt quy trình:

```
Pi: capture.py ──scp──► Dataset/raw ──align──► Dataset/processed ──augment──► Dataset/processed_aug ──TRAIN──► Models/facemodel.pkl
                                                         │
                                                         └──evaluate.py──► độ chính xác trên ảnh không dùng để train (có/không tăng cường)
```

### 4.1. Bỏ 2 lớp mẫu của đề
Đề có sẵn 2 lớp mẫu `vanhau` và `vantoan` (mỗi lớp 4 ảnh). Phải bỏ chúng khỏi **cả `Dataset/raw` lẫn `Dataset/processed`**:
- `classifier.py TRAIN` train trên mọi thư mục con của `Dataset/processed`.
- `align_dataset_mtcnn.py` **bỏ qua ảnh đã có file đầu ra**, nên xóa trong `raw` mà không xóa trong `processed` thì 2 lớp mẫu vẫn còn.

Nên chuyển sang chỗ khác thay vì xóa, để còn dùng thử với `client.py`:
```powershell
cd LAB5\source
mkdir Dataset\sample\raw, Dataset\sample\processed
move Dataset\raw\vanhau, Dataset\raw\vantoan Dataset\sample\raw\
move Dataset\processed\vanhau, Dataset\processed\vantoan Dataset\sample\processed\
```
Sau đó `client.py` phải chỉ ảnh mẫu bằng `--image Dataset/sample/raw/vanhau/OIP.jpg`.

### 4.2. Chụp ảnh từng thành viên bằng Pi (`raspberry/capture.py`)
Ảnh train nên chụp bằng **chính camera và độ phân giải** sẽ dùng khi nhận diện (640x480), để ánh sáng, màu và góc máy giống lúc chạy thật. Cài và chép code sang Pi theo mục 6.1, rồi trên Pi:

```bash
cd ~/lab5
python3 capture.py --name nguyenvana                 # 40 ảnh, mỗi 0.7 s, có cửa sổ xem trước (VNC)
python3 capture.py --name nguyenvana --manual        # SPACE chụp, q thoát
python3 capture.py --name nguyenvana --headless --count 30
```
- `--name`: tên thư mục của người, chỉ gồm chữ không dấu, số, `_`, `-` (tên này là nhãn trả về từ server). Tên có khoảng trắng bị từ chối.
- Ảnh lưu ở `~/lab5/Dataset/raw/<name>/<name>_001.jpg`, ... (JPEG chất lượng 95). Chạy lại thì đánh số tiếp, không ghi đè.
- Cửa sổ xem trước hiện số ảnh đã chụp và gợi ý tư thế (đổi sau mỗi 5 ảnh). Ảnh lưu không có chữ.
- Không có màn hình (SSH không có `DISPLAY`) thì tự chuyển `--headless`.

Mỗi người chụp **30–50 ảnh**: nhìn thẳng, nghiêng trái/phải, ngước lên/cúi xuống, đổi biểu cảm, có/không kính, vài vị trí đèn khác nhau. Mỗi khung hình chỉ nên có **1 khuôn mặt**: lúc căn chỉnh, MTCNN chỉ giữ một mặt (mặt lớn và gần tâm nhất), nếu có người khác lọt vào thì ảnh có thể bị gán nhầm nhãn.

**Chép ảnh về laptop** (chạy trên laptop, Windows 10/11 có sẵn `scp`):
```powershell
cd LAB5\source
scp -r <user>@<IP Pi>:~/lab5/Dataset/raw/nguyenvana Dataset/raw/
```

### 4.3. Căn chỉnh (lệnh bước 4 của đề)
```powershell
.venv\Scripts\python src/align_dataset_mtcnn.py Dataset/raw Dataset/processed --image_size 160 --margin 32 --random_order --gpu_memory_fraction 0.25
```
- Với mỗi ảnh: MTCNN tìm mặt, cắt khung ± 16 px, resize 160x160, lưu `.png` vào `Dataset/processed/<tên>/`.
- Cuối cùng in *Total number of images* và *Number of successfully aligned images*. Ảnh không tìm thấy mặt sẽ bị bỏ qua (in *Unable to align*).
- **Sửa nhỏ của nhóm:** ảnh được đọc bằng PIL và **xoay theo thẻ EXIF Orientation** (`ImageOps.exif_transpose`) rồi chuyển RGB. Server đọc ảnh bằng `cv2.IMREAD_COLOR` vốn đã tự xoay theo EXIF; trước khi sửa, ảnh chụp dọc bằng điện thoại sẽ bị căn chỉnh thành mặt nằm ngang, khác với ảnh server nhìn thấy. Với 8 ảnh mẫu, kết quả căn chỉnh sau khi sửa **giống hệt từng pixel** với `Dataset/processed` của đề.

### 4.4. Tăng cường dữ liệu (`src/augment.py`)
```powershell
.venv\Scripts\python src/augment.py Dataset/processed Dataset/processed_aug --per_image 5 --seed 666
```
- Thư mục ra có cùng cấu trúc lớp, gồm **ảnh gốc + `--per_image` ảnh mới** cho mỗi ảnh (`<tên>_aug1.png` ... `<tên>_aug5.png`). Ví dụ 4 ảnh/lớp thành 24 ảnh/lớp.
- Thư mục ra phải nằm ngoài thư mục vào (script tự kiểm tra).
- Có `--seed` nên chạy lại cho cùng kết quả. **Khi thêm/bớt người hoặc ảnh thì xóa `Dataset/processed_aug` rồi chạy lại**, nếu không lớp cũ vẫn nằm trong đó.

Mỗi ảnh tăng cường: lật ngang với xác suất 0.5, rồi áp **1–3 phép** ngẫu nhiên theo thứ tự ngẫu nhiên:

| Phép | Tham số | Mô phỏng điều gì khi chạy thật |
| :--- | :--- | :--- |
| Lật ngang | — | Mặt quay sang phía còn lại; mặt người gần đối xứng nên vẫn là cùng người |
| Độ sáng, độ tương phản, **gamma** | sáng, tương phản × 0.7–1.3; gamma 0.75–1.35 | Đèn phòng khác, ngược sáng, camera tự chỉnh phơi sáng. `prewhiten` của FaceNet triệt tiêu gần hết thay đổi **tuyến tính** (nhân/cộng), nên thêm gamma (phi tuyến) để ảnh mới thực sự khác |
| Xoay nhỏ | ±12°, giữ kích thước, viền phản chiếu | Nghiêng đầu, MTCNN căn khung lệch một chút |
| Làm mờ Gaussian | bán kính 0.5–1.2 | Chuyển động, lấy nét kém của Pi Camera v2 (tiêu cự cố định) |
| Nhiễu Gaussian | độ lệch chuẩn 3–8 | Nhiễu cảm biến khi thiếu sáng |

**Vì sao tăng cường làm tăng độ chính xác:**
- Mỗi người chỉ có vài chục ảnh, nên các vector FaceNet của một người chỉ phủ vài điều kiện chụp. Ảnh lúc nhận diện chụp ở điều kiện khác (sáng hơn, nghiêng hơn, mờ hơn) có thể rơi ra ngoài vùng đó và bị gán sang người khác. Ảnh tăng cường lấp vào các điều kiện còn thiếu, nên SVM học được ranh giới ổn định hơn.
- `SVC(probability=True)` tính xác suất bằng Platt scaling, dùng **cross-validation 5 phần bên trong**. Khi mỗi lớp chỉ có 3–4 ảnh, bước này rất bất ổn: xác suất thấp (dễ thành Unknown), thậm chí lớp có xác suất cao nhất khác với lớp mà `SVC.predict` chọn. Server chọn theo xác suất, nên có thêm ảnh giúp xác suất đáng tin hơn.
- Các phép đều **giữ nguyên danh tính** (không biến dạng mặt), nên không đưa nhãn sai vào dữ liệu.

### 4.5. Huấn luyện SVM (lệnh bước 5 của đề, đổi thư mục vào)
```powershell
.venv\Scripts\python src/classifier.py TRAIN Dataset/processed_aug Models/20180402-114759.pb Models/facemodel.pkl --batch_size 1000
```
- `classifier.py` đọc ảnh bằng `facenet.load_data(paths, False, False, 160)` (không cắt ngẫu nhiên, không lật), `prewhiten`, chạy FaceNet lấy vector 512 chiều, train `SVC(kernel='linear', probability=True)`, rồi `pickle` cặp `(model, class_names)` vào `Models/facemodel.pkl`.
- Tên lớp lấy từ tên thư mục con.
- Muốn train không tăng cường thì thay `Dataset/processed_aug` bằng `Dataset/processed`.
- **Sửa nhỏ của nhóm:** `assert(điều_kiện, 'thông báo')` trong code gốc là assert một tuple khác rỗng nên **luôn đúng** (Python còn in *SyntaxWarning*); đã sửa thành `assert điều_kiện, 'thông báo'` để thực sự báo lỗi khi có lớp không có ảnh.

### 4.6. Đánh giá độ chính xác (`src/evaluate.py`)
```powershell
.venv\Scripts\python src/evaluate.py Dataset/processed Models/20180402-114759.pb --repeats 5 --csv results/eval.csv
```
Script làm gì:
1. Nạp FaceNet 1 lần, tính vector cho mọi ảnh trong `Dataset/processed` và cho `--aug_per_image` (mặc định 5) ảnh tăng cường của **từng** ảnh. Tiền xử lý giống `facenet.load_data`.
2. Lặp `--repeats` lần. Mỗi lần chia ngẫu nhiên **theo từng lớp**: `--test_ratio` 0.3 ảnh làm test (ít nhất 1 ảnh train và 1 ảnh test mỗi lớp).
3. Train 2 SVM giống `classifier.py`: (a) chỉ ảnh train; (b) ảnh train + ảnh tăng cường **của chính ảnh train**. Ảnh test và ảnh tăng cường của ảnh test **không bao giờ** dùng để train, nên không bị rò rỉ dữ liệu.
4. Dự đoán = lớp có xác suất lớn nhất (giống `CLASSIFY` và server). In:
   - độ chính xác trung bình ± độ lệch chuẩn qua các lần;
   - tỉ lệ Unknown ở ngưỡng `--threshold` 0.7 và tỉ lệ "đúng và ≥ ngưỡng" (đúng như server sẽ trả);
   - độ chính xác theo `SVC.predict` (không qua xác suất) để so sánh;
   - độ chính xác từng lớp và ma trận nhầm lẫn (cộng dồn các lần).
5. `--csv` lưu kết quả từng lần (cột `run, seed, setting, n_train, n_test, accuracy, unknown_rate, accuracy_with_threshold, accuracy_svc_predict`).

Lớp có ít hơn 2 ảnh bị bỏ qua; cần ít nhất 2 lớp.

**Kết quả trên 8 ảnh mẫu của đề** (2 lớp × 4 ảnh, 5 lần chia, mỗi lần 1 ảnh test/lớp; chỉ để kiểm tra script, **nhóm phải chạy lại trên ảnh của nhóm**):

| | Độ chính xác | Unknown (ngưỡng 0.7) | Đúng và đạt ngưỡng | Theo `SVC.predict` | Ma trận nhầm lẫn |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Không tăng cường | 70.0% ± 40.0% | 50% | 30% | 100% | [[4,1],[2,3]] |
| Có tăng cường | **100.0% ± 0.0%** | 20% | 80% | 100% | [[5,0],[0,5]] |

Đọc kết quả: siêu phẳng SVM vẫn tách đúng 2 lớp (`SVC.predict` 100%), nhưng khi chỉ có 3 ảnh/lớp, xác suất Platt bị đảo nhãn ở 3/10 ảnh test và một nửa ảnh bị Unknown. Thêm ảnh tăng cường thì xác suất ổn định trở lại.

### 4.7. CLASSIFY (lệnh có sẵn của `classifier.py`)
```powershell
.venv\Scripts\python src/classifier.py CLASSIFY Dataset/processed Models/20180402-114759.pb Models/facemodel.pkl --batch_size 1000
```
In tên + xác suất cho từng ảnh và dòng `Accuracy`. Lưu ý: lệnh này chấm **trên chính các ảnh đã dùng để train**, nên gần như luôn 100% (8 ảnh mẫu: Accuracy 1.000, xác suất 0.95–0.99) và **không phải** số đo độ chính xác khách quan. Số liệu cho yêu cầu 1 lấy từ `evaluate.py` (mục 4.6) và từ lần chạy thật với Pi (mục 6).

---

## 5. EDGE SERVER FLASK VÀ CÁC LỖI ĐÃ SỬA (YÊU CẦU 2, 4)

### 5.1. Chạy
```powershell
cd LAB5\source
.venv\Scripts\python src/face_rec_flask.py
```
Tương đương lệnh bước 6 của đề. Các tùy chọn (đều có mặc định):

| Tùy chọn | Mặc định | Ý nghĩa |
| :--- | :--- | :--- |
| `--host` | `0.0.0.0` | Lắng nghe mọi card mạng, để Pi gọi được |
| `--port` | `8000` | Cổng HTTP |
| `--threshold` | `0.7` | Xác suất thấp hơn thì trả `Unknown` |
| `--margin` | `32` | Lề khi cắt mặt, phải bằng `--margin` lúc align |
| `--classifier` | `Models/facemodel.pkl` | File SVM |
| `--model` | `Models/20180402-114759.pb` | FaceNet |

Đường dẫn tương đối tính từ thư mục `source/` (suy ra từ vị trí file), nên chạy được từ thư mục bất kỳ.

Khi khởi động: nạp SVM, nạp FaceNet và MTCNN vào cùng một session TensorFlow, chạy **warm-up**, in `Warm-up xong, sẵn sàng nhận request` và dòng nhắc mở firewall, rồi `app.run(debug=False, threaded=True)`.

### 5.2. Các lỗi của `face_rec_flask.py` gốc và cách sửa

| # | Lỗi trong code gốc | Hậu quả | Cách sửa |
| :---: | :--- | :--- | :--- |
| 1 | Dòng cắt mặt bị comment, thay bằng `cropped = frame` | FaceNet nhận **cả khung hình** thay vì khuôn mặt, trong khi SVM được train bằng ảnh mặt đã cắt. Vector không cùng "loại" với dữ liệu train, nên kết quả gần như đoán bừa | Cắt `det ± margin/2`, giới hạn trong ảnh, resize 160x160 bằng PIL `BILINEAR`, `prewhiten`: **giống hệt** `align_dataset_mtcnn.py` + `classifier.py`. Code gốc còn dùng `cv2.resize(INTER_CUBIC)`, khác cách resize lúc align |
| 2 | `cv2.imdecode` trả ảnh **BGR**, đưa thẳng vào MTCNN và FaceNet | Lúc align và train, ảnh đọc ở dạng **RGB**. Đảo kênh R và B làm vector lệch khỏi dữ liệu train | `cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)` ngay sau khi giải mã |
| 3 | `np.fromstring(...)` | Bị bỏ trong numpy 2 (báo lỗi), mọi request trả 500 | `np.frombuffer(...)` |
| 4 | `cv2.IMREAD_ANYCOLOR` | JPEG xám giải mã ra mảng 2 chiều, chạy tới bước cắt `[..., :]` thì lỗi | `cv2.IMREAD_COLOR`: luôn 3 kênh |
| 5 | `app.run(debug=True, host='0.0.0.0')` | Chế độ debug bật *reloader*: chương trình chạy 2 tiến trình, **nạp model 2 lần** (gấp đôi RAM và thời gian khởi động). Trình gỡ lỗi Werkzeug mở trên `0.0.0.0` cho phép **chạy code Python từ xa** khi có lỗi | `debug=False, threaded=True` |
| 6 | Ngưỡng Unknown `0.5` | Với 2 lớp, lớp lớn nhất luôn có xác suất ≥ 0.5, nên không bao giờ ra Unknown | Ngưỡng `--threshold`, mặc định `0.7` |
| 7 | Chỉ trả về chuỗi tên; nhiều mặt thì chỉ còn tên **mặt cuối cùng**; mỗi mặt chạy `sess.run` riêng | Client không biết xác suất, vị trí mặt, thời gian xử lý | Trả JSON đầy đủ (mục 5.3). Mọi mặt chạy chung **1 lần `sess.run`**. Tên ở ngoài cùng là của **mặt lớn nhất** |
| 8 | Không đo thời gian | Không tách được thời gian xử lý với thời gian mạng (yêu cầu 3) | `timing` từng bước + `server_ms` + header `X-Server-Ms`. Đồng hồ bắt đầu **sau khi nhận xong body** (`request.form.get('image')`), nên `server_ms` chỉ là thời gian xử lý, không gồm thời gian upload ảnh |
| 9 | Request đầu tiên mất khoảng 4 s | TensorFlow khởi tạo graph ở lần chạy đầu, làm lệch số đo đầu tiên | `warm_up()` lúc khởi động: chạy MTCNN trên ảnh đen 640x480, gọi thẳng R-Net/O-Net 1 lần (ảnh đen không có mặt nên MTCNN không chạy tới 2 mạng này), chạy FaceNet 1 lần. Request thật đầu tiên: **337 ms → 75.7 ms** `server_ms` (đo trên laptop) |
| 10 | Không bắt lỗi; `int(request.form.get('w'))` lỗi khi thiếu `w` | Thiếu ảnh hoặc ảnh hỏng thì Flask trả trang lỗi HTML 500 | Thiếu/hỏng ảnh trả **400** + `{"error": ...}`; lỗi trong lúc nhận diện trả 500 + `{"error": ...}`. `w`, `h` không còn bắt buộc |
| 11 | Đường dẫn tương đối `Models/...`, `src/align` | Chỉ chạy được khi cwd là `source/` | Tính từ `__file__` |
| 12 | — | Pi bị timeout dù server vẫn chạy, do Windows Firewall | Khi khởi động in nhắc mở cổng kèm lệnh `netsh` (mục 6.4) |

Thêm `GET /health` để client kiểm tra server và xem danh sách lớp, ngưỡng.

**Kết quả trên 8 ảnh mẫu** (`Dataset/raw/vanhau`, `vantoan`, gửi bằng `client.py` tới server chạy `Models/facemodel.pkl` của đề):

| | Đúng |
| :--- | :---: |
| Server gốc | 4/8 |
| Sau khi sửa lỗi 1 + 2 | **8/8**, xác suất trùng với `classifier.py CLASSIFY` |

Hai lỗi 1 và 2 là nguyên nhân chính: chỉ cần tiền xử lý ở server giống hệt lúc train thì kết quả server trùng với `CLASSIFY`.

**Sửa nhỏ trong MTCNN** (`src/align/detect_face.py`, hàm `nms`): `if method is 'Min'` → `if method == 'Min'`. `is` so sánh định danh đối tượng chứ không so giá trị chuỗi, Python 3.8+ in *SyntaxWarning* và kết quả phụ thuộc việc chuỗi có được intern hay không.

### 5.3. API

| Phương thức | Đường dẫn | Vào | Ra |
| :--- | :--- | :--- | :--- |
| GET | `/` | — | `OK!` (giữ như bản gốc) |
| GET | `/health` | — | `{"status": "ok", "classes": [...], "threshold": 0.7}` |
| POST | `/recog` | form-encoded: `image` = base64 của ảnh JPEG/PNG (bắt buộc); `w`, `h` (không bắt buộc, bị bỏ qua, giữ để tương thích client gốc) | 200 JSON bên dưới, header `X-Server-Ms`; **400** `{"error": "..."}` khi thiếu `image` hoặc không giải mã được |

```json
{
  "name": "nguyenvana",
  "prob": 0.968,
  "num_faces": 1,
  "faces": [{"name": "nguyenvana", "prob": 0.968, "box": [251, 112, 389, 290]}],
  "server_ms": 75.7,
  "timing": {"decode_ms": 3.1, "detect_ms": 30.2, "embed_ms": 40.5, "classify_ms": 0.6}
}
```
(Số trong ví dụ chỉ để minh họa định dạng.)

| Trường | Ý nghĩa |
| :--- | :--- |
| `name`, `prob` | Kết quả của **khuôn mặt lớn nhất**. `prob` < ngưỡng thì `name` là `Unknown`. Không có mặt: `Unknown`, `0.0` |
| `num_faces`, `faces` | Số mặt và từng mặt; `box` = `[x1, y1, x2, y2]` theo pixel của ảnh đã giải mã (khung MTCNN, không cộng margin, giới hạn trong ảnh) |
| `server_ms` | Từ lúc nhận xong ảnh đến ngay trước khi trả về |
| `timing` | `decode_ms` (base64 + JPEG → RGB), `detect_ms` (MTCNN), `embed_ms` (cắt + FaceNet), `classify_ms` (SVM) |

---

## 6. RASPBERRY PI CLIENT VÀ ĐO THỜI GIAN (YÊU CẦU 2, 3)

### 6.1. Cài đặt trên Pi (Raspberry Pi OS Bookworm)
1. Tắt Pi, cắm cáp dẹt của Pi Camera v2.1 vào cổng **CAMERA** (CSI) trên Pi 4, mặt tiếp xúc kim loại hướng về phía cổng HDMI. Bookworm tự nhận camera, **không** cần bật *Legacy Camera* trong `raspi-config`.
2. Cài thư viện bằng apt (dùng Python hệ thống, không cần venv/pip):
   ```bash
   sudo apt update
   sudo apt install -y python3-picamera2 python3-opencv python3-numpy python3-requests
   ```
3. Kiểm tra camera:
   ```bash
   rpicam-hello --list-cameras      # phải thấy imx219 (Pi Camera v2)
   rpicam-hello -t 5000             # xem trước 5 s (cần màn hình hoặc VNC)
   ```
4. Chép thư mục `raspberry/` sang Pi (chạy trên laptop, trong `LAB5`):
   ```powershell
   scp -r raspberry <user>@<IP Pi>:~/lab5
   ```
   Nếu `~/lab5` đã có sẵn thì lệnh trên tạo `~/lab5/raspberry`; khi đó chép từng file: `scp raspberry/*.py <user>@<IP Pi>:~/lab5/`.

### 6.2. Chạy `pi_client.py`
Trên laptop, chạy server (mục 5.1) và lấy IP: `ipconfig` → dòng **IPv4 Address** của card nối cùng mạng với Pi. IP laptop nhận qua DHCP nên **có thể đổi** giữa các buổi; script không gán cứng IP mà bắt buộc truyền `--server` hoặc biến môi trường `LAB5_SERVER`.

```bash
cd ~/lab5
# Có cửa sổ (chạy trong VNC hoặc màn hình của Pi), bấm q để thoát
python3 pi_client.py --server http://<IP laptop>:8000

# Chỉ in ra terminal, đo 50 lần, nghỉ 1 s giữa 2 lần (dùng cho số liệu yêu cầu 3)
python3 pi_client.py --server http://<IP laptop>:8000 --headless --runs 50 --interval 1

# Đặt server một lần cho cả phiên
export LAB5_SERVER=http://<IP laptop>:8000
python3 pi_client.py --headless
```

Mỗi vòng: chụp 1 khung hình 640x480 → nén JPEG (chất lượng 85) → base64 → `POST /recog` (form `image`, `w`, `h`) → đọc JSON → in 1 dòng, ghi 1 dòng CSV. Ở chế độ có cửa sổ, ảnh hiện khung mặt (xanh lá = nhận ra, đỏ = Unknown), tên + xác suất và dòng `RTT ... ms | server ... ms`.

| Tùy chọn | Mặc định | Ý nghĩa |
| :--- | :--- | :--- |
| `--server` | biến `LAB5_SERVER` | Địa chỉ server (có hay không có `/recog` ở cuối đều được) |
| `--runs` | `0` | Số yêu cầu; 0 = chạy tới khi bấm q / Ctrl+C |
| `--interval` | `0.5` | Nghỉ giữa 2 yêu cầu (giây). Gặp lỗi thì nghỉ ít nhất 1 s |
| `--warmup` | `1` | Số yêu cầu đầu không tính vào thống kê |
| `--width`, `--height` | `640`, `480` | Độ phân giải chụp |
| `--quality` | `85` | Chất lượng JPEG |
| `--timeout` | `10` | Timeout HTTP (giây) |
| `--csv` | `results/timing_<thời gian>.csv` cạnh script | File CSV |
| `--headless` | tắt | Không mở cửa sổ. SSH không có `DISPLAY`/`WAYLAND_DISPLAY` thì tự bật |
| `--image` | — | Gửi lặp lại một file ảnh thay cho camera (mục 7) |

Lúc bắt đầu, script gọi `GET /health` và in danh sách lớp, ngưỡng; gọi không được thì chỉ cảnh báo rồi chạy tiếp. Camera được `stop()` + `close()` khi thoát, kể cả khi Ctrl+C.

Picamera2 với định dạng `RGB888` trả mảng theo thứ tự **BGR**, đúng thứ tự OpenCV cần nên `cv2.imencode` dùng thẳng; server tự đổi sang RGB sau khi giải mã.

### 6.3. Đo thời gian (yêu cầu 3)
Hàm `recognize()` trong `pi_client.py` đo bằng `time.perf_counter()`:

```
Pi:     [chụp]──[nén JPEG+base64]──┬─────────────── rtt_ms ───────────────┬──
                                   │ gửi ảnh  │ server_ms (xử lý) │ nhận │
Server:                            └──────────┴───────────────────┴──────┘
                                     network_ms = rtt_ms - server_ms
```

| Cột CSV | Ý nghĩa |
| :--- | :--- |
| `idx` | Số thứ tự yêu cầu (từ 1) |
| `timestamp` | Thời điểm ghi dòng (giờ của Pi, đến mili giây) |
| `capture_ms` | Lấy 1 khung hình từ camera |
| `encode_ms` | Nén JPEG + base64 |
| `rtt_ms` | **Tổng thời gian nhận diện theo đề**: từ ngay trước khi gửi ảnh tới khi nhận và đọc xong JSON kết quả |
| `server_ms` | Thời gian xử lý trên server, lấy từ JSON (hoặc header `X-Server-Ms`) |
| `network_ms` | `rtt_ms - server_ms`: gửi ảnh qua mạng + nhận kết quả + xử lý HTTP |
| `name`, `prob`, `num_faces` | Kết quả nhận diện |
| `status` | `ok`, `conn_error` (không kết nối được), `timeout`, `request_error`, `http_<mã>` (server trả lỗi) |

Khi kết thúc, script in bảng thống kê `n, mean, median, min, max, p95, std` của `rtt_ms`, `server_ms`, `network_ms` (bỏ `--warmup` yêu cầu đầu, chỉ tính yêu cầu `ok`), số lần nhận ra từng tên và số lỗi theo loại.

`source/client.py` (client mẫu của đề) cũng in thời gian khứ hồi của một lần gửi.

**Số đo tham khảo trên laptop** (client và server cùng máy qua `127.0.0.1`, CPU, ảnh mẫu; **chưa có mạng Wi-Fi/LAN thật**):
- `client.py` với 8 ảnh mẫu: server xử lý **60–87 ms**/ảnh, khứ hồi **72–98 ms**.
- `pi_client.py --image ... --runs 10 --headless` (9 yêu cầu sau warm-up):

  | (ms) | trung bình | trung vị | nhỏ nhất | lớn nhất | p95 |
  | :--- | ---: | ---: | ---: | ---: | ---: |
  | rtt | 115.5 | 107.0 | 97.2 | 141.2 | 139.0 |
  | server | 93.7 | 89.9 | 84.4 | 110.5 | 108.4 |
  | network | 21.8 | 16.6 | 12.8 | 30.7 | 30.6 |

Khi chạy thật từ Pi qua Wi-Fi, `network_ms` sẽ lớn hơn (ảnh 640x480 khoảng vài chục KB, base64 tăng thêm khoảng 33%). Số liệu cho báo cáo phải lấy từ lần chạy trên Pi.

### 6.4. Mở cổng 8000 trên laptop và kiểm tra từ Pi
Lần đầu chạy server, Windows có thể hiện hộp thoại *Windows Defender Firewall* cho `python.exe`: chọn cho phép cả **Private** và **Public**. Mạng của trường thường bị Windows xếp là *Public*. Hoặc mở **PowerShell bằng quyền Administrator** và chạy:
```powershell
New-NetFirewallRule -DisplayName "Lab5 Flask 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Any
```
Làm xong lab thì xóa bằng `Remove-NetFirewallRule -DisplayName "Lab5 Flask 8000"`.

Kiểm tra từ Pi:
```bash
curl http://<IP laptop>:8000/
curl http://<IP laptop>:8000/health
```
Phải thấy `OK!` và JSON có danh sách lớp. Nếu treo rồi báo timeout: firewall chưa mở, sai IP hoặc 2 máy khác mạng.

---

## 7. KIỂM THỬ KHÔNG CẦN RASPBERRY PI

Chạy server (mục 5.1) ở một terminal, rồi ở terminal khác (cwd `LAB5/source`):

```powershell
# Client mẫu của đề
.venv\Scripts\python client.py
.venv\Scripts\python client.py --image Dataset/sample/raw/vantoan/OIP.jpg --url http://127.0.0.1:8000/recog

# Client của Pi, gửi file ảnh thay cho camera
$env:PYTHONIOENCODING = "utf-8"
.venv\Scripts\python ../raspberry/pi_client.py --server http://127.0.0.1:8000 --image "Dataset/sample/raw/vanhau/OIP (2).jpg" --runs 10 --headless
```
- `client.py`: `--image` tương đối tính từ thư mục `source/`; mặc định là `Dataset/raw/vanhau/OIP.jpg` (đường dẫn của đề, không còn sau khi làm mục 4.1).
- `pi_client.py --image`: đường dẫn tính từ thư mục hiện tại. Không cần Picamera2 vì camera chỉ được nạp khi không có `--image`. CSV lưu vào `raspberry/results/`.
- `PYTHONIOENCODING=utf-8` tránh `UnicodeEncodeError` khi terminal Windows không dùng UTF-8 (Pi dùng UTF-8 nên không cần).

Kết quả nhóm đã kiểm thử trên laptop:
- Lệnh gốc của đề `python src/face_rec_flask.py` rồi `python client.py`: `vanhau`, 0.968.
- 8/8 ảnh mẫu nhận đúng; `pi_client.py --image ... --runs 10`: 10/10 `vanhau`, p = 0.979; CSV đủ 11 cột.
- Thiếu `image`, base64 rác, base64 không phải ảnh, gửi JSON thay vì form: **400** + `{"error": ...}`. `GET /recog`: 405.
- Ảnh trống, ảnh 1x1, 10x10: 200, `Unknown`, `num_faces` 0. JPEG xám, PNG có kênh alpha: 200.
- Ảnh ghép 2 mặt: `num_faces` 2, tên ngoài cùng là của mặt lớn nhất. Mặt sát mép ảnh: khung được giới hạn trong ảnh.
- Ảnh 1080p và 6 request song song: đều 200.
- Server tắt: `pi_client` ghi `conn_error` và chạy tiếp, không dừng chương trình.

---

## 8. CHECKLIST ẢNH CHỤP CHO BÁO CÁO

| # | Yêu cầu | Ảnh cần chụp | Phải thấy được |
| :---: | :---: | :--- | :--- |
| 1 | — | Terminal lệnh kiểm tra ở mục 3.1 | Python 3.10, TF 2.10.1, numpy 1.26.4 |
| 2 | 2 | Phần cứng: Pi 4 + Pi Camera v2.1 cắm cổng CSI | Cáp camera, Pi đang chạy |
| 3 | 2 | `rpicam-hello --list-cameras` trên Pi | Camera `imx219` |
| 4 | 1 | `capture.py` trong VNC, và thư mục ảnh vừa chụp | Bộ đếm, gợi ý tư thế; 30–50 ảnh mỗi người |
| 5 | 1 | Lệnh `scp` chép ảnh về laptop + cây thư mục `Dataset/raw` | Mỗi thành viên 1 thư mục, không còn `vanhau`/`vantoan` |
| 6 | 1 | Terminal `align_dataset_mtcnn.py` + vài ảnh trong `Dataset/processed` | Số ảnh căn chỉnh thành công; mặt 160x160 |
| 7 | 1 | Terminal `augment.py` + vài ảnh `_aug` | Số ảnh trước/sau; ảnh lật, đổi sáng, xoay, mờ, nhiễu |
| 8 | 1 | Terminal `classifier.py TRAIN` | Số lớp, số ảnh, *Saved classifier model* |
| 9 | 1 | Terminal `evaluate.py` | Độ chính xác **không tăng cường vs có tăng cường** (> 60%), ma trận nhầm lẫn |
| 10 | 2 | Terminal server lúc khởi động + trình duyệt mở `/health` | Warm-up xong, lắng nghe 0.0.0.0:8000, danh sách lớp |
| 11 | 2 | Lệnh mở firewall + `curl http://<IP laptop>:8000/health` trên Pi | Pi gọi được server qua LAN |
| 12 | 2 | `pi_client.py` có cửa sổ (VNC), **mỗi thành viên một ảnh** | Khung xanh, tên đúng + xác suất, RTT |
| 13 | 2 | Như ảnh 12 với người ngoài nhóm | `Unknown` (khung đỏ) |
| 14 | 2 | Terminal server khi Pi gửi ảnh | Dòng `Name: ..., Probability: ..., Faces: ...` |
| 15 | 3 | `pi_client.py --headless --runs 50` | Từng dòng chụp/nén/RTT/server/mạng và **bảng thống kê** cuối |
| 16 | 3 | File CSV mở bằng Excel | Đủ các cột ở mục 6.3 |
| 17 | 4 | Các đoạn code chính: `recognize()` + `decode_image()` của server, `recognize()` của `pi_client.py`, `augment_variants()` | Đối chiếu với giải thích ở mục 4–6 |

---

## 9. LỖI THƯỜNG GẶP

| Hiện tượng | Nguyên nhân & cách xử lý |
| :--- | :--- |
| `FileNotFoundError` / `NotFoundError` với `Models/20180402-114759.pb` | Chưa tải FaceNet. Tải từ link Google Drive ở mục 2, chép vào `source/Models/` |
| `FileNotFoundError: Models/facemodel.pkl` | Chưa chạy `classifier.py TRAIN` (mục 4.5) |
| `AttributeError` / `ModuleNotFoundError` của TensorFlow, lỗi `fromstring` | Đang chạy bằng Python của hệ thống thay vì `.venv`. Dùng `.venv\Scripts\python` |
| `pip install` báo lỗi đường dẫn quá dài (`No such file or directory` với đường dẫn rất dài) | Dùng `uv` (mục 3.1), hoặc bật *LongPathsEnabled* trong Windows, hoặc để dự án ở đường dẫn ngắn |
| Kết quả có tên `vanhau` / `vantoan` | Chưa bỏ lớp mẫu khỏi `Dataset/processed`, hoặc `Dataset/processed_aug` còn lớp cũ. Làm lại mục 4.1, xóa `Dataset/processed_aug`, chạy lại augment + TRAIN |
| `AssertionError: There must be at least one image for each class` | Có thư mục người mà không căn chỉnh được ảnh nào. Xem dòng *Unable to align* lúc align; chụp lại rõ mặt hơn |
| Toàn bộ trả `Unknown` dù đúng người | Quá ít ảnh nên xác suất thấp: chụp thêm, train trên `processed_aug`. Tạm thời có thể hạ ngưỡng, ví dụ `--threshold 0.6` |
| Nhận nhầm người | Ảnh train và ảnh nhận diện khác điều kiện (đèn, khoảng cách): chụp ảnh train bằng chính Pi ở nơi sẽ demo. Kiểm tra ảnh trong `Dataset/processed` có đúng mặt người đó không |
| Người lạ vẫn được gán tên với xác suất cao | SVM chỉ chọn giữa các lớp đã học (không có lớp "người lạ"); ngưỡng chỉ giảm được một phần. Tăng `--threshold` nếu cần |
| Pi báo `conn_error` | Sai IP laptop (IP đổi theo DHCP, chạy lại `ipconfig`), 2 máy khác mạng, hoặc firewall chặn cổng 8000 (mục 6.4) |
| Pi báo `timeout` | Server bận hoặc mạng chậm; tăng `--timeout`. Request đầu tiên đã được warm-up nên không nên chậm |
| Pi báo `http_400` | Ảnh gửi lên rỗng hoặc hỏng; xem dòng lỗi in kèm |
| `error: thiếu --server` | Chưa truyền `--server` hoặc chưa `export LAB5_SERVER=...` |
| `Không nạp được picamera2` | Chưa `sudo apt install -y python3-picamera2`, hoặc đang chạy trong venv tạo không có `--system-site-packages` |
| `No cameras available` / camera không có trong `rpicam-hello --list-cameras` | Cáp CSI cắm ngược hoặc lỏng (tắt Pi rồi cắm lại). Bookworm: không bật *Legacy Camera* |
| `Device or resource busy` / `Camera __init__ sequence did not complete` | Một chương trình khác đang giữ camera (`rpicam-hello`, `capture.py` chạy song song). Tắt nó trước |
| Qua SSH báo `Không có màn hình (DISPLAY), tự chuyển sang --headless` | Bình thường. Muốn có cửa sổ thì chạy trong VNC hoặc màn hình của Pi |
| `UnicodeEncodeError` khi chạy `pi_client.py` trên Windows | Terminal không dùng UTF-8: `$env:PYTHONIOENCODING = "utf-8"` |
| `OSError: [WinError 10048]` / cổng 8000 đã bị chiếm | Server cũ chưa tắt hoặc chương trình khác dùng cổng 8000. Tắt nó hoặc chạy `--port 8001` (và đổi `--server` trên Pi, rule firewall) |
| TensorFlow in nhiều cảnh báo (`oneDNN`, `cudart64_110.dll not found`) | Không ảnh hưởng: lab chạy bằng CPU |

---

## 10. TÀI LIỆU THAM KHẢO
- David Sandberg – FaceNet (TensorFlow): https://github.com/davidsandberg/facenet
- F. Schroff, D. Kalenichenko, J. Philbin – *FaceNet: A Unified Embedding for Face Recognition and Clustering* (CVPR 2015): https://arxiv.org/abs/1503.03832
- K. Zhang và cộng sự – *Joint Face Detection and Alignment using Multi-task Cascaded Convolutional Networks* (MTCNN): https://arxiv.org/abs/1604.02878
- scikit-learn – SVC, `probability=True` và Platt scaling: https://scikit-learn.org/stable/modules/svm.html#scores-and-probabilities
- Raspberry Pi – Camera software (rpicam-apps): https://www.raspberrypi.com/documentation/computers/camera_software.html
- Picamera2 manual: https://datasheets.raspberrypi.com/camera/picamera2-manual.pdf
- Flask – Deploying, chế độ debug: https://flask.palletsprojects.com/en/stable/debugging/
- TensorFlow – Cài đặt trên Windows (GPU native tới 2.10): https://www.tensorflow.org/install/pip#windows-native
- uv – Python package manager: https://docs.astral.sh/uv/
