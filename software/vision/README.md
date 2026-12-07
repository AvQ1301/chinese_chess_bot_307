# Module Thị giác máy tính (`software/vision/`)

Chịu trách nhiệm thu nhận hình ảnh từ camera, hiệu chỉnh phối cảnh bàn cờ, trích xuất 90 giao điểm `A1`–`J9` và ánh xạ kết quả YOLO sang mã FEN.

## Danh sách file

| File | Chức năng |
|---|---|
| `camera_capture.py` | Hàm `open_camera(index)` thử tuần tự các backend DirectShow / MSMF / AUTO trên Windows để kết nối ổn định với Iriun Webcam hoặc USB camera. |
| `board_vision.py` | Hiệu chỉnh Homography 4 góc (`compute_homography_from_corners`, `warp_frame_with_homography`), lọc đường lưới hình thái học (`detect_grid_points`), bù giao điểm bị che khuất từ lưới tham chiếu (`merge_with_reference`), và sinh FEN + tọa độ tâm (`generate_fen_and_mapping`). |
| `red_cross.py` | Thuật toán `detect_red_cross` tách mặt nạ HSV đỏ và dùng `HoughLinesP` tìm giao điểm hai nét đỏ gắn trên đầu giác hút robot. |
| `models/` | Thư mục chứa trọng số YOLO (`.pt`) được quản lý qua Git LFS. |
