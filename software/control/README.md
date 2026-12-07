# Module Điều khiển Robot (`software/control/`)

Quản lý việc đóng gói lệnh di chuyển và truyền nhận dữ liệu với Arduino Uno qua cổng Serial.

## Thành phần

- `robot_interface.py`:
  - `build_point_payload`: Đóng gói nhãn ô (`A1`–`J9`), tọa độ robot (`x_mm`, `y_mm`) và tên quân cờ.
  - `write_robot_command`: Ghi nguyên tử lệnh ra tệp JSON (`robot_command.json`).
  - `send_command_to_arduino`: Mở/giữ kết nối PySerial (`9600 baud`), gửi JSON qua Serial và đọc dòng phản hồi từ firmware.
- `robot_reader.py`: Script theo dõi `robot_command.json` và ghi `robot_state.json` phục vụ mô phỏng luồng lệnh robot ngoại tuyến.
- `kinematics/` & `calibration/`: Các sketch Arduino hiệu chuẩn trục Z và động học tham khảo trước đó trong repo gốc.
