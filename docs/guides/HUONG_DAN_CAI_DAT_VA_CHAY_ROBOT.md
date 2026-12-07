# Hướng dẫn cài đặt và chạy Robot Cờ Tướng (CCR3)

Tài liệu từng bước giúp người mới tải (clone) dự án từ GitHub về có thể cài đặt đầy đủ môi trường, nạp firmware, hiệu chuẩn camera và chơi cờ với robot.

---

## 1. Chạy file nào? (Chọn đúng chế độ)

Tất cả lệnh bên dưới đều chạy từ **thư mục gốc của dự án**:

| Mục đích sử dụng | Lệnh chạy khuyến nghị | Firmware Arduino tương ứng |
|---|---|---|
| **Chơi cờ tự động (chế độ chính)** | `.\.venv\Scripts\python.exe testrobot.py` | `firmware/robotchess_uno/robotchess_uno.ino` |
| **Chơi cờ + đo sai lệch vị trí quân (xuất Excel)** | `.\.venv\Scripts\python.exe testrobot_piece_accuracy.py` | `firmware/robotchess_uno/robotchess_uno.ino` |
| **Chơi cờ + đo tâm giác hút sau mỗi nước** | `.\.venv\Scripts\python.exe testrobot_measure.py --difficulty hard` | `firmware/robotchess_measure/robotchess_measure.ino` |
| **Đo tâm giác hút độc lập theo lộ trình ô** | `.\.venv\Scripts\python.exe measure_suction_error.py --route A1 A3` | `firmware/robotchess_measure/robotchess_measure.ino` |
| **Chạy qua launcher hợp nhất / PowerShell** | `.\scripts\run.ps1 -Mode play` *(hoặc `measure`, `accuracy`, `suction`, `test`)* | Theo chế độ tương ứng |

> [!TIP]
> Nếu chỉ muốn chạy bộ kiểm thử phần mềm mà **không cần phần cứng thật**:
> ```powershell
> .\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
> ```

---

## 2. Cài đặt sau khi tải dự án về máy

### Bước 2.1. Clone repository & tạo môi trường Python

```powershell
git clone https://github.com/tamvu317/chinese_chess_bot_307.git
cd chinese_chess_bot_307
git checkout feature/tam-ccr3-structured   # (bỏ qua nếu đã merge vào main)

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt
```

### Bước 2.2. Chuẩn bị file ngoài Git (Engine & Trọng số YOLO)

Vì file binary thực thi và file nặng > 100 MB không được đưa lên GitHub trên fork công khai, cần chuẩn bị thêm:

1. **Chess Engine (`pikafish.exe` + `pikafish.nnue`)** *(bắt buộc cho mức Hard/mặc định)*:
   - Tải bản Windows tại https://github.com/official-pikafish/Pikafish
   - Đặt `pikafish.exe` và `pikafish.nnue` vào **thư mục gốc dự án**.
   - *(Tùy chọn)* Đặt thêm `eleeye.exe` (mức Medium) hoặc `wukong-xiangqi-main/wukong-xiangqi-main/src/engine/uci.js` + Node.js (mức Easy).
2. **Trọng số YOLO (`software/vision/models/`)**:
   - Trong repo đã có sẵn **`best (5).pt`** (YOLOv8m) và **`best (7).pt`** (RT-DETR).
   - Nếu bạn có file **`best_val_loss.pt`** (YOLOv10m, ~127 MB — tải từ Releases/Google Drive của nhóm), chép vào `software/vision/models/best_val_loss.pt`.
   - Nếu **chưa có** `best_val_loss.pt` và muốn chạy ngay bằng YOLOv8m có sẵn trong repo, sửa dòng `MODEL_PATH` trong `.env` (ở bước 2.3) thành:
     ```ini
     MODEL_PATH=software/vision/models/best (5).pt
     ```

### Bước 2.3. Tạo file cấu hình `.env`

Copy tệp mẫu `.env.example` thành `.env` tại thư mục gốc (`config/settings.py` tự động nạp `.env` khi chạy):

```powershell
Copy-Item .env.example .env
```

Mở `.env` và kiểm tra các thông số quan trọng nhất cho máy của bạn:

```ini
MODEL_PATH=software/vision/models/best_val_loss.pt   # Hoặc software/vision/models/best (5).pt
CONF_THRESHOLD=0.5                                    # Dùng 0.5 để tránh sót quân khi ánh sáng yếu
CAMERA_INDEX=0                                        # Thử 0, 1 hoặc 2 tương ứng camera Iriun
ENABLE_ARDUINO_SERIAL=true                            # Đặt false nếu muốn test camera + AI không cần nối Arduino
ARDUINO_PORT=COM5                                     # Kiểm tra cổng COM thực tế trong Device Manager / Arduino IDE
ARDUINO_BAUDRATE=9600
ROBOT_SIDE=b                                          # b = robot cầm quân Đen (đi sau), w = cầm quân Đỏ
```

---

## 3. Chuẩn bị phần cứng, Iriun Webcam & Firmware Arduino

### Bước 3.1. Nạp Firmware vào Arduino Uno
1. Mở Arduino IDE, chọn file **`firmware/robotchess_uno/robotchess_uno.ino`** (dùng cho `testrobot.py` và `testrobot_piece_accuracy.py`).
   *(Nếu chạy chế độ đo tâm giác hút `testrobot_measure.py` / `measure_suction_error.py`, nạp `firmware/robotchess_measure/robotchess_measure.ino`.)*
2. Chọn Board **Arduino Uno**, đúng cổng **COM**, cài thư viện `LiquidCrystal_I2C` (nếu IDE báo thiếu) rồi nhấn **Upload**.
3. **Đóng Serial Monitor** sau khi nạp xong để Python mở được cổng COM.

### Bước 3.2. Kiểm tra an toàn cơ khí trước khi cấp nguồn
- **Bắt buộc**: Đặt trục **Z ở vị trí nâng cao** trước khi bật nguồn hoặc reset Arduino (trục Z chưa có công tắc hành trình HOME).
- Đặt cánh tay SCARA ($L_1 = 290\text{ mm}, L_2 = 180\text{ mm}$) về tư thế Home ban đầu ($\theta_1 = 0^\circ, \theta_2 = 180^\circ$).
- Cố định bàn cờ trên mặt phẳng làm việc của robot.

### Bước 3.3. Kết nối Camera Iriun
1. Mở ứng dụng **Iriun Webcam** trên điện thoại và phần mềm **Iriun Webcam** trên PC (qua USB hoặc cùng Wi-Fi).
2. Cố định điện thoại hướng thẳng xuống bàn cờ sao cho thấy trọn vẹn cả 4 góc ngoài bàn cờ.
3. Đảm bảo không có ứng dụng khác (Zoom, Camera Windows, OBS...) đang chiếm camera.

---

## 4. Thao tác chạy robot chơi cờ (`testrobot.py`)

Chạy lệnh tại thư mục gốc dự án:

```powershell
.\.venv\Scripts\python.exe testrobot.py
```

Khi khởi động thành công, màn hình sẽ hiện 2 cửa sổ:
- **`LIVE CAMERA - Nhan SPACE de luu ban trong, A de tinh nuoc`**
- **`Control Panel`** (các thanh trượt chỉnh ngưỡng nhận diện đường lưới bàn cờ)

> [!IMPORTANT]
> Trước khi nhấn phím điều khiển trên cửa sổ `LIVE CAMERA`, hãy **tắt Caps Lock** và **tắt bộ gõ tiếng Việt (UniKey/EVKey)** để OpenCV nhận đúng các phím thường (`h`, `a`, `b`, `q`).

### Quy trình chuẩn từng bước

#### Bước A — Hiệu chuẩn 4 góc bàn cờ (Homography)
*(Thực hiện khi lần đầu chạy hoặc khi có dịch chuyển nhẹ camera/bàn cờ)*
1. Click chuột vào cửa sổ `LIVE CAMERA` để focus.
2. Nhấn phím **`h`** (chữ thường). Cửa sổ `HOMOGRAPHY CALIBRATION - Click 4 corners` sẽ mở ra.
3. Click chọn **4 góc ngoài cùng của bàn cờ** theo đúng thứ tự:
   1. **Trên-trái**
   2. **Trên-phải**
   3. **Dưới-phải**
   4. **Dưới-trái**
4. Nhấn **`ENTER`** để lưu vào `config/calibration/board_homography.json` (hoặc `ESC` để hủy). Từ lúc này ảnh live sẽ tự động được duỗi phẳng `640×640`.

#### Bước B — Lưu mốc tọa độ 90 giao điểm bàn trống
*(Lấy hết toàn bộ quân cờ khỏi bàn trước khi làm bước này)*
- **Nếu chạy `testrobot.py`**:
  1. Chọn độ khó trước trận bằng phím số (`1` = Easy/Wukong, `2` = Medium/Eleeye, `3` = Hard/Pikafish ELO 1900, `U`/`0` = Max Pikafish, `E`/`Z`/`X` = chỉnh ELO ±50).
  2. Bấm **`A`** (nếu lát nữa bạn đi trước) hoặc **`B`** (nếu robot đi trước) để vào trạng thái ván đấu. *(Lưu ý: nếu mới bấm `A`, hệ thống chỉ chờ đến khi bạn bấm `a` lần nữa mới tính nước — chưa quét quân ngay.)*
  3. Khi bàn cờ đang **trống hoàn toàn**, bấm **`SPACE`** để chụp và lưu đủ **90 giao điểm (`A1`–`J9`)** vào `config/calibration/board_reference_points.json`.
  4. Kiểm tra cửa sổ `KẾT QUẢ QUÉT AI (SNAPSHOT)`: nếu thiếu điểm (< 90), chỉnh thanh trượt `Threshold` (tăng/giảm tùy độ sáng) và `Line Length` trên `Control Panel` rồi bấm **`SPACE`** lại cho đến khi đủ 90 điểm.
  *(Mẹo: Nếu muốn lưu mốc 90 điểm ngay từ màn hình chờ trước khi bấm `A`/`B`, hoặc muốn bấm `D` kiểm tra riêng tọa độ tâm quân mà không chạy robot, hãy chạy `testrobot_piece_accuracy.py` và dùng phím `G`/`SPACE` ở bước chuẩn bị — cả hai file dùng chung thư mục lưu `config/calibration/`.)*

#### Bước C — Xếp quân & Chơi cờ
1. Xếp đủ **32 quân cờ** vào đúng vị trí xuất phát (không che khuất tầm nhìn camera bằng tay).
   - Nếu bạn đã chọn **`B`** (robot đi trước) ở Bước B, hãy bấm phím **`a`** (chữ thường) để camera chụp bàn cờ ban đầu và robot tự đánh nước đầu tiên.
   - Nếu bạn đã chọn **`A`** (người đi trước), hãy **đi 1 nước hợp lệ bằng tay**, rút tay khỏi bàn, rồi bấm phím **`a`** (chữ thường).
2. Sau mỗi lần bấm **`a`**:
   - Cửa sổ `SNAPSHOT` hiển thị lưới 90 điểm + nhãn quân cờ YOLO vừa nhận diện.
   - Terminal in mã **FEN**, kiểm tra nước đi hợp lệ của bạn, rồi gọi Pikafish tính nước đáp trả.
   - Python ghi lệnh vào `config/calibration/robot_command.json` và gửi lệnh `move ...` hoặc `capture ...` xuống Arduino.
   - Robot thực hiện gắp/đặt (hoặc gắp quân bị ăn ra khay rồi di chuyển quân robot) và tự về Home.
3. Khi màn hình/LCD báo **`Luot nguoi choi`**, bạn đi nước tiếp theo, rút tay ra khỏi vùng camera và bấm **`a`** lặp lại cho đến hết ván.
4. Để **đầu hàng** giữa ván: bấm **`b`** rồi xác nhận **`b`** (Có) hoặc **`a`** (Không). Để **thoát**: bấm **`q`**.

---

## 5. Xử lý sự cố thường gặp

| Hiện tượng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| `KHÔNG MỞ ĐƯỢC CAMERA SỐ ...` | Sai chỉ số `CAMERA_INDEX` hoặc chưa bật Iriun PC/điện thoại | Mở Iriun trước khi chạy; thử đổi `CAMERA_INDEX=0`, `1` hoặc `2` trong `.env`. |
| `Không tìm thấy file mô hình YOLO` | Chưa có `best_val_loss.pt` trong `software/vision/models/` | Chép `best_val_loss.pt` vào `software/vision/models/` hoặc đổi `MODEL_PATH=software/vision/models/best (5).pt` trong `.env`. |
| `Không tìm thấy file pikafish.exe` | Chưa đặt binary Pikafish tại thư mục gốc | Tải `pikafish.exe` + `pikafish.nnue` về đặt tại thư mục gốc dự án. |
| `CẢNH BÁO SERIAL: Access denied` / timeout | Arduino Serial Monitor đang mở hoặc sai cổng COM | Đóng Serial Monitor / Arduino IDE, kiểm tra đúng `ARDUINO_PORT` trong `.env`. Để test vision không cần robot, đặt `ENABLE_ARDUINO_SERIAL=false`. |
| Quét lưới `< 90` điểm khi bấm `SPACE` | Bàn cờ còn quân, chói sáng, hoặc ngưỡng nhị phân chưa hợp | Dọn sạch bàn cờ, giảm lóa đèn, chỉnh thanh trượt `Threshold` trên `Control Panel` rồi bấm `SPACE` lại. |
| Bấm `h` / `a` / `q` không phản hồi | Đang bật bộ gõ tiếng Việt hoặc Caps Lock, hoặc chưa focus cửa sổ `LIVE CAMERA` | Click vào cửa sổ `LIVE CAMERA`, tắt UniKey/Caps Lock và bấm phím thường. |
