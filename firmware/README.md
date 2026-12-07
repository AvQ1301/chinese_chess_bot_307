# Firmware Arduino / SCARA (`firmware/`)

Chứa các sketch điều khiển cánh tay robot SCARA 2 bậc tự do ($L_1 = 290\text{ mm}, L_2 = 180\text{ mm}$) + trục Z + relay giác hút chân không.

## Danh sách firmware

| Thư mục / File | Vi điều khiển | Chức năng & Ghi chú |
|---|---|---|
| `robotchess_uno/robotchess_uno.ino` | **Arduino Uno + CNC Shield V3** | **Firmware chơi cờ chính**: nhận lệnh JSON từ `play_robot.py` / `piece_accuracy.py`, hiển thị LCD I2C 16x2 (`0x27`), hỗ trợ `mode_1_move` và `mode_2_capture` (đưa quân bị ăn ra khay `graveX=170, graveY=315`), giới hạn bước `zPickupAngle = 50°`, `zLiftAngle = 65°`. |
| `robotchess_measure/robotchess_measure.ino` | **Arduino Uno + CNC Shield V3** | **Firmware đo tâm giác hút**: dùng cho `play_and_measure.py` và `measure_suction_error.py`. Giao thức đồng bộ `MEASURE_V1`, `MEASURE_CAPS capture`, `MEASURE_ACCEPTED`, `MEASURE_READY`, `MEASURE_DONE`; giữ robot đứng yên sau khi thả quân chờ tín hiệu `measure_continue`. |
| `legacy/robotchess_uno_v1.ino` | Arduino Uno + CNC Shield V3 | Bản trước của `robotchess_uno.ino`. |
| `legacy/robotchess_mega_test.ino` | Arduino Mega 2560 + RAMPS 1.6 | Bản thử nghiệm cũ trên Mega/RAMPS. |
| `platformio.ini` + `src/main.cpp` | Arduino Mega 2560 | Khung PlatformIO chuẩn của repo gốc. |

## Quy ước an toàn khi nạp firmware
1. **Trục Z chưa có công tắc hành trình HOME**: luôn đặt đầu hút ở vị trí nâng cao trước khi bật nguồn hoặc reset Arduino.
2. Đóng toàn bộ Serial Monitor / script Python đang giữ cổng COM trước khi nạp qua Arduino IDE.
3. Sau khi mở cổng COM, nhấn phím **`H`** trên giao diện Python (ở chế độ đo) để thực hiện chu trình Home XY.
