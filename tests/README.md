# Bộ kiểm thử tự động (`tests/`)

Các bài test đơn vị và tích hợp chạy bằng `unittest` với camera, Serial và bộ dò lưới giả lập (không mở phần cứng thật).

## Phạm vi kiểm thử (44 test cases)

- `test_engine_measurement.py`: Kiểm tra luồng chơi cờ kết hợp đo (`play_and_measure.py`), phát hiện nước đi người chơi, từ chối nước engine sai luật, ăn quân (`measure_capture`), kiểm tra khả năng firmware và khóa lệnh trước khi hiệu chuẩn xong.
- `test_measure_suction_error.py`: Kiểm tra biến đổi phối cảnh 4 góc (`PerspectiveTests`), nạp/lưu 90 điểm chuẩn (`StartupReferenceTests`), giao thức Serial `MEASURE_READY`/`MEASURE_DONE` (`ProtocolTests`) và phép tính sai số mm (`MeasurementTests`).
- `test_red_cross.py`: Kiểm tra thuật toán nhận diện giao hai nét đỏ (`detect_red_cross`) khi xoay góc, nhánh không đều hoặc có mảng sơn lệch tâm.

## Cách chạy

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```
