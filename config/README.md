# Module Cấu hình & Hiệu chuẩn (`config/`)

Quản lý tập trung toàn bộ cấu hình runtime, tham số xử lý ảnh, cổng Serial và các tệp hiệu chuẩn bàn cờ.

## Thành phần

- `settings.py` (được re-export qua `config/__init__.py`):
  - Đọc biến môi trường từ `.env` (khi chạy trong môi trường có load env) hoặc fallback về giá trị mặc định an toàn.
  - Tự động phân giải đường dẫn model YOLO (`software/vision/models/`), tệp hiệu chuẩn (`config/calibration/`) và binary engine (`pikafish.exe`, `eleeye.exe`, `wukong-xiangqi-main/...`) từ `PROJECT_ROOT`.
  - Khai báo kích thước vật lý bàn cờ (`REAL_WIDTH_A1_A9 = 238 mm`, `REAL_HEIGHT_A1_J1 = 240 mm`), gốc tọa độ robot (`OFFSET_X = 119 mm`, `OFFSET_Y = 200 mm`), tọa độ khay ăn quân (`CAPTURE_BIN_POINT`), và bảng ánh xạ 14 lớp quân cờ sang ký hiệu FEN (`FEN_MAP`).
- `calibration/`:
  - `board_homography.json`: Ma trận biến đổi phối cảnh `3x3` và 4 góc đã chọn.
  - `board_reference_points.json` / `.csv`: Tọa độ pixel & tọa độ robot (`mm`) của 90 giao điểm chuẩn `A1`–`J9`.
  - `grid_coordinates.csv`: Bảng trạng thái lưới ở lần quét gần nhất.
  - `robot_command.json`: Bản ghi JSON lệnh di chuyển gần nhất gửi cho Arduino.
