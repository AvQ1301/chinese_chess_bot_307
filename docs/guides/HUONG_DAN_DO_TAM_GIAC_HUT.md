# Đo tâm giác hút tại giao điểm bàn cờ

Muốn **chơi theo engine và đo ngay trong ván**, chạy `testrobot_measure.py` theo
`HUONG_DAN_CHOI_CO_VA_DO.md`. Hướng dẫn bên dưới dành cho đo theo ô bạn tự chọn.

Chạy **`measure_suction_error.py`**. Mỗi lần chạy camera, chương trình yêu cầu
**chọn lại 4 góc để chuyển đổi phối cảnh, rồi chụp bàn trống và lưu đủ 90 giao điểm
mới trước khi kết nối điều khiển robot**. Cách chọn 4 góc giống `testrobot.py`.
Không cần file `measurement_calibration.json` cũ khi chạy camera; phép phối cảnh và
90 mốc dùng để di chuyển, đo đều được tạo mới trong phiên.
Chương trình dùng cách cắt ảnh/hiệu chỉnh camera của project,
hệ tọa độ robot của project và nhận diện chấm đen bằng OpenCV. Không cần YOLO hay engine cờ.
Nhãn ô giữ đúng quy ước project: A..J là 10 hàng, 1..9 là 9 cột.

Firmware riêng **`firmware/robotchess_measure/robotchess_measure.ino`** được tạo từ đúng
`firmware/legacy/robotchess_uno_v1.ino` trước đây. Pin CNC Shield V3,
L1=290 mm, L2=180 mm, hệ số bước và nhịp phát xung giữ theo bản này.
Các file code, mốc và số liệu cũ không bị sửa.

## 1. Robot dừng ở đâu?

Mặc định `--phase released`, đúng yêu cầu **đã thả quân, chưa rút tay về**:

1. Đi đến ô nguồn, hạ Z để gắp và nâng Z.
2. Đi đến ô đích, hạ Z, nhả quân bằng relay HIGH và đợi 500 ms.
3. Gửi `MEASURE_READY <id>`. Giữ nguyên XY, Z thấp và relay HIGH.
4. Python cho chụp ảnh sau tối thiểu 1 giây ổn định. Robot chờ trong suốt lúc đo.
5. Bạn lưu kết quả bằng **S**, rồi nhấn **C**: robot nâng Z, đưa relay về LOW và Home XY.

Firmware không tự nâng Z hoặc về Home trong lúc chờ. Python không suy ra “đã tới đích”
bằng thời gian ngủ hay dòng `Y done`; phải nhận đúng `MEASURE_READY` của lệnh đang chạy.
Đây là xác nhận firmware đã phát xong xung, không phải xác nhận vị trí bằng encoder.

Hai chế độ tùy chọn: `--phase travel` dừng trước khi hạ Z;
`--phase lowered` dừng sau hạ Z, trước nhả quân. Mỗi độ cao cần hiệu chuẩn marker tương ứng.

## 2. Nạp firmware và chạy

Mở sketch `firmware/robotchess_measure/robotchess_measure.ino` bằng Arduino IDE, chọn
**Arduino Uno**, đúng COM và nạp. Thư viện LCD là `LiquidCrystal_I2C` như code gốc.
Đây là firmware dành riêng cho thí nghiệm; để chạy lại `testrobot.py`, nạp lại firmware cũ.
Code mới chưa được tự động nạp vào phần cứng.

Đóng Serial Monitor và các chương trình đang giữ camera/COM, gồm `testrobot.py`.
Trục Z phải ở vị trí nâng trước khi bật/reset Arduino vì project chưa có Home Z.
Mở COM có thể reset Arduino; góc XY phần mềm được xác lập lại bằng phím H.

Trong PowerShell tại thư mục project:

```powershell
.\.venv\Scripts\python.exe measure_suction_error.py --route A1 A3
```

Camera và COM mặc định lấy từ `config/settings.py` (hiện là camera 1, COM5, 9600 baud).
Đổi trực tiếp khi cần:

```powershell
.\.venv\Scripts\python.exe measure_suction_error.py --camera 1 --port COM6 --route A1 A3 C3 C5
```

Khi mở chương trình, màn hình **Step 1 - Click TL TR BR BL** xuất hiện; lúc này
**chưa mở COM**, nên chưa thể Home hoặc di chuyển robot. Kích thước crop/resize/warp
lấy từ `config/settings.py`, không nạp lại homography cũ.

1. Để bàn trống và tay robot ngoài vùng lưới. Giữ camera/bàn cố định.
2. Click **4 góc ngoài bàn** theo thứ tự **trên-trái → trên-phải → dưới-phải → dưới-trái**.
   Ảnh đứng yên từ click đầu tiên. Xem ảnh ở cửa sổ `Perspective preview`;
   **R** để chụp/chọn lại nếu sai, **Enter** để lưu 4 góc và ma trận homography.
3. Sang **Step 2 - Capture empty board**, nhấn **G hoặc Space** để chụp.
   Màn hình `Reference snapshot` hiển thị giao điểm
   nhận diện trên **ảnh tĩnh vừa chụp**, không dùng lại mốc cũ.
4. Kiểm tra đủ **90/90 điểm**, dấu xanh trùng giao điểm thật và nhãn A1..J9 đúng chiều.
   Nếu thiếu/sai, chỉnh `Grid threshold`, `Line length`, `Min thickness`, `Max thickness`
   rồi G chụp lại. Lần chụp thiếu điểm không thể được xác nhận.
5. Nhấn **Enter** để lưu ảnh và tọa độ. Chỉ sau khi lưu thành công cả phối cảnh và 90 mốc,
   chương trình mới mở COM và chuyển sang màn hình đo.
   Nhấn Q/Esc ở một trong hai bước hiệu chuẩn sẽ thoát mà chưa kết nối robot.
6. Kiểm tra Z đang nâng, nhấn **H** để Home XY, đặt quân tại A1 và để A3/đường đi trống.
   Nhấn **M** để chạy A1 → A3.

Mốc mới nằm trong `suction_accuracy_results/<phiên>/calibration.json` và
`reference_points.csv`; chương trình dùng ngay các mốc này trong suốt phiên.
Không ghi đè mốc cũ ở thư mục project. Muốn chụp lại mốc sau khi đã bắt đầu đo,
hoàn tất thao tác robot rồi mở phiên mới để không trộn hai bộ mốc trong cùng dữ liệu.

Đây là thí nghiệm di chuyển một quân tới ô trống, không tự xử lý ăn quân hay kiểm tra luật cờ.
Tâm quân ban đầu cần được đặt đúng ô nguồn vì tọa độ gắp lấy từ mốc đã lưu.

Thao tác phím khi cửa sổ ảnh đang được chọn:

| Phím/thao tác | Chức năng |
|---|---|
| Click trái ở bước 1 | Chọn lần lượt 4 góc trên-trái, trên-phải, dưới-phải, dưới-trái |
| R ở bước 1 | Xóa các góc đã chọn, lấy ảnh mới để chọn lại |
| Enter ở bước 1 | Lưu 4 góc và phối cảnh, sang bước chụp lưới |
| G / Space ở bước 2 | Chụp bàn trống và tìm đủ 90 giao điểm |
| Enter ở bước 2 | Lưu ảnh và tọa độ mốc, sau đó mở màn hình điều khiển robot |
| H | Home XY trước lần đo đầu, chỉ khi robot rảnh và Z đang nâng |
| Click trái trên LIVE | Chọn ô nguồn |
| Click phải trên LIVE | Chọn ô đích |
| M | Gửi lệnh gắp, di chuyển, thả và dừng tại đích |
| Space | Chụp ảnh mới sau khi nhận tín hiệu dừng; nhấn lại để chụp lại |
| Click chấm trên SNAPSHOT | Chọn đúng chấm đen khi có nhiều ứng viên |
| S | Xác nhận chấm đúng và lưu sai số của ảnh chụp |
| C | Sau khi đã lưu: nâng Z và về Home với chế độ mặc định |
| B | Bỏ phép đo, hoàn tất thao tác và về Home |
| N | Chọn chặng tiếp của `--route`; hết chuỗi thì đảo nguồn/đích để đo quay về |
| L | Nạp marker map khớp mốc phiên hiện tại, trước lần di chuyển/chụp đo đầu |
| Q / Esc | Thoát khi robot rảnh |

Chuỗi nhiều ô không tự chạy hết: sau mỗi chặng nhấn N rồi M. Có thể chụp nhiều ảnh khi robot
đứng yên; các ảnh này chung `move_id`, không phải các lần di chuyển độc lập.
Các nút chọn ô bị khóa trong khi robot đang chạy hoặc đang dừng đo.

Q bị chặn khi robot đang chạy/giữ vị trí. Đóng cưỡng bức cửa sổ hoặc ngắt Python không phát
lệnh tiếp tục; firmware đang dừng sẽ giữ nguyên trạng thái. Phần phát xung kế thừa code gốc
là hàm chặn, nên không dùng bàn phím máy tính làm dừng khẩn cấp; dùng nút dừng phần cứng.
Nếu mất kết nối/reset hoặc Home quá 30 giây mỗi trục, kiểm tra cơ khí và trạng thái Z trước
khi mở phiên mới. Chương trình không tự gửi lại lệnh di chuyển sau timeout.

## 3. Nhận diện chấm đen

**Cập nhật: mặc định đã chuyển sang giao hai đường đỏ** (`--marker red-cross`).
Chương trình tách màu đỏ, khớp hai đường thẳng và tính giao điểm; không lấy trọng tâm
mảng sơn ở giữa. Đặt giao điểm đúng tâm giác hút trên nền sáng. Camera cần thấy bốn
nhánh rõ, dài khoảng 23 pixel mỗi nhánh trong ảnh đã warp. Chỉnh `Red saturation`
(giảm nếu đỏ nhạt) và `Search radius`, rồi Space chụp lại nếu chưa tìm được tâm.
Ảnh kết quả vẽ hai đường nhận diện, tâm, đích và đoạn nối; CSV ghi `marker_type`,
`marker_px/py`, `target_px/py`, `dx_px/dy_px/error_px` và `dx_mm/dy_mm/error_mm`.
Khoảng cách là căn bậc hai của tổng bình phương hai độ lệch, so với **đích đã lưu**.
Không thấy giao điểm thì ghi thiếu tâm; nhiều giao điểm thì phải chọn và xác nhận.
Giới hạn về độ cao marker ở phần tiếp theo cũng áp dụng với dấu đỏ.

Phần dưới dành cho chế độ cũ **`--marker black-dot`**:

Đặt chấm nhỏ đúng tâm hình học giác hút, trên nền sáng (tốt nhất có vòng nền trắng)
và để camera thấy được lúc Z ở dưới. Chấm trên thân đen hoặc bị che không thể tách ổn định.

Thanh `Black threshold` chọn ngưỡng tối; `Search radius` giới hạn vùng tìm quanh đích.
Ngưỡng diện tích mặc định 8..450 pixel vuông, có thể đổi bằng `--min-area` / `--max-area`.
Điểm quá lớn, kéo dài, méo nhiều, đường lưới dài bị loại. Ảnh SNAPSHOT được giữ nguyên,
đổi thanh trượt chỉ tác động ảnh live/lần chụp tiếp theo.

Khi có nhiều chấm gần tròn, chương trình yêu cầu bạn click đúng chấm trên giác hút.
Kể cả chỉ có một chấm, kiểm tra trước khi S. Không tự lấy điểm gần đích nhất vì có thể
chọn nhầm giao điểm/chữ trên quân, làm sai số nhỏ giả. Nếu không tìm thấy chấm, không ghi 0 mm;
chỉnh ánh sáng/ngưỡng/vùng tìm và chụp lại.

## 4. Công thức và giới hạn độ cao

Với ô đích đã chọn G và tâm chấm đo được C trên ảnh đã hiệu chỉnh:

```text
delta_pixel = [Cx - Gx, Cy - Gy]
[delta_X_mm, delta_Y_mm] = delta_pixel @ A
error_mm = sqrt(delta_X_mm**2 + delta_Y_mm**2)
```

A là phần tuyến tính của phép khớp affine từ 90 cặp pixel/mm đã lưu.
Dùng vector độ lệch để không cộng sai số dư của tọa độ mm đã làm tròn.
Sai số luôn so với **đúng ô đích yêu cầu**, kể cả chấm gần ô khác.
ΔX, ΔY có dấu theo trục robot; với mốc hiện tại, pixel sang phải tương ứng X giảm,
pixel lên trên tương ứng Y tăng.

**Chấm đen nằm cao hơn mặt bàn:** như giới hạn đã nêu trong tài liệu Word của project,
homography mặt bàn không tự bù sai lệch phối cảnh do độ cao. Mặc định CSV ghi
`board_projection_uncorrected_height`: mm là độ lệch chiếu theo hiệu chuẩn mặt bàn,
chưa phải sai số XY vật lý đã được kiểm chứng của giác hút.
Ngay cả khi camera nhìn gần thẳng đứng, vẫn cần kiểm tra ảnh hưởng này khi muốn công bố sai số mm.

Chương trình có hỗ trợ `--marker-map marker_plane.json` để bù mặt phẳng chứa chấm:

1. Dùng đồ gá/thước kiểm độc lập đặt chấm ngay phía trên ít nhất 4 giao điểm trải đều,
   không thẳng hàng, ở **đúng độ cao chấm khi dừng đo**. Nên có thêm mốc để kiểm chứng.
2. Ghi `marker_px`, `marker_py` trong hệ ảnh đã warp, gắn nhãn ô tương ứng.
   Có thể dùng `--manual`, chọn ô đích và chụp S để đọc tọa độ chấm từ CSV.
3. Tạo JSON theo cấu trúc dưới, dùng SHA256 của **mốc vừa lưu trong phiên hiện tại**,
   được in sau bước chụp lưới. Các tọa độ ví dụ
   bên dưới chỉ minh họa cấu trúc, **phải thay bằng số đo của đồ gá**.

```json
{
  "calibration_sha256": "SHA256_IN_TREN_CONSOLE",
  "samples": [
    {"label": "A1", "marker_px": 62.0, "marker_py": 578.0},
    {"label": "A9", "marker_px": 577.0, "marker_py": 581.0},
    {"label": "J9", "marker_px": 580.0, "marker_py": 62.0},
    {"label": "J1", "marker_px": 62.0, "marker_py": 64.0}
  ]
}
```

```powershell
.\.venv\Scripts\python.exe measure_suction_error.py --route A1 A3 --marker-map marker_plane.json
```

Do mỗi phiên chụp lại giao điểm, marker map cũ thường không khớp SHA256 mới và sẽ không
được áp dụng. Sau khi G → Enter lưu mốc, chuẩn bị/cập nhật file map từ các mốc độc lập
đúng cấu hình và nhấn **L trước khi M hoặc chụp đo**. Chưa có map hợp lệ thì chương trình
báo rõ đang đo độ lệch chiếu, chưa bù độ cao. Không sửa SHA256 để ép dùng lại một map
chưa kiểm chứng với mốc mới. Với dữ liệu ảnh ngoại tuyến, có thể dùng `--image` kèm
`--calibration` là file mốc của phiên đã thu và map khớp chính file đó.

Không dùng tọa độ chấm khi robot *được ra lệnh* đến ô để làm chuẩn cho bước này:
như vậy có thể đưa chính sai số robot vào phép hiệu chuẩn rồi trừ mất nó.
Marker map hợp lệ cho cùng camera, mặt phẳng marker, vị trí gá và file mốc bàn.
CSV khi dùng map ghi `marker_plane_calibrated`, nhưng độ chính xác vẫn cần kiểm chứng
bằng độ dịch chuyển biết trước. Phần mềm hiện không tự hiệu chỉnh méo ống kính.

Nếu camera/bàn đã xê dịch, hoàn tất thao tác robot rồi mở phiên mới, chọn lại 4 góc,
chụp/lưu lại 90 mốc, rồi lập lại marker map. Phiên mới ghi độ phân giải ảnh gốc từ lúc
chọn góc để kiểm tra ảnh chụp lưới và ảnh đo tiếp theo. Khi dùng `--image`, kích thước
crop/warp lấy từ file `--calibration` đã lưu của đúng phiên đó.

## 5. Dữ liệu lưu và chạy thử

Mỗi phiên tạo một thư mục trong `suction_accuracy_results/` chứa:

- `measurements.csv`: nguồn/đích, `move_id`, `capture_id`, pha dừng, tọa độ chấm,
  tọa độ đích, ΔX/ΔY/sai số tổng theo pixel và mm, trạng thái mẫu và tên ảnh.
- `*_raw.png`: ảnh gốc camera; `*_board.png`: ảnh hiệu chỉnh chưa vẽ; `*_result.png`: ảnh đánh dấu.
- `calibration.json`, `session.json`: bản mốc, thông số chạy và marker map của phiên.
- `reference_points.csv`: 90 giao điểm vừa chụp, gồm nhãn, pixel X/Y và robot X/Y theo mm.
- `reference_raw.png`, `reference_board.png`, `reference_points.png`: ảnh bàn trống gốc,
  ảnh hiệu chỉnh và ảnh đánh dấu giao điểm đã xác nhận.
- `board_homography.json`: 4 góc vừa chọn, ma trận homography và kích thước ảnh;
  các thông số này cũng được lưu chung với 90 mốc trong `calibration.json`.
- `perspective_raw.png`, `perspective_corners.png`, `perspective_board.png`: ảnh chọn góc
  gốc, ảnh đánh dấu 4 góc và ảnh sau chuyển đổi phối cảnh.
- `events.jsonl`: các lần ra lệnh, chuyển trạng thái, chụp, bỏ đo và đóng phiên.

`accepted` nghĩa là bạn đã xác nhận chấm để lưu, không có nghĩa đạt dung sai.
`marker_missing`, `ambiguous`, `not_accepted` giữ sai số trống. Những lần chụp chưa lưu
được ghi trạng thái này khi chụp lại, bỏ đo, đổi ô hoặc đóng phiên. Lần di chuyển bị bỏ
mà chưa chụp được ghi trong `events.jsonl`.

Chỉ thử camera, không mở COM:

```powershell
.\.venv\Scripts\python.exe measure_suction_error.py --manual --route A1 A3
```

Trong chế độ này, bạn tự đưa/dừng robot bằng bộ điều khiển phù hợp; Python không xác nhận
robot đã đến đích và ghi `control_mode=manual`. Chỉ dùng SPACE khi robot đã đứng yên.
Chế độ camera thủ công cũng yêu cầu chọn 4 góc → Enter, rồi G → Enter lưu lưới trước khi chụp đo tâm.

Thử ảnh camera gốc đã lưu (chưa crop/warp):

```powershell
.\.venv\Scripts\python.exe measure_suction_error.py --image duong_dan_anh_raw.png --route A1 A3
```

`--image` chỉ phân tích ảnh ngoại tuyến, không mở camera/COM nên dùng mốc từ
`--calibration` và không yêu cầu chụp bàn trống lại. Với ảnh của một phiên đã lưu,
truyền `--calibration suction_accuracy_results/<phiên>/calibration.json`.

Chạy kiểm tra ảnh tổng hợp, tính sai số và serial giả, không điều khiển thiết bị:

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest test_measure_suction_error -v
```

Firmware đã biên dịch cho `arduino:avr:uno`. Kiểm tra phần mềm không thay thế thử camera,
chấm đen, relay và chuyển động thực trên robot.
