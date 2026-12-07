"""Chơi cờ bằng engine và đo tâm giác hút sau mỗi nước robot.

Chạy: .venv\\Scripts\\python.exe testrobot_measure.py --difficulty hard
Chọn 4 góc -> ENTER; G -> ENTER lưu lưới; H Home; A người trước / B robot trước.
Mỗi lượt người chơi đi xong nhấn A. Robot thả quân, tự chụp tâm rồi chờ S -> C.
Cần nạp bản firmware/robotchess_measure/robotchess_measure.ino có MEASURE_CAPS capture để xử lý ăn quân.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import math
from pathlib import Path
import re
import subprocess
import sys
import traceback
import time

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cv2
import numpy as np

import config as cfg
from software.chess_engine.engines import (
    EleeyeEngine, PikafishEngine, WukongEngine, apply_ucci_move_to_fen_board,
    ucci_to_grid_label, validate_opponent_transition, _parse_fen, _gen_legal_moves,
)
from software.measurement.measure_suction_error import (
    Calibration, MeasurementApp, ResultStore, RobotLink, ROOT, SHOT_WINDOW, WINDOW,
    capture_startup_reference, draw_reference,
)
from software.vision.board_vision import generate_fen_and_mapping


def board_part(fen):
    return fen.split()[0]


def has_legal_moves(fen, side):
    return bool(_gen_legal_moves(_parse_fen(fen)[0], side))


def map_detections(detections, calibration, side):
    """Không thay mốc lưới bằng tâm quân; từ chối các phép gán mơ hồ."""
    occupied, pieces = {}, []
    for detection in detections:
        name, x, y, radius = (detection[k] for k in ("class", "cx", "cy", "radius"))
        symbol = cfg.FEN_MAP.get(name, cfg.FEN_MAP.get(name.lower()))
        if not symbol or not np.isfinite([x, y, radius]).all():
            raise ValueError(f"Nhận diện quân không hợp lệ: {name}.")
        point = min(calibration.points.values(), key=lambda p: math.hypot(p["px"] - x, p["py"] - y))
        if math.hypot(point["px"] - x, point["py"] - y) >= cfg.PIECE_TO_GRID_MAX_DIST_PX:
            raise ValueError(f"Quân {name} quá xa giao điểm. Kiểm tra bàn rồi A chụp lại.")
        if point["label"] in occupied:
            raise ValueError(f"Có hai nhận diện cùng ô {point['label']}; A chụp lại.")
        occupied[point["label"]] = symbol
        pieces.append((x, y, radius, name))
    if list(occupied.values()).count("K") != 1 or list(occupied.values()).count("k") != 1:
        raise ValueError("Ảnh phải nhận diện đúng một tướng mỗi bên; kiểm tra bàn rồi A chụp lại.")
    fen, names, centers = generate_fen_and_mapping(
        list(calibration.points.values()), pieces, cfg.FEN_MAP, side, cfg.PIECE_TO_GRID_MAX_DIST_PX)
    # Giữ tâm float để tọa độ gắp không bị làm tròn pixel trong hàm legacy.
    for point, piece in zip(occupied, pieces):
        centers[point] = piece[:2]
    return dict(fen=fen, names=names, centers=centers, detections=detections)


def scan_board(model, frame, calibration, side):
    output = model.predict(source=frame, conf=cfg.CONF_THRESHOLD, verbose=False)[0]
    detections = []
    for box in output.boxes:
        x1, y1, x2, y2 = map(float, box.xyxy[0].cpu().numpy())
        detections.append(dict(
            **{"class": model.names[int(box.cls[0])]}, cx=(x1 + x2) / 2, cy=(y1 + y2) / 2,
            radius=min(x2 - x1, y2 - y1) / 2, confidence=float(box.conf[0]),
        ))
    return map_detections(detections, calibration, side)


def pickup_point(calibration, label, center):
    point = dict(calibration.points[label])
    delta = (np.asarray(center) - [point["px"], point["py"]]) @ calibration.linear
    point["rob_x"] += float(delta[0])
    point["rob_y"] += float(delta[1])
    return point


def plan_move(scan, move, calibration, side):
    if not re.fullmatch(r"[a-i][0-9][a-i][0-9]", move or ""):
        raise ValueError(f"Engine trả nước đi không hợp lệ: {move!r}.")
    source, target = ucci_to_grid_label(move[:2]), ucci_to_grid_label(move[2:])
    predicted = apply_ucci_move_to_fen_board(scan["fen"], move, side)
    valid, reason, _ = validate_opponent_transition(scan["fen"], predicted, side)
    if not valid:
        raise ValueError("Nước engine không hợp lệ trên ảnh bàn: " + str(reason))
    return dict(move=move, source=source, target=target, predicted=predicted,
                pickup=pickup_point(calibration, source, scan["centers"][source]),
                destination=dict(calibration.points[target]),
                enemy=pickup_point(calibration, target, scan["centers"][target])
                if target in scan["names"] else None)


class GameRobotLink(RobotLink):
    def __init__(self, serial_port, timeout=120):
        super().__init__(serial_port, timeout)
        self.capabilities = set()

    def receive(self, line):
        if line.startswith("MEASURE_CAPS "):
            self.capabilities.update(line.split()[1:])
            return
        super().receive(line)

    def start_capture(self, source, enemy, target):
        if self.state != "IDLE":
            raise ValueError("Robot chưa sẵn sàng.")
        if "capture" not in self.capabilities:
            raise ValueError("Cần nạp lại robotchess_measure.ino mới có hỗ trợ ăn quân.")
        for point in (source, enemy, target):
            if not 110 <= math.hypot(point["rob_x"], point["rob_y"]) <= 470:
                raise ValueError("Tọa độ gắp/đặt ngoài vùng làm việc robot.")
        self.job = str(time.time_ns())[-12:]
        coordinates = " ".join(f"{p[key]:.1f}" for p in (source, enemy, target)
                               for key in ("rob_x", "rob_y"))
        self.state, self.deadline = "MOVING", time.monotonic() + self.timeout
        self.ready_at = None
        self.send(f"measure_capture {self.job} {coordinates} released")
        self.message = "Đang đưa quân bị ăn ra khay rồi đặt quân robot tại đích."
        return self.job


def make_engine(difficulty):
    if difficulty == "easy":
        return WukongEngine(uci_js_path=str(ROOT / cfg.WUKONG_UCI_PATH),
                            hash_mb=cfg.ENGINE_HASH_MB)
    if difficulty == "medium":
        return EleeyeEngine(engine_path=str(ROOT / cfg.ELEEYE_ENGINE_PATH))
    return PikafishEngine(str(ROOT / cfg.ENGINE_PATH), threads=cfg.ENGINE_THREADS,
                         hash_mb=cfg.ENGINE_HASH_MB, elo=cfg.ENGINE_ELO or None,
                         skill_level=cfg.ENGINE_SKILL_LEVEL if cfg.ENGINE_SKILL_LEVEL >= 0 else None,
                         limit_strength=cfg.ENGINE_LIMIT_STRENGTH or cfg.ENGINE_ELO > 0
                         or cfg.ENGINE_SKILL_LEVEL >= 0)


class EngineWorker:
    """Engine đọc stdout trong thread; camera và serial vẫn được xử lý liên tục."""
    def __init__(self, difficulty, think_ms, timeout):
        self.difficulty, self.think_ms, self.timeout = difficulty, think_ms, timeout
        self.engine = None
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chess_engine")
        self.future = None
        self.started = None

    def submit(self, fen, start_fen, history):
        if self.future is not None:
            raise ValueError("Engine vẫn đang tính.")
        if self.engine is None:
            self.engine = make_engine(self.difficulty)
            self.engine.start()
        self.started = time.monotonic()
        self.future = self.pool.submit(self.engine.get_best_move, fen, self.think_ms,
                                       start_fen=start_fen, move_history=list(history))

    def poll(self):
        if self.future is None:
            return None
        if self.future.done():
            future, self.future = self.future, None
            return future.result()
        if time.monotonic() - self.started > self.timeout:
            self.close()
            raise ValueError("Engine quá thời gian chờ. Chưa gửi lệnh robot; N để bắt đầu ván mới.")
        return None

    def close(self):
        if self.engine is not None:
            process = self.engine.engine
            if process is not None:
                if process.poll() is None:
                    # terminate cũng giải phóng readline của worker nếu engine bị treo.
                    process.terminate()
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=2)
            self.engine = None
        self.pool.shutdown(wait=False, cancel_futures=True)


class GameMeasurementApp(MeasurementApp):
    def __init__(self, args, calibration, link, store, model, worker):
        super().__init__(args, calibration, link, store)
        self.model, self.worker = model, worker
        self.stage = "SETUP"
        self.start_fen = None
        self.confirmed_fen = None
        self.current_scan = None
        self.plan = None
        self.history = []
        self.auto_photo_taken = False
        self.verify_at = None
        self.message = "H: Home; xếp cờ; A: người đi trước, B: robot đi trước; 1/2/3: mức engine."

    def choose_grid(self, *_args):
        pass  # Nguồn/đích luôn lấy từ nước engine, không đổi bằng click.

    def observe(self, raw, frame, purpose):
        scan = scan_board(self.model, frame, self.cal, self.args.robot_side)
        scan_id = str(time.time_ns())
        self.store.image(scan_id + "_chess_raw.png", raw)
        annotated = draw_reference(frame, self.cal.points.values())
        for label, center in scan["centers"].items():
            x, y = map(round, center)
            cv2.circle(annotated, (x, y), 7, (255, 0, 255), 2)
            cv2.putText(annotated, scan["names"][label], (x - 20, y + 20),
                        cv2.FONT_HERSHEY_SIMPLEX, .35, (255, 0, 255), 1)
        self.store.image(scan_id + "_chess_result.png", annotated)
        self.store.event("chess_scan", scan_id=scan_id, purpose=purpose, fen=scan["fen"],
                         names=scan["names"], centers=scan["centers"], detections=scan["detections"])
        cv2.imshow("Chess recognition", annotated)
        print("FEN:", scan["fen"])
        return scan

    def begin(self, raw, frame, robot_first):
        if self.link.state != "IDLE" or not self.store.reference_ready:
            raise ValueError("Cần lưu lưới và H Home xong trước khi bắt đầu ván.")
        if "capture" not in self.link.capabilities:
            raise ValueError("Firmware chưa báo hỗ trợ ăn quân; nạp lại robotchess_measure.ino mới.")
        scan = self.observe(raw, frame, "initial_board")
        side = self.args.robot_side if robot_first else ("w" if self.args.robot_side == "b" else "b")
        self.start_fen = board_part(scan["fen"]) + f" {side} - - 0 1"
        self.confirmed_fen = scan["fen"]
        self.current_scan = scan
        self.history = []
        self.calibration_locked = True
        self.store.event("game_started", first=side, robot_side=self.args.robot_side,
                         difficulty=self.worker.difficulty, start_fen=self.start_fen)
        if robot_first:
            self.search(scan)
        else:
            self.stage = "WAIT_HUMAN"
            self.message = "Đã lưu thế cờ ban đầu. Bạn đi một nước rồi nhấn A."

    def search(self, scan):
        self.current_scan = scan
        self.stage = "THINKING"
        self.worker.submit(scan["fen"], self.start_fen, self.history)
        self.message = f"Engine {self.worker.difficulty} đang tính nước; giữ nguyên bàn cờ."

    def human_moved(self, raw, frame):
        scan = self.observe(raw, frame, "human_move")
        opponent = "w" if self.args.robot_side == "b" else "b"
        valid, reason, move = validate_opponent_transition(self.confirmed_fen, scan["fen"], opponent)
        if not valid:
            raise ValueError("Chưa chấp nhận nước người chơi: " + str(reason))
        self.history.append(move)
        self.confirmed_fen = scan["fen"]
        self.store.event("human_move", move=move, fen=scan["fen"])
        self.search(scan)

    def execute_engine_move(self, move, engine_message):
        if not move:
            if has_legal_moves(self.current_scan["fen"], self.args.robot_side):
                raise ValueError("Engine không trả nước dù còn nước hợp lệ: " + str(engine_message))
            self.stage = "GAME_OVER"
            self.message = "Robot hết nước hợp lệ. Kết thúc ván; N để chơi lại."
            return
        plan = plan_move(self.current_scan, move, self.cal, self.args.robot_side)
        if self.link.state != "IDLE":
            raise ValueError("Robot chưa rảnh; không gửi nước engine.")
        self.store.event("engine_decision", **plan, fen=self.current_scan["fen"],
                         engine_message=engine_message, difficulty=self.worker.difficulty)
        if plan["enemy"] is None:
            job = self.link.start(plan["pickup"], plan["destination"], "released")
        else:
            job = self.link.start_capture(plan["pickup"], plan["enemy"], plan["destination"])
        self.plan, self.job = plan, job
        self.source, self.target = plan["source"], plan["target"]
        self.shot, self.selection, self.accepted = None, None, False
        self.auto_photo_taken, self.in_move = False, True
        self.stage = "ROBOT_MOVE"
        self.store.event("move_requested", move_id=job, move=move, source=self.source,
                         target=self.target, capture=plan["enemy"] is not None, phase="released")
        self.message = f"Engine chọn {self.source}->{self.target}; robot sẽ thả quân rồi dừng đo."

    def verify_robot(self, raw, frame):
        scan = self.observe(raw, frame, "verify_robot_placement")
        if board_part(scan["fen"]) != board_part(self.plan["predicted"]):
            raise ValueError("Ảnh bàn chưa khớp nước robot. Kiểm tra gắp/đặt và nhận diện, rồi A chụp lại; chưa đi nước người.")
        self.history.append(self.plan["move"])
        self.confirmed_fen = scan["fen"]
        self.store.event("robot_move_verified", move_id=self.job, move=self.plan["move"], fen=scan["fen"])
        opponent = "w" if self.args.robot_side == "b" else "b"
        if not has_legal_moves(scan["fen"], opponent):
            self.stage = "GAME_OVER"
            self.message = "Đối thủ hết nước hợp lệ. Robot thắng; N để chơi lại."
        else:
            self.stage = "WAIT_HUMAN"
            self.message = "Đã kiểm tra robot đặt xong. Đến lượt bạn: đi quân rồi nhấn A."

    def tick(self, raw, frame):
        previous = self.link.state
        super().update()
        if self.link.state == "FAULT":
            self.stage = "FAULT"
            return
        if self.stage == "THINKING":
            try:
                result = self.worker.poll()
                if result is not None:
                    self.execute_engine_move(*result)
            except (OSError, ValueError, KeyError, RuntimeError) as exc:
                self.stage = "ENGINE_ERROR"
                self.message = str(exc)
                self.store.event("engine_error", detail=str(exc))
        if self.stage == "ROBOT_MOVE":
            if (self.link.state == "PAUSED" and not self.auto_photo_taken
                    and time.monotonic() - self.link.ready_at >= self.args.settle):
                self.auto_photo_taken = True
                self.capture(raw, frame)
                self.message += " Robot vẫn dừng: S lưu, C nâng Z/về Home; SPACE chụp lại."
            if previous == "FINISHING" and self.link.state == "IDLE":
                self.in_move = False
                self.stage = "VERIFY_ROBOT"
                self.verify_at = time.monotonic() + self.args.settle
                self.message = "Robot đã về Home. Chờ kiểm tra ảnh bàn trước khi người chơi đi tiếp."
        if self.stage == "VERIFY_ROBOT" and time.monotonic() >= self.verify_at:
            self.stage = "VERIFY_RETRY"
            try:
                self.verify_robot(raw, frame)
            except ValueError as exc:
                self.message = str(exc)

    def key(self, key, raw, frame):
        if self.link.state == "PAUSED":
            if key in (32, ord("s"), ord("c"), ord("b")):
                super().key(key, raw, frame)
            return
        if key in (ord("1"), ord("2"), ord("3")) and self.stage == "SETUP":
            difficulty = {ord("1"): "easy", ord("2"): "medium", ord("3"): "hard"}[key]
            self.worker.close()
            self.worker = EngineWorker(difficulty, self.args.think_ms, self.args.engine_timeout)
            self.message = f"Đã chọn engine {difficulty}. A: người trước, B: robot trước."
        elif key in (ord("h"), ord("l")) and self.stage == "SETUP":
            super().key(key, raw, frame)
        elif key == ord("a"):
            if self.stage == "SETUP":
                self.begin(raw, frame, robot_first=False)
            elif self.stage == "WAIT_HUMAN":
                self.human_moved(raw, frame)
            elif self.stage == "VERIFY_RETRY":
                self.verify_robot(raw, frame)
        elif key == ord("b") and self.stage == "SETUP":
            self.begin(raw, frame, robot_first=True)
        elif key == ord("n") and self.stage in ("GAME_OVER", "ENGINE_ERROR") and self.link.state == "IDLE":
            self.worker.close()
            self.worker = EngineWorker(self.worker.difficulty, self.args.think_ms, self.args.engine_timeout)
            self.stage = "SETUP"
            self.history = []
            self.plan = None
            self.shot, self.selection, self.accepted = None, None, False
            self.message = "Xếp lại cờ. A: người trước; B: robot trước."

    def draw(self, frame, snapshot=False):
        image = super().draw(frame, snapshot)
        if not snapshot:
            cv2.rectangle(image, (0, 0), (image.shape[1], 49), (25, 25, 25), -1)
            route = f"{self.source}->{self.target}" if self.plan else "Engine chooses move"
            title = f"{self.stage} | {self.worker.difficulty} | {route} | {self.link.state}"
            hint = ("S=Save C=Continue SPACE=Retake B=Skip" if self.link.state == "PAUSED"
                    else "H=Home | A=Human/Scan | B=Robot first | 1/2/3=Engine | Q=Quit")
            for y, text in ((20, title), (41, hint)):
                cv2.putText(image, text, (7, y), cv2.FONT_HERSHEY_SIMPLEX, .44, (0, 255, 255), 1)
        return image

    def record(self, status, candidate=None):
        return dict(super().record(status, candidate), engine=self.worker.difficulty,
                    move_uci=self.plan["move"] if self.plan else "", ply=len(self.history) + 1,
                    is_capture=bool(self.plan and self.plan["enemy"] is not None))


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--difficulty", choices=("easy", "medium", "hard"), default="hard")
    parser.add_argument("--robot-side", choices=("w", "b"), default=cfg.ROBOT_SIDE)
    parser.add_argument("--think-ms", type=int, default=cfg.THINK_TIME_MS)
    parser.add_argument("--engine-timeout", type=float, default=30)
    parser.add_argument("--model", type=Path, default=ROOT / cfg.MODEL_PATH)
    parser.add_argument("--camera", type=int, default=cfg.CAMERA_INDEX)
    parser.add_argument("--port", default=cfg.ARDUINO_PORT)
    parser.add_argument("--baud", type=int, default=cfg.ARDUINO_BAUDRATE)
    parser.add_argument("--calibration", type=Path, default=ROOT / "measurement_calibration.json",
                        help="Giữ tương thích lệnh cũ; luôn chọn lại 4 góc và chụp mốc trong phiên mới.")
    parser.add_argument("--marker-map", type=Path)
    parser.add_argument("--settle", type=float, default=1.0)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--threshold", type=int, default=65)
    parser.add_argument("--marker", choices=("red-cross", "black-dot"), default="red-cross",
                        help="Đo giao hai đường đỏ (mặc định) hoặc dấu đen cũ.")
    parser.add_argument("--radius", type=int, default=65)
    parser.add_argument("--min-area", type=float, default=8)
    parser.add_argument("--max-area", type=float, default=450)
    parser.add_argument("--output", type=Path, default=ROOT / "engine_suction_results")
    args = parser.parse_args(argv)
    if (not all(math.isfinite(v) for v in (args.engine_timeout, args.settle, args.timeout, args.min_area, args.max_area))
            or args.think_ms <= 0 or args.engine_timeout <= args.think_ms / 1000
            or args.settle < 0 or args.timeout <= 0 or not 0 < args.min_area < args.max_area
            or not 0 <= args.threshold <= 255 or not 5 <= args.radius <= 400):
        parser.error("Tham số thời gian/ngưỡng/vùng tìm không hợp lệ.")
    args.route, args.phase = ["A1", "A3"], "released"  # Sẽ thay bằng nước engine.
    return args


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    args = parse_args(argv)
    cap = serial_port = app = worker = store = None
    startup_step = "Chọn góc và lưu giao điểm"
    try:
        calibration = None
        cap = cv2.VideoCapture(args.camera)
        if not cap.isOpened():
            raise OSError(f"Không mở được camera {args.camera}.")
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        store = ResultStore(args.output, calibration, args, pending_reference=True)
        calibration = capture_startup_reference(cap, calibration, store)
        if calibration is None:
            return 0
        if args.marker_map:
            try:
                calibration = Calibration(calibration.path, args.marker_map)
                store.activate_calibration(calibration, "startup_empty_board")
            except (OSError, ValueError, KeyError, TypeError, cv2.error) as exc:
                print("Chưa áp dụng marker map:", exc, "| L để nạp map đúng mốc mới trước ván.")
        startup_step = "Nạp mô hình YOLO"
        print("Đã lưu tọa độ. Đang nạp mô hình YOLO...", flush=True)
        # Nạp model cục bộ; không tự tải trọng số nếu tên/path bị sai.
        if not args.model.is_file():
            raise OSError(f"Không tìm thấy mô hình YOLO: {args.model}")
        from ultralytics import YOLO
        import serial
        model = YOLO(str(args.model))
        worker = EngineWorker(args.difficulty, args.think_ms, args.engine_timeout)
        startup_step = f"Kết nối Arduino tại {args.port}"
        print(startup_step, flush=True)
        serial_port = serial.Serial(args.port, args.baud, timeout=0, write_timeout=1)
        startup_step = "Chơi cờ và đo tâm"
        app = GameMeasurementApp(args, calibration, GameRobotLink(serial_port, args.timeout), store, model, worker)
        cv2.namedWindow(WINDOW)
        cv2.createTrackbar("Red saturation" if args.marker == "red-cross" else "Black threshold",
                           WINDOW, args.threshold, 255, lambda _: None)
        cv2.createTrackbar("Search radius", WINDOW, args.radius, 400, lambda _: None)
        print("Đã lưu lưới. H Home khi Z nâng; xếp cờ; 1=Wukong, 2=Eleeye, 3=Pikafish.")
        print("A: lưu bàn ban đầu, người đi trước; B: robot đi trước. Người đi xong: A.")
        print("Loại dấu tâm:", args.marker)
        print("Robot thả quân rồi tự chụp tâm: kiểm tra giao hai nét đỏ, S lưu, C nâng Z và về Home.")
        print("Chờ báo 'Đến lượt bạn' sau kiểm tra ảnh bàn rồi mới đi tiếp. B lúc dừng: bỏ phép đo.")
        print("Kết quả:", store.path, "| SHA256:", calibration.digest)
        if calibration.mode == "board_projection_uncorrected_height":
            print("Chưa bù độ cao chấm đen; số mm là độ lệch chiếu theo mặt bàn.")
        previous_message = None
        while True:
            ok, raw = cap.read()
            if not ok:
                raise OSError("Mất ảnh camera; firmware đang dừng sẽ tiếp tục chờ.")
            frame = app.cal.frame(raw)
            app.tick(raw, frame)
            cv2.imshow(WINDOW, app.draw(frame))
            if app.shot is not None:
                cv2.imshow(SHOT_WINDOW, app.draw(app.shot["frame"], True))
            if app.message != previous_message:
                print(app.message)
                previous_message = app.message
            key = cv2.waitKey(20) & 0xFF
            if 65 <= key <= 90:
                key += 32
            if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                break
            if key in (ord("q"), 27):
                if app.link.state in ("MOVING", "PAUSED", "FINISHING", "HOMING"):
                    app.message = "Robot chưa hoàn tất. S/C hoặc B để hoàn tất rồi Q."
                else:
                    break
            else:
                try:
                    app.key(key, raw, frame)
                except (ValueError, OSError, RuntimeError) as exc:
                    app.message = str(exc)
                    if app.stage == "THINKING":
                        app.stage = "ENGINE_ERROR"
        return 0
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError, cv2.error) as exc:
        print(f"Lỗi tại bước '{startup_step}': {exc}", file=sys.stderr, flush=True)
        if startup_step.startswith("Kết nối Arduino"):
            from serial.tools import list_ports
            print("Các cổng hiện có:", [(p.device, p.description) for p in list_ports.comports()],
                  file=sys.stderr)
            print("Chọn đúng cổng bằng --port COM5 (thay COM5 theo Arduino IDE), đóng Serial Monitor.",
                  file=sys.stderr)
        if store is not None:
            try:
                error_path = store.path / "error.log"
                error_path.write_text(f"Bước: {startup_step}\n{traceback.format_exc()}", encoding="utf-8")
                store.event("session_error", step=startup_step, error=str(exc))
                print("Chi tiết lỗi:", error_path, file=sys.stderr)
            except OSError as log_error:
                print("Không ghi được nhật ký lỗi:", log_error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    finally:
        if app is not None:
            try:
                app.finalize_unaccepted()
                app.store.event("session_closed", stage=app.stage, state=app.link.state)
            except (OSError, ValueError, cv2.error) as exc:
                print("Lỗi lưu cuối phiên:", exc, file=sys.stderr)
            app.worker.close()
            if app.link.state not in ("IDLE", "UNHOMED", "CONNECTING"):
                print("Robot chưa hoàn tất; không tự thả hoặc Home khi đóng chương trình.")
        elif worker is not None:
            worker.close()
        if cap is not None:
            cap.release()
        if serial_port is not None:
            serial_port.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    raise SystemExit(main())
