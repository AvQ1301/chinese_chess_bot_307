# Trọng số nhận diện quân cờ (`software/vision/models/`)

Thư mục lưu các mô hình phát hiện 14 lớp quân cờ tướng (`r_general`, `r_advisor`, `r_elephant`, `r_horse`, `r_chariot`, `r_cannon`, `r_soldier`, `b_general`, `b_advisor`, `b_elephant`, `b_horse`, `b_chariot`, `b_cannon`, `b_soldier`).

## Danh sách mô hình

| File | Kiến trúc | Dung lượng | Trạng thái trên GitHub | Vai trò |
|---|---|---|---|---|
| `best_val_loss.pt` | **YOLOv10m** (`yolov10m.yaml`) | ~127 MB | Ngoài Git (>100 MB, fork công khai không hỗ trợ Git LFS) | **Mô hình mặc định** (`MODEL_PATH` trong `config/settings.py`). Đạt độ tin cậy cao (`0.933–0.966`) và nhận diện đủ 32/32 quân trên ảnh kiểm tra. |
| `best (5).pt` | **YOLOv8m** (`imgsz=800`) | ~50 MB | Có sẵn trong repo | Mô hình ổn định dùng chạy trực tiếp khi chưa tải `best_val_loss.pt` hoặc để đối chứng. |
| `best (7).pt` | **RT-DETR** | ~63 MB | Có sẵn trong repo | Mô hình thử nghiệm kiến trúc Transformer. |

## Thiết lập trọng số khi mới clone

1. Đặt file `best_val_loss.pt` (tải từ **GitHub Releases** hoặc **Google Drive** của nhóm) vào đúng đường dẫn `software/vision/models/best_val_loss.pt`.
2. Nếu chưa có `best_val_loss.pt` và muốn chạy ngay bằng mô hình có sẵn trong repo, đặt trong `.env`:
   ```ini
   MODEL_PATH=software/vision/models/best (5).pt
   ```

