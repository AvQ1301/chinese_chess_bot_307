# CCR3 — Chinese Chess Robot (Lab307)

> Hệ thống robot chơi cờ tướng tự động kết hợp **Thị giác máy tính (YOLO + Homography + OpenCV)**, **AI cờ tướng (Pikafish / Eleeye / Wukong)** và **cánh tay robot SCARA 2 bậc tự do** điều khiển qua Arduino Uno + CNC Shield V3.

---

## 1. Tổng quan hệ thống

**CCR3 (Chinese Chess Robot)** thực hiện trọn vẹn chu trình chơi cờ tướng vật lý theo thời gian thực:

1. **Thu nhận ảnh & Hiệu chỉnh phối cảnh**: Camera USB / Iriun chụp bàn cờ, hiệu chỉnh góc nghiêng về ảnh top-down `640×640` bằng ma trận Homography 4 góc.
2. **Trích xuất lưới 90 giao điểm (`A1`–`J9`)**: Khử nhiễu bóng quân, lọc hình thái học tìm đường ngang/dọc, kết hợp dữ liệu tham chiếu bàn trống (`board_reference_points.json`) để bù giao điểm bị che khuất.
3. **Nhận diện 14 lớp quân cờ (YOLO)**: Phát hiện vị trí và loại quân cờ (`r_general`..`r_soldier`, `b_general`..`b_soldier`), sinh chuỗi **FEN** chuẩn và kiểm tra tính hợp lệ nước đi của người chơi.
4. **Tính toán nước đi (Chess Engine)**: Giao tiếp giao thức UCI/UCCI với **Pikafish** (mặc định), **Eleeye** hoặc **Wukong** ở các mức ELO tùy chọn.
5. **Điều khiển cánh tay SCARA & Đo sai số**: Quy đổi tọa độ pixel sang tọa độ robot (`mm`), gửi lệnh JSON qua Serial tới Arduino để thực thi nước đi/ăn quân; hỗ trợ đo sai số tâm quân cờ và sai số tâm giác hút phục vụ đánh giá thực nghiệm.

```
Camera (Iriun / USB)
   │
   ▼
Homography Warp + Morphological Grid + YOLO Detection  ──►  FEN + Move Validation
                                                                   │
                                                                   ▼
Arduino Uno (SCARA IK + Stepper + Relay) ◄── Serial JSON ◄── Xiangqi Engine (Pikafish)
```

---

## 2. Cấu trúc thư mục

```text
chinese_chess_bot_307/
├── README.md                              # Tài liệu tổng quan & hướng dẫn vận hành
├── CONTRIBUTING.md                        # Quy chuẩn branch, commit, docstring & Git LFS
├── LICENSE                                # Giấy phép MIT
├── requirements.txt                       # Thư viện Python cần thiết
├── .env.example                           # Biến môi trường mẫu (copy thành .env khi chạy)
├── .gitignore                             # Loại trừ file tạm, .venv, binary engine, ảnh raw, best_val_loss.pt
│
├── testrobot.py                           # Launcher gốc: chơi cờ tự động (play_robot)
├── testrobot_measure.py                   # Launcher gốc: chơi cờ + đo tâm giác hút
├── testrobot_piece_accuracy.py            # Launcher gốc: chơi cờ + đo sai lệch tâm quân (Excel)
├── measure_suction_error.py               # Launcher gốc: đo tâm giác hút độc lập theo lộ trình
│
├── config/                                # Cấu hình tập trung & dữ liệu hiệu chuẩn
│   ├── __init__.py                        # Re-export toàn bộ thông số cấu hình
│   ├── settings.py                        # Đọc env, tham số camera/lưới/serial/robot & resolve đường dẫn
│   ├── README.md                          # Giải thích từng nhóm thông số cấu hình
│   └── calibration/                       # Mốc tọa độ tham chiếu & ma trận Homography mẫu
│       ├── board_homography.json
│       ├── board_reference_points.json
│       ├── board_reference_points.csv
│       ├── grid_coordinates.csv
│       └── robot_command.json
│
├── software/                              # Mã nguồn phần mềm điều khiển trên PC/Pi
│   ├── vision/                            # Thị giác máy tính & mô hình nhận diện
│   │   ├── board_vision.py                # Homography, tách lưới 90 điểm, bù che khuất, sinh FEN
│   │   ├── camera_capture.py              # Mở camera Iriun/DirectShow/MSMF ổn định
│   │   ├── red_cross.py                   # Thuật toán tìm giao hai nét đỏ trên tâm giác hút
│   │   └── models/                        # Trọng số YOLO (*.pt)
│   │       ├── best (5).pt                # YOLOv8m (~50 MB, có sẵn trong repo)
│   │       ├── best (7).pt                # RT-DETR (~63 MB, có sẵn trong repo)
│   │       └── best_val_loss.pt           # YOLOv10m (~127 MB, tải từ Releases/Drive đặt vào đây)
│   ├── chess_engine/                      # Giao tiếp AI cờ tướng & luật nước đi
│   │   └── engines.py                     # PikafishEngine, EleeyeEngine, WukongEngine + luật cờ tướng
│   ├── control/                           # Giao tiếp phần cứng Robot
│   │   ├── robot_interface.py             # Đóng gói payload tọa độ & truyền JSON qua PySerial
│   │   ├── robot_reader.py                # Script đọc/mô phỏng hàng đợi robot_command.json
│   │   ├── kinematics/                    # Sketch động học tham khảo của nhóm
│   │   └── calibration/                   # Sketch hiệu chuẩn trục Z tham khảo
│   ├── game_manager/                      # Điều phối vòng lặp trận đấu
│   │   ├── main.py                        # CLI thống nhất (--mode play|measure|accuracy|suction)
│   │   ├── play_robot.py                  # Chế độ chơi cờ tiêu chuẩn
│   │   └── play_and_measure.py            # Chế độ vừa chơi với engine vừa đo sai số giác hút
│   ├── measurement/                       # Công cụ đo lường & xuất báo cáo thực nghiệm
│   │   ├── piece_accuracy.py              # Đo sai số vị trí quân cờ sau khi robot đặt (CSV/XLSX)
│   │   ├── measure_suction_error.py       # Đo tâm giác hút độc lập theo các ô chỉ định
│   │   ├── capture_30_images.py           # Chụp chuỗi 30 ảnh phân giải cao từ camera
│   │   ├── filter_moved_piece_errors.py   # Lọc sai số riêng các quân có dịch chuyển
│   │   ├── summarize_position_errors.py   # Chuyển log đo thành CSV/Excel
│   │   └── create_measurement_report.py   # Tạo báo cáo Word (.docx) phương pháp đo
│   └── legacy/                            # Mã nguồn tham khảo các phiên bản trước (Hough / v1)
│
├── firmware/                              # Firmware nhúng Arduino / PlatformIO
│   ├── README.md                          # Mô tả chân cắm, thông số SCARA & giao thức Serial
│   ├── platformio.ini                     # Cấu hình PlatformIO (Mega 2560)
│   ├── src/main.cpp                       # Khung firmware PlatformIO
│   ├── robotchess_uno/                    # Firmware chính cho Arduino Uno + CNC Shield V3
│   ├── robotchess_measure/                # Firmware đo tâm giác hút + hỗ trợ ăn quân
│   └── legacy/                            # Các phiên bản firmware thử nghiệm cũ
│
├── tests/                                 # Bộ kiểm thử tự động (44 unit & integration tests)
│   ├── test_engine_measurement.py
│   ├── test_measure_suction_error.py
│   └── test_red_cross.py
│
├── docs/                                  # Tài liệu thiết kế, hướng dẫn & báo cáo sai số
│   ├── architecture.md
│   ├── assembly_guide.md
│   ├── bom.md
│   ├── wiring_diagram.md
│   ├── guides/                            # Hướng dẫn chi tiết chơi cờ & đo thực nghiệm
│   └── reports/                           # Báo cáo PPTX, DOCX, XLSX tổng hợp sai số
│
├── scripts/                               # Scripts khởi tạo & chạy nhanh (PowerShell / Bash)
├── datasets/                              # Dữ liệu huấn luyện & chú thích dataset
├── hardware/                              # Thư mục lưu file cơ khí/CAD/PCB
└── simulation/                            # Thư mục lưu mô phỏng URDF/MATLAB/Gazebo
```

---

## 3. Yêu cầu hệ thống & Cài đặt

### 3.1. Phần cứng & Engine ngoài
- **Vi điều khiển**: Arduino Uno + CNC Shield V3 + LCD I2C 16x2 (`0x27`), cánh tay SCARA ($L_1 = 290\text{ mm}$, $L_2 = 180\text{ mm}$).
- **Camera**: Webcam USB hoặc điện thoại qua **Iriun Webcam**.
- **Engine cờ tướng** *(không commit file `.exe`/`.nnue` lên Git — đặt tại thư mục gốc khi chạy)*:
  - `pikafish.exe` + `pikafish.nnue` (mức Hard / Unlimited, tải từ [Pikafish](https://github.com/official-pikafish/Pikafish))
  - `eleeye.exe` (tùy chọn mức Medium)
  - `wukong-xiangqi-main/wukong-xiangqi-main/src/engine/uci.js` + Node.js (tùy chọn mức Easy)

### 3.2. Cài đặt môi trường Python

```powershell
# 1. Clone repo
git clone https://github.com/tamvu317/chinese_chess_bot_307.git
cd chinese_chess_bot_307

# 2. Tạo môi trường ảo (Windows PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt

# 3. Tạo file cấu hình cục bộ
Copy-Item .env.example .env
```

- Tải `best_val_loss.pt` (~127 MB, vượt giới hạn 100 MB của GitHub trên public fork) từ **GitHub Releases / Drive** và đặt vào `software/vision/models/best_val_loss.pt`, hoặc tạm đổi `MODEL_PATH=software/vision/models/best (5).pt` trong `.env` để chạy ngay với YOLOv8m có sẵn.

Chỉnh các thông số trong `.env` cho đúng máy của bạn (`CAMERA_INDEX`, `ARDUINO_PORT`, `MODEL_PATH`, `CONF_THRESHOLD`).

---

## 4. Hướng dẫn sử dụng

> [!TIP]
> **Người mới tải dự án về lần đầu**: xem hướng dẫn chi tiết từng bước từ lúc clone đến lúc robot gắp quân tại **[docs/guides/HUONG_DAN_CAI_DAT_VA_CHAY_ROBOT.md](docs/guides/HUONG_DAN_CAI_DAT_VA_CHAY_ROBOT.md)**.

### 4.1. Nạp Firmware vào Arduino Uno
- Chế độ **chơi cờ thông thường**: nạp [firmware/robotchess_uno/robotchess_uno.ino](firmware/robotchess_uno/robotchess_uno.ino).
- Chế độ **chơi cờ & đo tâm giác hút**: nạp [firmware/robotchess_measure/robotchess_measure.ino](firmware/robotchess_measure/robotchess_measure.ino).

### 4.2. Chạy các chế độ từ thư mục gốc

```powershell
# Chơi cờ tự động (khởi động camera Iriun -> chọn 4 góc -> lưu lưới -> chơi)
.\.venv\Scripts\python.exe testrobot.py

# Chơi cờ + đo sai số vị trí quân cờ (xuất CSV & Excel)
.\.venv\Scripts\python.exe testrobot_piece_accuracy.py

# Chơi cờ + đo tâm giác hút (cần firmware robotchess_measure.ino)
.\.venv\Scripts\python.exe testrobot_measure.py --difficulty hard

# Đo tâm giác hút độc lập theo lộ trình chỉ định
.\.venv\Scripts\python.exe measure_suction_error.py --route A1 A3

# Hoặc dùng launcher hợp nhất / PowerShell helper
.\.venv\Scripts\python.exe -m software.game_manager.main --mode play
.\scripts\run.ps1 -Mode play
```

### 4.3. Phím điều khiển chính (trên cửa sổ OpenCV)
- **`H`**: Click 4 góc bàn cờ (`Trên-trái → Trên-phải → Dưới-phải → Dưới-trái`) rồi nhấn `ENTER` để lưu Homography.
- **`SPACE` / `G`**: Khi bàn cờ **trống**, chụp và lưu mốc tọa độ 90 giao điểm (`A1`–`J9`).
- **`1` / `2` / `3` / `E` / `Z` / `X` / `U`**: Chọn độ khó engine trước khi bắt đầu ván đấu.
- **`A`**: Người chơi đi trước / Xác nhận người chơi đã đi xong để camera quét FEN và robot đi nước tiếp theo.
- **`B`**: Robot đi trước (khi chưa bắt đầu) hoặc xác nhận đầu hàng (trong ván).
- **`D`** *(trong `testrobot_piece_accuracy.py`)*: Detect nhanh tâm các quân cờ hiện tại ra CSV mà không di chuyển robot.
- **`Q`**: Thoát chương trình an toàn.

---

## 5. Mô hình nhận diện quân cờ (YOLO)

Các trọng số nằm tại `software/vision/models/` cho 14 lớp quân cờ (`r_general`, `r_advisor`, `r_elephant`, `r_horse`, `r_chariot`, `r_cannon`, `r_soldier`, `b_*`):

| File trọng số | Kiến trúc | Trạng thái trên GitHub | Ghi chú |
|---|---|---|---|
| `best_val_loss.pt` | **YOLOv10m** | Tải riêng (~127 MB) | Mặc định; tốc độ suy luận nhanh và độ tin cậy cao nhất trên kiểm thử thực tế |
| `best (5).pt` | **YOLOv8m** | Có sẵn (~50 MB) | Mô hình ổn định (`imgsz=800`), dùng chạy ngay hoặc đối chứng |
| `best (7).pt` | **RT-DETR** | Có sẵn (~63 MB) | Mô hình thử nghiệm kiến trúc Transformer |

Xem thêm tại [software/vision/models/README.md](software/vision/models/README.md).

---

## 6. Kiểm thử tự động (Unit & Integration Tests)

Bộ kiểm thử chạy hoàn toàn ngoại tuyến bằng camera/serial giả lập (không cần kết nối Arduino hay camera thật):

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

---

## 7. Tài liệu chi tiết

- [Hướng dẫn cài đặt & chạy robot từ A–Z](docs/guides/HUONG_DAN_CAI_DAT_VA_CHAY_ROBOT.md)
- [Kiến trúc hệ thống](docs/architecture.md)
- [Hướng dẫn chơi cờ và đo tâm giác hút](docs/guides/HUONG_DAN_CHOI_CO_VA_DO.md)
- [Hướng dẫn đo sai số giác hút độc lập](docs/guides/HUONG_DAN_DO_TAM_GIAC_HUT.md)
- [Sơ đồ đấu nối & BOM phần cứng](docs/wiring_diagram.md) · [Danh mục linh kiện](docs/bom.md)
- [Quy chuẩn đóng góp (PR & Branching)](CONTRIBUTING.md)

## Giấy phép

Phân phối theo giấy phép [MIT](LICENSE) — Lab307, Đại học Bách khoa Hà Nội (HUST).
