# Module Điều phối Trận đấu (`software/game_manager/`)

Điều phối toàn bộ vòng lặp ván đấu từ camera, nhận diện bàn cờ, gọi engine cờ tướng đến gửi lệnh cho robot.

## Thành phần

| File | Chức năng |
|---|---|
| `main.py` | CLI hợp nhất hỗ trợ `--mode play \| measure \| accuracy \| suction`. |
| `play_robot.py` | Chế độ chơi cờ tự động chuẩn (gọi qua launcher gốc `testrobot.py`): chọn 4 góc (`H`), lưu 90 điểm (`SPACE`), chọn ELO (`1`/`2`/`3`/`E`/`Z`/`X`/`U`), nhấn `A` sau mỗi nước đi của người chơi. |
| `play_and_measure.py` | Chế độ vừa chơi cờ theo engine vừa tự động dừng tại điểm thả quân để đo sai số tâm giác hút (gọi qua launcher gốc `testrobot_measure.py`). |
