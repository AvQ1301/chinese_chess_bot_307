"""Đo giao hai nét đỏ trên giác hút so với đúng giao điểm đích đã lưu.

Chạy: .venv\\Scripts\\python.exe measure_suction_error.py --route A1 A3
Khởi động: chọn 4 góc, ENTER lưu phối cảnh; G/SPACE chụp lưới, ENTER lưu 90 mốc.
Sau đó H Home, M di chuyển, SPACE chụp tâm, S lưu, C tiếp tục.
Firmware đi kèm: firmware/robotchess_measure/robotchess_measure.ino.
Xem docs/guides/HUONG_DAN_DO_TAM_GIAC_HUT.md về firmware và hiệu chuẩn độ cao marker.
Không import play_robot / YOLO, không khởi động engine cờ.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import sys
import time

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cv2
import numpy as np

import config as cfg
from software.vision.board_vision import detect_grid_points
from software.vision.red_cross import detect_red_cross

ROOT = Path(__file__).resolve().parents[2]
WINDOW = "Suction center - LIVE"
SHOT_WINDOW = "Suction center - SNAPSHOT"
CORNER_WINDOW = "Step 1 - Click TL TR BR BL"
PERSPECTIVE_PREVIEW = "Perspective preview"
GRID_WINDOW = "Step 2 - Capture empty board"
GRID_PREVIEW = "Reference snapshot - ENTER to save"
LABELS = {f"{r}{c}" for r in "ABCDEFGHIJ" for c in range(1, 10)}


def validate_reference_points(points, width, height):
    if len(points) != 90 or {p["label"] for p in points} != LABELS:
        raise ValueError("Cần đủ 90 mốc riêng biệt A1..J9.")
    coordinates = np.array([[p[k] for k in ("px", "py", "rob_x", "rob_y")]
                            for p in points], dtype=float)
    if not np.isfinite(coordinates).all():
        raise ValueError("Mốc có tọa độ thiếu/NaN/Infinity.")
    if (np.any(coordinates[:, :2] < 0) or np.any(coordinates[:, 0] >= width)
            or np.any(coordinates[:, 1] >= height)):
        raise ValueError("Mốc pixel nằm ngoài ảnh hiệu chuẩn.")
    if np.linalg.matrix_rank(np.column_stack((coordinates[:, :2], np.ones(90)))) != 3:
        raise ValueError("Các mốc pixel không đủ độc lập.")
    return coordinates


def transform_xy(matrix, xy):
    value = np.asarray(matrix, dtype=float) @ np.array([*xy, 1.0])
    if not np.isfinite(value).all() or abs(value[2]) < 1e-9:
        raise ValueError("Điểm nằm ngoài miền biến đổi camera.")
    return value[:2] / value[2]


class CameraGeometry:
    """Hình học camera, chưa có mốc robot; không được dùng để điều khiển."""
    def __init__(self, data):
        self.data = data
        self.homography = self.check_matrix(self.data["homography"])
        self.width = int(self.data["warp_width"])
        self.height = int(self.data["warp_height"])
        self.square_size = int(self.data["frame_square_size"])
        self.output_size = int(self.data["frame_output_size"])
        if not all(16 <= n <= 8192 for n in
                   (self.width, self.height, self.square_size, self.output_size)):
            raise ValueError("Kích thước ảnh hiệu chuẩn không hợp lệ.")

    @classmethod
    def fresh(cls):
        return cls(dict(homography=np.eye(3).tolist(), corners=[],
                        warp_width=cfg.HOMOGRAPHY_WARP_WIDTH, warp_height=cfg.HOMOGRAPHY_WARP_HEIGHT,
                        frame_square_size=cfg.FRAME_SQUARE_SIZE, frame_output_size=cfg.FRAME_OUTPUT_SIZE))

    @staticmethod
    def check_matrix(value):
        matrix = np.asarray(value, dtype=float)
        if (matrix.shape != (3, 3) or not np.isfinite(matrix).all()
                or np.linalg.matrix_rank(matrix) != 3):
            raise ValueError("Ma trận homography không hợp lệ.")
        return matrix

    def square_frame(self, raw):
        height, width = raw.shape[:2]
        size = min(height, width)
        x, y = (width - size) // 2, (height - size) // 2
        square = cv2.resize(raw[y:y + size, x:x + size], (self.square_size, self.square_size))
        return cv2.resize(square, (self.output_size, self.output_size))

    def frame(self, raw):
        height, width = raw.shape[:2]
        expected = self.data.get("raw_frame_size")
        if expected and list(expected) != [width, height]:
            raise ValueError("Độ phân giải camera khác lúc hiệu chuẩn.")
        return cv2.warpPerspective(self.square_frame(raw), self.homography, (self.width, self.height))


class Calibration(CameraGeometry):
    def __init__(self, path, marker_map=None):
        self.path = Path(path).resolve()
        self.source_bytes = self.path.read_bytes()
        self.digest = hashlib.sha256(self.source_bytes).hexdigest()
        super().__init__(json.loads(self.source_bytes.decode("utf-8-sig")))
        points = self.data["points"]
        coordinates = validate_reference_points(points, self.width, self.height)
        design = np.column_stack((coordinates[:, :2], np.ones(90)))
        coefficients = np.linalg.lstsq(design, coordinates[:, 2:], rcond=None)[0]
        self.linear = coefficients[:2]
        if np.linalg.matrix_rank(self.linear) != 2:
            raise ValueError("Phép đổi pixel sang mm suy biến.")
        self.points = {p["label"]: dict(p) for p in points}
        self.marker_h = np.eye(3)
        self.marker_data = None
        self.mode = "board_projection_uncorrected_height"
        if marker_map:
            self.marker_data = json.loads(Path(marker_map).read_text(encoding="utf-8-sig"))
            if self.marker_data.get("calibration_sha256") != self.digest:
                raise ValueError("Marker map không thuộc đúng file hiệu chuẩn bàn đang dùng.")
            samples = self.marker_data["samples"]
            if len(samples) < 4 or len({s["label"] for s in samples}) != len(samples):
                raise ValueError("Marker map cần ít nhất 4 mốc riêng biệt, trải đều trên bàn.")
            source = np.array([[s["marker_px"], s["marker_py"]] for s in samples], dtype=float)
            destination = np.array([[self.points[s["label"]][k] for k in ("px", "py")]
                                    for s in samples], dtype=float)
            if not np.isfinite(source).all():
                raise ValueError("Tọa độ marker map không hợp lệ.")
            if (np.linalg.matrix_rank(np.column_stack((source, np.ones(len(source))))) < 3
                    or np.linalg.matrix_rank(np.column_stack((destination, np.ones(len(source))))) < 3):
                raise ValueError("Mốc marker map không được thẳng hàng.")
            matrix, _ = cv2.findHomography(source, destination, 0)
            self.marker_h = self.check_matrix(matrix)
            self.mode = "marker_plane_calibrated"
        self.marker_inverse = np.linalg.inv(self.marker_h)

    def expected_marker(self, label):
        point = self.points[label]
        return transform_xy(self.marker_inverse, (point["px"], point["py"]))

    def error(self, label, marker_xy):
        target = self.points[label]
        actual = transform_xy(self.marker_h, marker_xy)
        delta = actual - np.array([target["px"], target["py"]])
        # Dùng vector, không cộng phần dư làm tròn tọa độ rob_x/rob_y vào sai số.
        delta_mm = delta @ self.linear
        return dict(target_px=target["px"], target_py=target["py"],
                    target_x_mm=target["rob_x"], target_y_mm=target["rob_y"],
                    marker_px=float(marker_xy[0]), marker_py=float(marker_xy[1]),
                    actual_px=float(actual[0]), actual_py=float(actual[1]),
                    dx_px=float(delta[0]), dy_px=float(delta[1]),
                    error_px=float(np.linalg.norm(delta)),
                    dx_mm=float(delta_mm[0]), dy_mm=float(delta_mm[1]),
                    error_mm=float(np.linalg.norm(delta_mm)))


def detect_marker(frame, center, radius=65, threshold=65, min_area=8, max_area=450, marker="black-dot"):
    """Chỉ tìm blob đen nhỏ, đặc, gần tròn; không tự chọn blob gần đích nhất."""
    if marker == "red-cross":
        return detect_red_cross(frame, center, radius, threshold)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), 0)
    binary = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY_INV)[1]
    cx, cy = center
    candidates = []
    for contour in cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        area = cv2.contourArea(contour)
        perimeter = cv2.arcLength(contour, True)
        if not min_area <= area <= max_area or perimeter <= 0:
            continue
        x, y, width, height = cv2.boundingRect(contour)
        if x <= 0 or y <= 0 or x + width >= frame.shape[1] or y + height >= frame.shape[0]:
            continue
        circularity = 4 * math.pi * area / (perimeter * perimeter)
        hull_area = cv2.contourArea(cv2.convexHull(contour))
        if (circularity < 0.68 or min(width, height) / max(width, height) < 0.6
                or hull_area <= 0 or area / hull_area < 0.88):
            continue
        moment = cv2.moments(contour)
        px, py = moment["m10"] / moment["m00"], moment["m01"] / moment["m00"]
        if math.hypot(px - cx, py - cy) <= radius:
            candidates.append(dict(px=px, py=py, area=area, circularity=circularity))
    return sorted(candidates, key=lambda c: (c["px"], c["py"]))


class RobotLink:
    """Một lệnh đang chạy; chỉ MEASURE_READY đúng id cho phép chụp tại đích."""
    def __init__(self, serial_port, timeout=90.0):
        self.serial = serial_port
        self.timeout = timeout
        self.state = "CONNECTING"
        self.job = None
        self.buffer = bytearray()
        self.deadline = time.monotonic() + 8
        self.ready_at = None
        self.message = "Đang kiểm tra firmware..."
        self.last_ping = 0.0

    def send(self, command):
        data = (command + "\n").encode("ascii")
        if self.serial.write(data) != len(data):
            raise OSError("Không gửi được đầy đủ lệnh serial.")

    def fail(self, message):
        self.state = "FAULT"
        self.message = message
        self.deadline = None

    def receive(self, line):
        print("[Arduino]", line, flush=True)
        if line.startswith("MEASURE_BOOT"):
            if self.state != "CONNECTING":
                self.fail("Arduino vừa reset. Dừng phiên đo và kiểm tra lại vị trí trục Z.")
            return
        if line.startswith("MEASURE_V1 ") and self.state == "CONNECTING":
            status = line.split()[1]
            if status in ("IDLE", "UNHOMED"):
                self.state = status
                self.deadline = None
                self.message = "Đã kết nối. H: Home XY (Z phải đang nâng)."
            else:
                self.fail("Firmware đang giữ một phiên khác: " + status)
            return
        parts = line.split()
        if len(parts) < 2 or parts[1] != self.job:
            return  # Bỏ phản hồi cũ/không liên quan, kể cả 'Y done' và 'LCD OK'.
        if parts[0] == "MEASURE_ERROR":
            self.fail(line)
        elif parts[0] == "MEASURE_READY" and self.state == "MOVING":
            self.state = "PAUSED"
            self.ready_at = time.monotonic()
            self.deadline = None
            self.message = "Đã dừng tại đích. SPACE: chụp; robot chờ C để tiếp tục."
        elif parts[0] == "MEASURE_DONE" and self.state in ("HOMING", "FINISHING"):
            self.state = "IDLE"
            self.deadline = None
            self.message = "Đã hoàn tất, robot ở Home."

    def poll(self):
        now = time.monotonic()
        # Arduino Uno reset khi mở COM; chỉ ping sau thời gian boot, không gửi move.
        if self.state == "CONNECTING" and now - self.last_ping >= 1:
            self.send("measure_ping")
            self.last_ping = now
        count = self.serial.in_waiting
        if count:
            self.buffer.extend(self.serial.read(count))
            if len(self.buffer) > 8192:
                self.fail("Dữ liệu serial không hợp lệ.")
                self.buffer.clear()
            while b"\n" in self.buffer:
                line, _, rest = self.buffer.partition(b"\n")
                self.buffer = bytearray(rest)
                self.receive(line.decode("ascii", errors="replace").strip())
        if self.deadline is not None and now > self.deadline:
            self.fail("Hết thời gian chờ Arduino; không tự gửi lại lệnh. Kiểm tra robot/firmware.")

    def start(self, source, target, phase):
        if self.state != "IDLE":
            raise ValueError("Robot chưa sẵn sàng; cần Home XY trước lần đo đầu.")
        for point in (source, target):
            distance = math.hypot(point["rob_x"], point["rob_y"])
            if not 110 <= distance <= 470:
                raise ValueError("Tọa độ ngoài vùng với L1=290 mm, L2=180 mm.")
        self.job = str(time.time_ns())[-12:]
        text = (f"measure {self.job} {source['rob_x']:.1f} {source['rob_y']:.1f} "
                f"{target['rob_x']:.1f} {target['rob_y']:.1f} {phase}")
        self.state, self.deadline = "MOVING", time.monotonic() + self.timeout
        self.ready_at = None
        self.send(text)
        self.message = "Robot đang di chuyển; chờ MEASURE_READY."
        return self.job

    def home(self):
        if self.state not in ("UNHOMED", "IDLE"):
            raise ValueError("Không được Home khi đang giữ quân/đang chạy hoặc mất đồng bộ.")
        self.job = str(time.time_ns())[-12:]
        self.state, self.deadline = "HOMING", time.monotonic() + self.timeout
        self.send("measure_home " + self.job)
        self.message = "Đang Home XY..."

    def resume(self):
        if self.state != "PAUSED":
            raise ValueError("Robot chưa dừng đo.")
        self.state, self.deadline = "FINISHING", time.monotonic() + self.timeout
        self.send("measure_continue " + self.job)
        self.message = "Đang hoàn tất đặt quân và về Home..."


class ResultStore:
    def __init__(self, directory, calibration, options, pending_reference=False):
        self.path = Path(directory) / time.strftime("%Y%m%d_%H%M%S")
        self.path = self.path.with_name(self.path.name + "_" + str(time.time_ns())[-6:])
        self.path.mkdir(parents=True, exist_ok=False)
        self.reference_ready = not pending_reference
        if calibration is not None:
            filename = "seed_calibration.json" if pending_reference else "calibration.json"
            (self.path / filename).write_bytes(calibration.source_bytes)
        elif not pending_reference:
            raise ValueError("Thiếu hiệu chuẩn để mở phiên đo.")
        self.metadata = dict(
            calibration_sha256=calibration.digest if calibration else None,
            measurement_mode=calibration.mode if calibration else "uncalibrated",
            options=vars(options), marker_map=calibration.marker_data if calibration else None,
            opencv=cv2.__version__, numpy=np.__version__,
            reference_ready=self.reference_ready,
            reference_source="pending_capture" if pending_reference else "saved_image_reference",
        )
        self.write_metadata()

    def write_metadata(self):
        temporary = self.path / "session.tmp.json"
        temporary.write_text(json.dumps(self.metadata, ensure_ascii=False, indent=2, default=str),
                             encoding="utf-8")
        temporary.replace(self.path / "session.json")

    def activate_calibration(self, calibration, source):
        self.metadata.update(calibration_sha256=calibration.digest, measurement_mode=calibration.mode,
                             marker_map=calibration.marker_data, reference_source=source,
                             reference_ready=True)
        self.write_metadata()
        self.reference_ready = True

    def save_reference(self, seed, raw, frame, points, detector):
        """Chỉ mở khóa sau khi ảnh, JSON, CSV và nhật ký đều đã được lưu."""
        validate_reference_points(points, seed.width, seed.height)
        payload = dict(seed.data)
        payload.update(created_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                       points=sorted(points, key=lambda p: p["label"]),
                       raw_frame_size=[raw.shape[1], raw.shape[0]],
                       reference_source="startup_empty_board", grid_detector=detector,
                       board_config={key: getattr(cfg, key) for key in (
                           "REAL_WIDTH_A1_A9", "REAL_HEIGHT_A1_J1", "OFFSET_X", "OFFSET_Y",
                           "BOARD_FLIP_X", "BOARD_FLIP_Y", "ROBOT_INVERT_Y")})
        temporary = self.path / "reference_candidate.json"
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        Calibration(temporary)  # Kiểm tra cả phép đổi pixel/mm trước khi chấp nhận.
        self.image("reference_raw.png", raw)
        self.image("reference_board.png", frame)
        self.image("reference_points.png", draw_reference(frame, points))
        csv_temp = self.path / "reference_points.tmp.csv"
        with csv_temp.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=["label", "px", "py", "rob_x", "rob_y"],
                                    extrasaction="ignore")
            writer.writeheader()
            writer.writerows(payload["points"])
        temporary.replace(self.path / "calibration.json")
        csv_temp.replace(self.path / "reference_points.csv")
        calibration = Calibration(self.path / "calibration.json")
        self.event("reference_saved", count=90, calibration_sha256=calibration.digest)
        self.activate_calibration(calibration, "startup_empty_board")
        return calibration

    def event(self, kind, **values):
        with (self.path / "events.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(dict(timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
                                       event=kind, **values), ensure_ascii=False) + "\n")

    def image(self, name, frame):
        # imencode + Path.write_bytes cũng dùng được với đường dẫn có dấu trên Windows.
        ok, encoded = cv2.imencode(".png", frame)
        if not ok:
            raise OSError("Không mã hóa được ảnh " + name)
        path = self.path / name
        path.write_bytes(encoded.tobytes())
        return name

    def append(self, record):
        path = self.path / "measurements.csv"
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(record))
            if new:
                writer.writeheader()
            writer.writerow(record)


def draw_reference(frame, points):
    image = frame.copy()
    for point in points:
        xy = (round(point["px"]), round(point["py"]))
        cv2.circle(image, xy, 3, (0, 255, 0), -1)
        cv2.putText(image, point["label"], (xy[0] + 4, xy[1] - 4),
                    cv2.FONT_HERSHEY_SIMPLEX, .35, (0, 255, 0), 1)
    return image


def perspective_from_corners(geometry, raw, corners):
    points = np.asarray(corners, dtype=np.float32)
    if (points.shape != (4, 2) or not np.isfinite(points).all()
            or np.any(points < 0) or np.any(points >= geometry.output_size)
            or not cv2.isContourConvex(points) or cv2.contourArea(points, oriented=True) < 100):
        raise ValueError("Chọn 4 góc khác nhau: trên-trái, trên-phải, dưới-phải, dưới-trái. R để chọn lại.")
    destination = np.array([[0, 0], [geometry.width - 1, 0],
                            [geometry.width - 1, geometry.height - 1], [0, geometry.height - 1]], np.float32)
    matrix = CameraGeometry.check_matrix(cv2.getPerspectiveTransform(points, destination))
    payload = dict(created_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                   homography=matrix.tolist(), corners=points.tolist(),
                   warp_width=geometry.width, warp_height=geometry.height,
                   frame_square_size=geometry.square_size, frame_output_size=geometry.output_size,
                   raw_frame_size=[raw.shape[1], raw.shape[0]],
                   perspective_source="startup_four_corners")
    return CameraGeometry(payload)


def capture_startup_perspective(cap, store):
    """Chọn trên ảnh crop/resize CHƯA warp; đóng băng ảnh từ click đầu tiên."""
    geometry = CameraGeometry.fresh()
    points = []
    displayed_raw = None
    frozen_raw = None
    preview_open = False
    candidate = None

    def on_mouse(event, x, y, _flags, _param):
        nonlocal frozen_raw
        if event != cv2.EVENT_LBUTTONDOWN or displayed_raw is None or len(points) >= 4:
            return
        if not (0 <= x < geometry.output_size and 0 <= y < geometry.output_size):
            return
        if frozen_raw is None:
            frozen_raw = displayed_raw.copy()
        points.append((float(x), float(y)))

    cv2.namedWindow(CORNER_WINDOW)
    cv2.setMouseCallback(CORNER_WINDOW, on_mouse)
    print("BƯỚC 1: Chọn 4 góc ngoài bàn theo thứ tự: trên-trái, trên-phải, dưới-phải, dưới-trái.")
    print("Ảnh đứng yên từ click đầu. R: chụp/chọn lại; ENTER: lưu phối cảnh; Q/ESC: hủy.")
    warm_until = time.monotonic() + 1.0
    try:
        while True:
            if frozen_raw is None:
                ok, displayed_raw = cap.read()
                if not ok:
                    raise OSError("Không đọc được camera khi chọn 4 góc.")
            raw = frozen_raw if frozen_raw is not None else displayed_raw
            preview = geometry.square_frame(raw)
            for index, (x, y) in enumerate(points, 1):
                cv2.circle(preview, (round(x), round(y)), 6, (0, 255, 255), -1)
                cv2.putText(preview, str(index), (round(x) + 8, round(y) - 8),
                            cv2.FONT_HERSHEY_SIMPLEX, .65, (0, 0, 255), 2)
            if len(points) >= 2:
                cv2.polylines(preview, [np.asarray(points, dtype=np.int32)], len(points) == 4,
                              (0, 255, 255), 2)
            if len(points) == 4 and candidate is None:
                try:
                    candidate = perspective_from_corners(geometry, raw, points)
                    cv2.imshow(PERSPECTIVE_PREVIEW, candidate.frame(raw))
                    preview_open = True
                except ValueError:
                    pass  # ENTER sẽ báo lỗi; vẫn cho R để sửa.
            cv2.putText(preview, f"{len(points)}/4 TL TR BR BL | ENTER=Save R=Retake ESC=Cancel",
                        (8, 24), cv2.FONT_HERSHEY_SIMPLEX, .48, (0, 255, 0), 2)
            cv2.imshow(CORNER_WINDOW, preview)
            key = cv2.waitKey(20) & 0xFF
            if key in (27, ord("q"), ord("Q")) or cv2.getWindowProperty(CORNER_WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                store.event("perspective_cancelled")
                return None
            if time.monotonic() < warm_until:
                continue
            if key in (ord("r"), ord("R")):
                points.clear()
                frozen_raw = candidate = None
                if preview_open:
                    cv2.destroyWindow(PERSPECTIVE_PREVIEW)
                    preview_open = False
            elif key in (10, 13):
                try:
                    candidate = perspective_from_corners(geometry, raw, points)
                except ValueError as exc:
                    print(exc)
                    continue
                store.image("perspective_raw.png", raw)
                store.image("perspective_corners.png", preview)
                store.image("perspective_board.png", candidate.frame(raw))
                temporary = store.path / "board_homography.tmp.json"
                temporary.write_text(json.dumps(candidate.data, ensure_ascii=False, indent=2), encoding="utf-8")
                temporary.replace(store.path / "board_homography.json")
                store.event("perspective_saved", corners=candidate.data["corners"])
                print("Đã lưu 4 góc và homography:", store.path / "board_homography.json")
                return candidate
    finally:
        for window in ([CORNER_WINDOW, PERSPECTIVE_PREVIEW] if preview_open else [CORNER_WINDOW]):
            try:
                cv2.destroyWindow(window)
            except cv2.error:
                pass


def capture_startup_reference(cap, seed, store):
    """Chạy trước khi mở COM. Không chuyển sang đo nếu chưa xác nhận ảnh lưới mới."""
    # Luôn chọn lại phối cảnh, kể cả có truyền file mốc cũ.
    seed = capture_startup_perspective(cap, store)
    if seed is None:
        return None
    cv2.namedWindow(GRID_WINDOW)
    for name, initial, maximum in (
        ("Grid threshold", cfg.THRESHOLD_DEFAULT, 255),
        ("Line length", cfg.LINE_LENGTH_DEFAULT, 100),
        ("Min thickness", cfg.MIN_THICKNESS_DEFAULT, 20),
        ("Max thickness", cfg.MAX_THICKNESS_DEFAULT, 50),
    ):
        cv2.createTrackbar(name, GRID_WINDOW, initial, maximum, lambda _: None)
    print("BƯỚC 2: Để bàn TRỐNG, tay robot ngoài vùng lưới. Chưa mở COM điều khiển.")
    print("G hoặc SPACE: chụp giao điểm. Kiểm tra ảnh tĩnh rồi ENTER để lưu đủ 90 mốc.")
    print("Chưa đủ điểm: chỉnh thanh trượt, G chụp lại. Q/ESC: thoát, không di chuyển robot.")
    print("Dùng homography vừa chọn từ 4 góc trong phiên này.")
    candidate = None
    preview_open = False
    hint = "EMPTY BOARD | G/SPACE=Capture grid | ENTER=Save | Q=Quit"
    warm_until = time.monotonic() + 1.0
    try:
        while True:
            ok, raw = cap.read()
            if not ok:
                raise OSError("Không đọc được camera khi chụp mốc; chưa mở điều khiển robot.")
            frame = seed.frame(raw)
            preview = frame.copy()  # Không vẽ mốc cũ khiến nhầm là kết quả chụp mới.
            cv2.putText(preview, hint, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, .46, (0, 255, 255), 2)
            cv2.imshow(GRID_WINDOW, preview)
            key = cv2.waitKey(20) & 0xFF
            if key in (27, ord("q"), ord("Q")) or cv2.getWindowProperty(GRID_WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                store.event("reference_cancelled")
                return None
            if time.monotonic() < warm_until:
                continue
            if key in (32, ord("g"), ord("G")):
                candidate = None  # Lần chụp mới hỏng không được lưu lại ứng viên cũ.
                minimum = cv2.getTrackbarPos("Min thickness", GRID_WINDOW)
                detector = dict(length_val=max(1, cv2.getTrackbarPos("Line length", GRID_WINDOW)),
                                thresh_val=cv2.getTrackbarPos("Grid threshold", GRID_WINDOW),
                                min_thick=minimum,
                                max_thick=max(minimum + 1, cv2.getTrackbarPos("Max thickness", GRID_WINDOW)))
                points = detect_grid_points(frame, [], shadow_buf=0, **detector)
                drawn = draw_reference(frame, points)
                cv2.putText(drawn, f"SNAPSHOT: {len(points)}/90 | Check labels | ENTER=Save G=Retake",
                            (8, 24), cv2.FONT_HERSHEY_SIMPLEX, .47, (0, 255, 255), 2)
                cv2.imshow(GRID_PREVIEW, drawn)
                preview_open = True
                try:
                    validate_reference_points(points, seed.width, seed.height)
                    candidate = (raw.copy(), frame.copy(), points, detector)
                    hint = "90/90 captured | Check SNAPSHOT | ENTER=Save | G=Retake"
                    print("Đủ 90 giao điểm. Kiểm tra dấu xanh và nhãn A1..J9 trên ảnh chụp; ENTER để lưu.")
                except (ValueError, KeyError, TypeError) as exc:
                    hint = f"Found {len(points)}/90 | Adjust sliders then G=Retake"
                    print(f"Chưa lưu mốc: {exc} Tìm thấy {len(points)}/90 điểm.")
            elif key in (10, 13):
                if candidate is None:
                    print("Cần G/SPACE chụp được đủ 90 giao điểm trước khi ENTER lưu.")
                    continue
                calibration = store.save_reference(seed, *candidate)
                print("Đã lưu 90 giao điểm mới:", store.path / "reference_points.csv")
                print("Mốc của phiên đo:", calibration.path)
                return calibration
    finally:
        for window in ([GRID_WINDOW, GRID_PREVIEW] if preview_open else [GRID_WINDOW]):
            try:
                cv2.destroyWindow(window)
            except cv2.error:
                pass


class MeasurementApp:
    def __init__(self, args, calibration, link, store):
        self.args, self.cal, self.link, self.store = args, calibration, link, store
        self.source, self.target = args.route[:2]
        self.route_index = 0
        self.job = "manual"
        self.shot = None
        self.selection = None
        self.selection_method = ""
        self.accepted = False
        self.in_move = False
        self.last_error = None
        self.message = "Click trái: ô nguồn; click phải: ô đích. M: di chuyển."
        self.last_state = link.state if link else "MANUAL"
        self.calibration_locked = False

    def state(self):
        return self.link.state if self.link else "MANUAL"

    def can_capture(self):
        return self.state() in ("PAUSED", "MANUAL")

    def choose_grid(self, event, x, y, _flags, _param):
        if event not in (cv2.EVENT_LBUTTONDOWN, cv2.EVENT_RBUTTONDOWN):
            return
        if self.in_move or self.state() not in ("IDLE", "UNHOMED", "MANUAL"):
            return
        point = min(self.cal.points.values(), key=lambda p: math.hypot(p["px"] - x, p["py"] - y))
        if math.hypot(point["px"] - x, point["py"] - y) > 25:
            return
        self.finalize_unaccepted()
        if event == cv2.EVENT_LBUTTONDOWN:
            self.source = point["label"]
        else:
            self.target = point["label"]
        self.shot, self.selection, self.accepted = None, None, False
        self.message = f"Đã chọn {self.source} -> {self.target}."

    def choose_marker(self, event, x, y, _flags, _param):
        if event != cv2.EVENT_LBUTTONDOWN or self.shot is None or self.shot["saved"]:
            return
        candidates = self.shot["candidates"]
        if not candidates:
            return
        picked = min(range(len(candidates)),
                     key=lambda i: math.hypot(candidates[i]["px"] - x, candidates[i]["py"] - y))
        if math.hypot(candidates[picked]["px"] - x, candidates[picked]["py"] - y) <= 18:
            self.selection = picked
            self.selection_method = "user_selected_blob"
            self.message = "Đã chọn blob trên ảnh chụp. S: xác nhận và lưu."

    def detector_options(self):
        return dict(radius=max(5, cv2.getTrackbarPos("Search radius", WINDOW)),
                    threshold=cv2.getTrackbarPos("Red saturation" if self.args.marker == "red-cross" else "Black threshold", WINDOW),
                    marker=self.args.marker,
                    min_area=self.args.min_area, max_area=self.args.max_area)

    def draw(self, frame, snapshot=False):
        image = frame.copy()
        for label, point in self.cal.points.items():
            xy = (round(point["px"]), round(point["py"]))
            cv2.circle(image, xy, 2, (0, 180, 0), -1)
            cv2.putText(image, label, (xy[0] + 3, xy[1] - 4),
                        cv2.FONT_HERSHEY_SIMPLEX, .3, (0, 180, 0), 1)
        point = self.cal.points[self.target]
        target = (round(point["px"]), round(point["py"]))
        cv2.drawMarker(image, target, (0, 255, 255), cv2.MARKER_CROSS, 22, 2)
        expected = tuple(np.rint(self.cal.expected_marker(self.target)).astype(int))
        options = self.shot["detector"] if snapshot else self.detector_options()
        cv2.circle(image, expected, options["radius"], (255, 180, 0), 1)
        candidates = self.shot["candidates"] if snapshot else detect_marker(frame, expected, **options)
        for index, candidate in enumerate(candidates):
            for start, end in candidate.get("lines", []):
                cv2.line(image, tuple(np.rint(start).astype(int)), tuple(np.rint(end).astype(int)),
                         (255, 255, 0), 1)
            actual = (round(candidate["px"]), round(candidate["py"]))
            selected = snapshot and self.selection == index
            color = (0, 0, 255) if selected else (255, 0, 255)
            cv2.circle(image, actual, 9, color, 2)
            cv2.putText(image, str(index + 1), (actual[0] + 10, actual[1]),
                        cv2.FONT_HERSHEY_SIMPLEX, .45, color, 1)
            if selected:
                values = self.cal.error(self.target, (candidate["px"], candidate["py"]))
                corrected = (round(values["actual_px"]), round(values["actual_py"]))
                cv2.line(image, target, corrected, (0, 0, 255), 2)
                caption = (f"dX={values['dx_mm']:+.2f} dY={values['dy_mm']:+.2f} "
                           f"e={values['error_mm']:.2f} mm")
                coordinates = (f"Center=({candidate['px']:.1f},{candidate['py']:.1f}) "
                               f"Target=({target[0]},{target[1]}) e={values['error_px']:.2f}px")
                cv2.putText(image, coordinates, (8, image.shape[0] - 36),
                            cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 0, 255), 1)
                cv2.putText(image, caption, (8, image.shape[0] - 14),
                            cv2.FONT_HERSHEY_SIMPLEX, .55, (0, 0, 255), 2)
        title = f"{self.source} -> {self.target} | {self.state()}"
        hint = ("Click center | S=Save SPACE=Retake C=Continue" if snapshot
                else "H=Home M=Move SPACE=Photo N=Next Q=Quit")
        for y, text in ((22, title), (43, hint)):
            cv2.putText(image, text, (8, y), cv2.FONT_HERSHEY_SIMPLEX, .48, (0, 255, 255), 2)
        return image

    def record(self, status, candidate=None):
        target = self.cal.points[self.target]
        values = {key: "" for key in self.cal.error(self.target, self.cal.expected_marker(self.target))}
        values.update(target_px=target["px"], target_py=target["py"],
                      target_x_mm=target["rob_x"], target_y_mm=target["rob_y"])
        if candidate is not None:
            values = self.cal.error(self.target, (candidate["px"], candidate["py"]))
        return dict(capture_id=self.shot["id"], move_id=self.job, timestamp=self.shot["timestamp"],
                    source=self.source, target=self.target, phase=self.args.phase,
                    control_mode="robot" if self.link else "manual", status=status,
                    measurement_mode=self.cal.mode, selection=self.selection_method,
                    marker_type=self.shot["detector"].get("marker", "black-dot"),
                    candidate_count=len(self.shot["candidates"]), **values,
                    raw_image=self.shot["id"] + "_raw.png",
                    snapshot_image=self.shot["id"] + "_board.png",
                    result_image=self.shot["id"] + "_result.png")

    def finalize_unaccepted(self):
        if self.shot is None or self.shot["saved"]:
            return
        count = len(self.shot["candidates"])
        status = "marker_missing" if count == 0 else "ambiguous" if count > 1 else "not_accepted"
        self.store.image(self.shot["id"] + "_result.png", self.draw(self.shot["frame"], True))
        self.store.append(self.record(status))
        self.shot["saved"] = True

    def capture(self, raw, frame):
        if not self.store.reference_ready:
            raise ValueError("Cần chụp và lưu đủ 90 giao điểm trước khi đo.")
        if not self.can_capture():
            raise ValueError("Chưa nhận MEASURE_READY của đúng lần di chuyển; không chụp đo.")
        if self.link and time.monotonic() - self.link.ready_at < self.args.settle:
            raise ValueError("Chờ robot ổn định thêm rồi nhấn SPACE.")
        self.finalize_unaccepted()
        self.calibration_locked = True
        self.selection_method = ""
        options = self.detector_options()
        candidates = detect_marker(frame, self.cal.expected_marker(self.target), **options)
        shot_id = str(time.time_ns())
        self.store.image(shot_id + "_raw.png", raw)
        self.store.image(shot_id + "_board.png", frame)
        self.shot = dict(id=shot_id, timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
                         frame=frame.copy(), candidates=candidates, detector=options, saved=False)
        self.selection = 0 if len(candidates) == 1 else None
        if self.selection is not None:
            self.selection_method = "single_candidate_user_confirmed"
        self.store.event("snapshot", capture_id=shot_id, move_id=self.job,
                         source=self.source, target=self.target, detector=options,
                         candidates=candidates, raw_frame_size=[raw.shape[1], raw.shape[0]])
        cv2.namedWindow(SHOT_WINDOW)
        cv2.setMouseCallback(SHOT_WINDOW, self.choose_marker)
        self.message = (f"Tìm {len(candidates)} tâm. Kiểm tra giao hai nét đỏ/tâm dấu trên giác hút; "
                        "click chọn nếu có nhiều tâm, S lưu. Chưa thấy: chỉnh ngưỡng rồi SPACE.")

    def save(self):
        if not self.can_capture() or self.shot is None or self.shot["saved"]:
            raise ValueError("Cần một ảnh chụp mới khi robot đang dừng.")
        if self.selection is None:
            raise ValueError("Chưa xác định duy nhất chấm đen. Click đúng chấm hoặc chụp lại.")
        candidate = self.shot["candidates"][self.selection]
        record = self.record("accepted", candidate)
        self.store.image(self.shot["id"] + "_result.png", self.draw(self.shot["frame"], True))
        self.store.append(record)
        self.shot["saved"], self.accepted = True, True
        self.message = (f"{self.source}->{self.target}: ΔX={record['dx_mm']:+.3f} mm, "
                        f"ΔY={record['dy_mm']:+.3f} mm, e={record['error_mm']:.3f} mm. "
                    "C: nâng Z và về Home (chế độ released).")

    def key(self, key, raw, frame):
        if key in (ord("h"), ord("m")) and not self.store.reference_ready:
            raise ValueError("Cần chụp và lưu đủ 90 giao điểm trước khi di chuyển robot.")
        if key == ord("h") and self.link:
            self.link.home()
        elif key == ord("m"):
            if not self.link:
                raise ValueError("Chế độ thủ công: không gửi lệnh robot. SPACE để chụp.")
            if self.source == self.target:
                raise ValueError("Ô nguồn và ô đích phải khác nhau.")
            self.job = self.link.start(self.cal.points[self.source], self.cal.points[self.target],
                                       self.args.phase)
            self.calibration_locked = True
            self.shot, self.selection, self.accepted = None, None, False
            self.in_move = True
            self.store.event("move_requested", move_id=self.job, source=self.source,
                             target=self.target, phase=self.args.phase)
        elif key == 32:
            self.capture(raw, frame)
        elif key == ord("s"):
            self.save()
        elif key == ord("l"):
            if not self.args.marker_map:
                raise ValueError("Chưa chỉ định đường dẫn --marker-map để nạp.")
            if self.calibration_locked or self.state() not in ("IDLE", "UNHOMED", "MANUAL"):
                raise ValueError("Chỉ nạp marker map trước lần di chuyển/chụp đo đầu tiên.")
            corrected = Calibration(self.cal.path, self.args.marker_map)
            self.store.activate_calibration(corrected, self.store.metadata["reference_source"])
            self.cal = corrected
            self.message = "Đã nạp marker map đúng với 90 mốc của phiên hiện tại."
        elif key in (ord("c"), ord("b")) and self.link:
            if key == ord("c") and not self.accepted:
                raise ValueError("Chưa lưu phép đo. S để lưu, hoặc B bỏ đo và hoàn tất đặt quân.")
            self.finalize_unaccepted()
            self.link.resume()
            self.store.event("continue" if key == ord("c") else "skip_measurement",
                             move_id=self.job, source=self.source, target=self.target)
        elif key == ord("n"):
            if self.in_move or self.state() not in ("IDLE", "MANUAL"):
                raise ValueError("Chờ robot hoàn tất trước khi chọn chặng tiếp theo.")
            self.finalize_unaccepted()
            if self.route_index + 2 < len(self.args.route):
                self.route_index += 1
                self.source, self.target = self.args.route[self.route_index:self.route_index + 2]
            else:
                self.source, self.target = self.target, self.source
            self.shot, self.selection, self.accepted = None, None, False
            self.message = f"Chặng tiếp theo: {self.source}->{self.target}. M để chạy."

    def update(self):
        if self.link:
            self.link.poll()
            if self.link.state != self.last_state:
                self.store.event("robot_state", move_id=self.job, state=self.link.state,
                                 detail=self.link.message)
                if self.last_state == "FINISHING" and self.link.state == "IDLE":
                    self.in_move = False
                self.last_state = self.link.state
                self.message = self.link.message


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--calibration", type=Path, default=ROOT / "measurement_calibration.json",
                        help="Mốc đã lưu cho --image; chạy camera luôn chọn lại 4 góc và chụp 90 mốc.")
    parser.add_argument("--marker-map", type=Path, help="Mốc quang học cùng độ cao chấm đen; xem hướng dẫn.")
    parser.add_argument("--camera", type=int, default=cfg.CAMERA_INDEX)
    parser.add_argument("--port", default=cfg.ARDUINO_PORT)
    parser.add_argument("--baud", type=int, default=cfg.ARDUINO_BAUDRATE)
    parser.add_argument("--manual", action="store_true", help="Chỉ camera, không mở cổng COM.")
    parser.add_argument("--image", type=Path, help="Đo thử ảnh camera GỐC; không mở COM/camera.")
    parser.add_argument("--route", nargs="+", default=["A1", "A3"], help="Ví dụ A1 A3 C3 C5")
    parser.add_argument("--phase", choices=["lowered", "travel", "released"], default="released")
    parser.add_argument("--settle", type=float, default=1.0, help="Giây chờ ổn định sau READY.")
    parser.add_argument("--timeout", type=float, default=90.0, help="Giây chờ lệnh robot hoàn tất.")
    parser.add_argument("--threshold", type=int, default=65)
    parser.add_argument("--marker", choices=("red-cross", "black-dot"), default="red-cross",
                        help="Mặc định đo giao hai đường đỏ; black-dot dùng dấu đen cũ.")
    parser.add_argument("--radius", type=int, default=65, help="Bán kính vùng tìm chấm, pixel.")
    parser.add_argument("--min-area", type=float, default=8)
    parser.add_argument("--max-area", type=float, default=450)
    parser.add_argument("--output", type=Path, default=ROOT / "suction_accuracy_results")
    args = parser.parse_args(argv)
    args.route = [label.upper() for label in args.route]
    if len(args.route) < 2 or any(label not in LABELS for label in args.route):
        parser.error("--route cần ít nhất hai ô A1..J9.")
    if any(a == b for a, b in zip(args.route, args.route[1:])):
        parser.error("Hai ô liên tiếp phải khác nhau.")
    if (not all(math.isfinite(x) for x in (args.settle, args.timeout, args.min_area, args.max_area))
            or args.settle < 0 or args.timeout <= 0 or not 0 < args.min_area < args.max_area
            or not 0 <= args.threshold <= 255 or not 5 <= args.radius <= 400):
        parser.error("Tham số thời gian/ngưỡng/diện tích/vùng tìm không hợp lệ.")
    if args.image:
        args.manual = True
    return args


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    args = parse_args(argv)
    cap, serial_port, app = None, None, None
    try:
        calibration = Calibration(args.calibration, args.marker_map) if args.image else None
        still = None
        if args.image:
            still = cv2.imdecode(np.frombuffer(args.image.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
            if still is None:
                raise ValueError("Không đọc được ảnh đầu vào.")
        else:
            cap = cv2.VideoCapture(args.camera)
            if not cap.isOpened():
                raise OSError(f"Không mở được camera {args.camera}.")
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        store = ResultStore(args.output, calibration, args, pending_reference=not args.image)
        if cap is not None:
            calibration = capture_startup_reference(cap, calibration, store)
            if calibration is None:
                print("Đã hủy chụp mốc. Chưa kết nối điều khiển robot.")
                return 0
            if args.marker_map:
                try:
                    calibration = Calibration(calibration.path, args.marker_map)
                    store.activate_calibration(calibration, "startup_empty_board")
                except (OSError, ValueError, KeyError, TypeError, cv2.error) as exc:
                    print("Chưa áp dụng marker map:", exc)
                    print("Dùng mốc mới của phiên để lập marker map, rồi nhấn L trước lần đo đầu.")
        link = None
        if not args.manual:
            import serial
            serial_port = serial.Serial(args.port, args.baud, timeout=0, write_timeout=1)
            link = RobotLink(serial_port, args.timeout)
        app = MeasurementApp(args, calibration, link, store)
        cv2.namedWindow(WINDOW)
        cv2.createTrackbar("Red saturation" if args.marker == "red-cross" else "Black threshold",
                           WINDOW, args.threshold, 255, lambda _: None)
        cv2.createTrackbar("Search radius", WINDOW, args.radius, 400, lambda _: None)
        cv2.setMouseCallback(WINDOW, app.choose_grid)
        print("BƯỚC 3: Dùng 90 mốc đã lưu của phiên. Giữ camera/bàn cố định từ lúc chọn 4 góc.")
        print("H: Home XY khi Z đang nâng. Đặt quân tại nguồn, để trống đích và đường di chuyển.")
        print("M: gắp và dừng ở đích; SPACE: chụp; click chấm; S: lưu; C: hoàn tất và về Home.")
        print("Chế độ:", args.phase, "| released: đã nhả quân, Z vẫn ở dưới đến khi nhấn C.")
        print("B: bỏ phép đo rồi đặt xong; N: chặng tiếp; Q: thoát khi robot rảnh.")
        print("L: nạp --marker-map đúng mốc phiên hiện tại, trước lần đo/di chuyển đầu.")
        print("Loại dấu tâm:", args.marker, "| Đặt hai nét đỏ rõ trên nền sáng, camera thấy đủ bốn nhánh.")
        print("Kết quả:", store.path)
        print("SHA256 hiệu chuẩn:", calibration.digest)
        if calibration.mode == "board_projection_uncorrected_height":
            print("Chưa bù độ cao chấm đen: mm là độ lệch chiếu theo mặt bàn, xem hướng dẫn marker-map.")
        if "raw_frame_size" not in calibration.data:
            print("File mốc cũ chưa ghi độ phân giải ảnh gốc; dùng cùng camera và chế độ chụp lúc tạo mốc.")
        previous_message = None
        warm_until = time.monotonic() + 1.0
        while True:
            if still is None:
                ok, raw = cap.read()
                if not ok:
                    raise OSError("Mất ảnh camera; firmware tiếp tục chờ nếu đang dừng đo.")
            else:
                raw = still.copy()
            frame = calibration.frame(raw)
            app.update()
            cv2.imshow(WINDOW, app.draw(frame))
            if app.shot is not None:
                cv2.imshow(SHOT_WINDOW, app.draw(app.shot["frame"], True))
            if app.message != previous_message:
                print(app.message)
                previous_message = app.message
            key = cv2.waitKey(20) & 0xFF
            if 65 <= key <= 90:
                key += 32
            closed = cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1
            if closed:
                break
            if key in (ord("q"), 27):
                if app.state() in ("MOVING", "PAUSED", "FINISHING", "HOMING"):
                    app.message = "Robot đang chạy/giữ quân. C hoàn tất hoặc B bỏ đo, rồi Q."
                else:
                    break
            elif time.monotonic() >= warm_until:
                try:
                    app.key(key, raw, frame)
                except ValueError as exc:
                    app.message = str(exc)
        return 0
    except (OSError, ValueError, KeyError, TypeError, cv2.error) as exc:
        print("Lỗi:", exc, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Đã ngắt chương trình.")
        return 130
    finally:
        if app is not None:
            try:
                app.finalize_unaccepted()
                app.store.event("session_closed", move_id=app.job, state=app.state())
            except (OSError, ValueError, cv2.error) as exc:
                print("Không lưu được lần chụp cuối:", exc, file=sys.stderr)
            if app.state() not in ("IDLE", "UNHOMED", "MANUAL", "CONNECTING"):
                print("Phiên đóng khi robot chưa hoàn tất. Không tự thả/về Home; kiểm tra phần cứng.")
        if cap is not None:
            cap.release()
        if serial_port is not None:
            serial_port.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    raise SystemExit(main())
