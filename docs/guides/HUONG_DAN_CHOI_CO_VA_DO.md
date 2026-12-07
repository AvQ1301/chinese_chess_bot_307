# Chơi cờ bằng engine và đo tâm giác hút trong cùng chương trình

Chạy **`testrobot_measure.py`** để chơi và đo. Bản này tái sử dụng engine, luật kiểm tra
nước đi, nhận diện YOLO và hệ tọa độ của project, kết hợp quy trình đo trong
`measure_suction_error.py`. File `testrobot.py` vẫn giữ nguyên.

Mặc định mới: tâm robot là **giao hai đường đỏ** (`--marker red-cross`). Sau khi robot
dừng, ảnh chụp hiển thị hai đường được khớp, tọa độ tâm, tọa độ đích, khoảng cách pixel
và ΔX/ΔY/khoảng cách mm. **S** xác nhận lưu, **C** tiếp tục như trước.
Nếu chưa thấy tâm: chỉnh `Red saturation` (giảm khi đỏ nhạt), `Search radius`, rồi
**Space** chụp lại. Phải thấy rõ bốn nhánh quanh giao điểm, mỗi nhánh khoảng 23 pixel
trở lên trên ảnh đã chuyển phối cảnh. Không tự lấy điểm gần đích nhất nếu có nhiều tâm.
Để dùng lại dấu đen, thêm `--marker black-dot`.

| Chương trình | Mục đích |
|---|---|
| `testrobot.py` | Chương trình chơi cờ gốc, không dừng đo tâm |
| `measure_suction_error.py` | Thí nghiệm theo nguồn/đích bạn chọn |
| `testrobot_measure.py` | Engine chọn nước; robot thực hiện rồi dừng chụp đo |

## Chuẩn bị và chạy

1. **Nạp lại** `firmware/robotchess_measure/robotchess_measure.ino` bản mới vào Arduino Uno.
   Bản mới có lệnh `measure_capture` để ăn quân. Chương trình kiểm tra khả năng này
   trước khi bắt đầu ván; bản firmware đo trước đó cần được cập nhật.
2. Đóng `testrobot.py`, chương trình đo riêng và Serial Monitor. Đặt Z ở vị trí nâng;
   tay robot ngoài vùng bàn. Giao hai nét đỏ ở đúng tâm giác hút, trên nền sáng, camera nhìn thấy
   được cả lúc robot đã thả quân và Z vẫn thấp.
3. Giữ camera/bàn cố định, để bàn trống và chạy:

```powershell
.\.venv\Scripts\python.exe testrobot_measure.py --difficulty hard
```

Có thể thêm `--camera 1 --port COM6`; mặc định lấy từ `config/settings.py`.
`--model` chọn trọng số YOLO cục bộ; mặc định là `software/vision/models/best_val_loss.pt` theo config hiện tại.
Chương trình không tự tải model nếu file bị thiếu.

4. Cửa sổ **Step 1 - Click TL TR BR BL** tự mở. Click 4 góc ngoài bàn theo thứ tự
   **trên-trái → trên-phải → dưới-phải → dưới-trái**, giống `testrobot.py`.
   Ảnh đứng yên từ click đầu; xem ảnh đã biến đổi ở `Perspective preview`.
   **R** chụp/chọn lại nếu sai; **Enter** lưu 4 góc và homography.
5. Sang **Step 2 - Capture empty board**, **G hoặc Space** chụp giao điểm,
   kiểm tra đủ 90 điểm và nhãn đúng, **Enter** lưu. Hoàn tất cả hai bước mới mở COM.
   Phối cảnh và mốc vừa chụp dùng chung cho chơi cờ và đo tâm; không cần file hiệu chuẩn cũ.
6. Nhấn **H** để Home XY khi Z đang nâng. Xếp cờ đúng hướng nhãn của project.
7. Chọn **1 = Wukong**, **2 = Eleeye**, **3 = Pikafish** trước khi bắt đầu ván.
   Mặc định `hard` là Pikafish; tương ứng dòng lệnh `--difficulty easy|medium|hard`.
   Có thể tăng thời gian tính, ví dụ `--think-ms 1000`.
8. Nhấn **A** nếu người chơi đi trước: chương trình chụp **thế cờ ban đầu trước khi bạn đi**.
   Sau đó bạn đi một nước rồi nhấn A lần nữa. Hoặc nhấn **B** từ màn hình bắt đầu nếu
   robot đi trước. Mặc định robot quân đen (`b`); `--robot-side w` chọn quân đỏ.

## Mỗi lượt chơi và đo

1. Khi có thông báo “Đến lượt bạn”, người chơi đi một nước và nhấn **A**.
2. Camera nhận diện quân → lập FEN → kiểm tra nước người chơi → engine chọn nước robot.
   Ảnh nhận diện quân được hiển thị ở cửa sổ `Chess recognition`; nếu sai/thiếu quân,
   chỉnh lại bàn/ánh sáng và chụp lại. Giữ bàn nguyên trạng trong lúc engine tính.
3. Robot di chuyển theo engine. Nếu ăn quân, robot đưa quân đối phương ra khay trước,
   sau đó gắp quân mình đến **đúng giao điểm đích đã lưu**.
4. Robot hạ Z, thả quân rồi giữ nguyên tay. Khi nhận đúng tín hiệu `MEASURE_READY`,
   Python đợi ổn định (mặc định 1 giây) và **tự chụp ảnh tâm giác hút**.
5. Kiểm tra đúng giao hai nét đỏ trên ảnh SNAPSHOT; click chọn nếu có nhiều ứng viên.
   Nhấn **S** để lưu ΔX, ΔY, sai số tổng và ảnh đối chứng.
   **Space** chụp lại nếu cần; robot vẫn đang dừng.
6. Nhấn **C** để nâng Z và về Home. Nếu không đo được, **B** bỏ phép đo và hoàn tất
   thao tác; lần bỏ đo được ghi vào nhật ký, không ghi sai số bằng 0.
7. Sau khi firmware báo đã về Home, Python chụp kiểm tra thế cờ đã đặt.
   Chỉ khi khớp nước engine mới báo “Đến lượt bạn”. Nếu không khớp, kiểm tra quân
   gắp/đặt và nhận diện, rồi **A** chụp lại; chưa di chuyển quân của người chơi.

Robot không tự tiếp tục ngay sau khi nhận diện chấm: **S xác nhận ảnh, C cho tiếp tục**.
Nguồn/đích ở bản này do engine quyết định; không chọn bằng chuột hay `--route`.
Nước đi engine sai định dạng hoặc không hợp lệ trên thế cờ đang xét không được gửi cho robot.

Nhấn **Q/Esc** khi robot rảnh để thoát. Khi kết thúc ván hoặc lỗi engine, **N** về bước
xếp bàn và chọn bên đi trước. Lỗi serial/firmware cần kiểm tra phần cứng trước khi mở lại.
Phần phát xung còn là hàm chặn của project gốc; dùng nút dừng phần cứng khi cần dừng khẩn cấp.

## Ăn quân và tọa độ đích

Firmware giữ vị trí khay theo bản `New folder` đang dùng: **graveX=170 mm, graveY=315 mm**.
Kiểm tra khay thực nằm đúng vị trí này trước khi chơi có ăn quân.
Tâm quân nhận diện được dùng để hiệu chỉnh điểm gắp; điểm đặt và điểm so sánh sai số
luôn là giao điểm đã lưu, không thay bằng tâm quân bị ăn.
Camera dùng chung nhưng hai phép xử lý khác nhau: YOLO nhận diện quân cho engine;
OpenCV tách màu đỏ và tính giao hai đường để đo tâm giác hút.

## Kết quả và giới hạn

Mỗi phiên có thư mục riêng trong **`engine_suction_results/`**:

- `reference_points.csv`, `calibration.json`, ảnh `reference_*.png`: 90 mốc vừa chụp.
- `board_homography.json`, ảnh `perspective_*.png`: 4 góc vừa chọn và phép biến đổi phối cảnh.
  `calibration.json` chứa cả phối cảnh mới và 90 mốc của cùng phiên.
- `measurements.csv`: sai số tâm giác hút, ô nguồn/đích, nước UCCI của engine,
  engine được chọn, `move_id`, `capture_id`, trạng thái phép đo và có ăn quân hay không.
- `*_raw.png`, `*_board.png`, `*_result.png`: ảnh đo tâm và ảnh đối chứng.
- `*_chess_raw.png`, `*_chess_result.png`: ảnh dùng nhận diện bàn cờ.
- `events.jsonl`: FEN, nước engine, nước người chơi, tín hiệu robot, xác nhận đặt quân,
  các lần bỏ đo/lỗi. Một lần di chuyển có thể chụp nhiều ảnh; nhóm theo `move_id`.

Như bản đo riêng, số mm chưa bù độ cao là độ lệch chiếu theo mặt bàn.
Xem `HUONG_DAN_DO_TAM_GIAC_HUT.md` về marker map, chấm đen và kiểm chứng độ chính xác.
Có thể dùng `--marker-map` và phím **L** trước khi bắt đầu ván để nạp map khớp mốc mới.
YOLO có thể nhận diện nhầm/thiếu quân; kiểm tra ảnh bàn khi bắt đầu và khi chương trình
báo không khớp. Bản này chưa bổ sung đầy đủ luật xử hòa/cờ lặp ngoài khả năng sẵn có
của engine và bộ kiểm tra nước đi trong project.

## Kiểm tra phần mềm

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest test_engine_measurement test_measure_suction_error -v
```

Các kiểm tra dùng bàn cờ/serial giả, không mở robot. Đã kiểm tra luồng nước thường,
ăn quân, chờ đúng tín hiệu dừng, tự chụp một lần, xác nhận ảnh và kiểm tra bàn sau Home.
Firmware được biên dịch cho Arduino Uno; ba engine cục bộ đã trả nước đi hợp lệ trong
thử nghiệm ngoại tuyến. Cần thử camera và chuyển động thực để xác nhận trên phần cứng.
