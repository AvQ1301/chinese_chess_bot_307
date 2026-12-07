# Kiến trúc hệ thống (System Architecture) — CCR3

## 1. Luồng xử lý tổng thể

```
┌──────────────────┐     ┌─────────────────────────┐     ┌─────────────────────────┐
│  Camera (Iriun)  │────►│   software/vision/       │────►│   software/chess_engine/ │
│  640x640 topdown │     │  • Homography warp       │     │  • Pikafish / Eleeye /  │
└──────────────────┘     │  • Grid (90 giao điểm)   │     │    Wukong (UCI/UCCI)    │
                         │  • YOLO (14 lớp quân)    │     │  • Kiểm tra hợp lệ nước │
                         │  • Sinh FEN + tọa độ mm  │     └───────────┬─────────────┘
                         └─────────────────────────┘                 │ bestmove (UCCI)
                                                                     ▼
┌──────────────────┐     ┌─────────────────────────┐     ┌─────────────────────────┐
│ Arduino Uno +    │◄────│  software/control/       │◄────│ software/game_manager/  │
│ CNC Shield V3    │     │  • JSON payload builder  │     │  • Chọn chế độ chơi/đo  │
│ • SCARA IK (L1,L2)│     │  • PySerial + ACK/DONE   │     │  • Cập nhật trạng thái  │
│ • Relay giác hút │     └─────────────────────────┘     │  • Hiển thị LCD 16x2    │
└──────────────────┘                                     └─────────────────────────┘
```

## 2. Phân tách trách nhiệm từng tầng

### 2.1. `config/` — Cấu hình & Hiệu chuẩn tập trung
- `config/settings.py`: Đọc biến môi trường (`.env`), cung cấp hằng số phần cứng (`REAL_WIDTH_A1_A9 = 238 mm`, `REAL_HEIGHT_A1_J1 = 240 mm`, `OFFSET_X = 119 mm`, `OFFSET_Y = 200 mm`), ngưỡng lọc lưới, cổng Serial, và tự động phân giải đường dẫn model/engine/hiệu chuẩn từ gốc dự án.
- `config/calibration/`: Lưu trữ ma trận `board_homography.json`, 90 điểm lưới chuẩn `board_reference_points.json`/`.csv`, bảng tọa độ sống `grid_coordinates.csv` và gói lệnh mẫu `robot_command.json`.

### 2.2. `software/vision/` — Thị giác máy tính
- `camera_capture.py`: Thử tuần tự các backend DirectShow, MSMF và AUTO trên Windows để đảm bảo lấy được frame hợp lệ từ Iriun / webcam.
- `board_vision.py`:
  1. Biến đổi phối cảnh Homography 4 góc sang ảnh phẳng `640×640`.
  2. Che bóng quân cờ và trích xuất đường ngang/dọc bằng phép toán hình thái học (`detect_grid_points`).
  3. Ghép lưới hiện tại với lưới chuẩn 90 điểm (`merge_with_reference`), ưu tiên tâm quân phát hiện khi giao điểm bị quân cờ che khuất.
  4. Ánh xạ tâm quân sang ký hiệu FEN (`generate_fen_and_mapping`).
- `red_cross.py`: Trích xuất giao điểm hai nét đỏ trên giác hút (HSV mask + HoughLinesP + ghép cặp trực giao) để đo sai số cơ khí độc lập với YOLO.
- `models/`: Lưu các trọng số đã huấn luyện (`best_val_loss.pt` — YOLOv10m, `best (5).pt` — YOLOv8m, `best (7).pt` — RT-DETR).

### 2.3. `software/chess_engine/` — AI Cờ Tướng & Kiểm tra Luật
- `engines.py`:
  - `PikafishEngine`: Hỗ trợ giới hạn ELO / Skill Level, tìm nước đi tối ưu theo `THINK_TIME_MS`.
  - `EleeyeEngine` & `WukongEngine`: Engine dự phòng theo các mức độ khó khác nhau.
  - `validate_opponent_transition`: Kiểm tra sự thay đổi bàn cờ giữa hai lượt (chỉ chấp nhận 1 nước đi hợp lệ theo luật Cờ tướng).

### 2.4. `software/control/` — Giao tiếp Điều khiển Robot
- `robot_interface.py`: Sinh payload JSON gồm 1 bước (`mode_1_move`) hoặc 2 bước khi ăn quân (`mode_2_capture`: gắp quân bị ăn ra khay `CAPTURE_BIN` rồi di chuyển quân mình), gửi qua Serial (`9600 baud`) và đọc phản hồi từ Arduino.
- `robot_reader.py`: Công cụ đọc `robot_command.json` để kiểm thử offline luồng lệnh robot.

### 2.5. `software/game_manager/` & `software/measurement/`
- `play_robot.py`: Vòng lặp chơi cờ tiêu chuẩn với LCD hiển thị trạng thái.
- `play_and_measure.py`: Chơi cờ đồng thời dừng tại vị trí thả quân để đo tâm giác hút sau mỗi nước đi.
- `piece_accuracy.py`: Ghi lại sai số tâm quân cờ (`dx_mm`, `dy_mm`, `error_mm`, `error_percent`) sau mỗi nước robot đặt, xuất CSV, JSON và Excel kèm ảnh phóng đại.
- `measure_suction_error.py`: Chạy chu trình đo lặp theo lộ trình ô chỉ định.

### 2.6. `firmware/` — Vi điều khiển Arduino
- `robotchess_uno/robotchess_uno.ino`: Nhận chuỗi tọa độ qua Serial, giải động học ngược SCARA 2 khâu ($L_1 = 290\text{ mm}, L_2 = 180\text{ mm}$), điều khiển stepper X/Y/Z qua CNC Shield V3 và relay bơm/van hút.
- `robotchess_measure/robotchess_measure.ino`: Bổ sung giao thức đồng bộ `MEASURE_ACCEPTED`, `MEASURE_READY`, `MEASURE_DONE` và hỗ trợ `measure_capture` để Python chụp đúng thời điểm robot dừng tại đích.
