# Module Đo lường & Đánh giá Sai số (`software/measurement/`)

Tập hợp các công cụ đo thực nghiệm độ chính xác gắp/đặt của cánh tay SCARA và độ chính xác nhận diện YOLO.

## Danh sách file

| File | Chức năng |
|---|---|
| `piece_accuracy.py` | Chơi cờ kết hợp đo sai lệch giữa tâm quân cờ sau khi robot đặt (theo YOLO) và giao điểm chuẩn (`dx_mm`, `dy_mm`, `error_mm`, `error_percent`), tự động xuất `measurements.csv`, `summary.json`, `coordinate_errors.xlsx` và ảnh zoom sai lệch. |
| `measure_suction_error.py` | Chương trình đo tâm giác hút độc lập theo lộ trình ô (`--route A1 A3 ...`), phát hiện giao hai nét đỏ (`red_cross.py`) hoặc chấm đen. |
| `capture_30_images.py` | Công cụ chụp chuỗi 30 khung hình phân giải cao (`2048x1536`) kèm timestamp từ camera để kiểm tra độ ổn định cơ học/quang học. |
| `filter_moved_piece_errors.py` | Lọc hậu kỳ các quân thực sự di chuyển giữa hai ảnh chụp liên tiếp. |
| `summarize_position_errors.py` | Chuyển đổi log đo văn bản thành CSV và Excel tổng hợp (chỉ dùng thư viện chuẩn Python). |
| `create_measurement_report.py` | Sinh tài liệu Word `.docx` mô tả phương pháp đo và công thức sai số. |
