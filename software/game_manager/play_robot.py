"""
CCR3 - Chinese Chess Robot
Main orchestrator: live camera -> vision -> FEN -> Xiangqi engine -> SCARA serial command.
"""

import os
import sys
import time
import builtins
from functools import partial
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cv2
from ultralytics import YOLO

from software.chess_engine.engines import (
    PikafishEngine,
    EleeyeEngine,
    WukongEngine,
    apply_ucci_move_to_fen_board,
    ucci_to_grid_label,
    validate_opponent_transition,
)
from config import (
    ARDUINO_BAUDRATE,
    ARDUINO_PORT,
    ARDUINO_RESPONSE_TIMEOUT_SEC,
    CAMERA_INDEX,
    CAPTURE_BIN_POINT,
    CONF_THRESHOLD,
    CONTROL_PANEL_HEIGHT,
    CONTROL_PANEL_WIDTH,
    CONTROL_PANEL_WINDOW_NAME,
    ELEEYE_ENGINE_PATH,
    ENABLE_ARDUINO_SERIAL,
    ENGINE_HASH_MB,
    ENGINE_DIFFICULTY,
    ENGINE_ELO,
    ENGINE_ELO_PRESET_EASY,
    ENGINE_ELO_PRESET_MEDIUM,
    ENGINE_ELO_PRESET_HARD,
    ENGINE_LIMIT_STRENGTH,
    ENGINE_PATH,
    ENGINE_SKILL_LEVEL,
    ENGINE_THREADS,
    FEN_MAP,
    FRAME_OUTPUT_SIZE,
    FRAME_SQUARE_SIZE,
    HOMOGRAPHY_CALIB_WINDOW_NAME,
    HOMOGRAPHY_JSON_PATH,
    HOMOGRAPHY_WARP_HEIGHT,
    HOMOGRAPHY_WARP_WIDTH,
    GRID_AXIS_MIN_NEIGHBORS,
    GRID_BOUNDARY_TOLERANCE_PX,
    GRID_NEIGHBOR_MIN_SAME_COL,
    GRID_NEIGHBOR_MIN_SAME_ROW,
    GRID_NEIGHBOR_TOLERANCE_PX,
    LINE_LENGTH_DEFAULT,
    LINE_LENGTH_MAX,
    LINE_LENGTH_MIN,
    LIVE_GRID_CSV_PATH,
    LIVE_CAMERA_WINDOW_NAME,
    MAX_THICKNESS_DEFAULT,
    MAX_THICKNESS_MAX,
    MAX_THICKNESS_MIN_GAP,
    MIN_THICKNESS_DEFAULT,
    MIN_THICKNESS_MAX,
    MODEL_PATH,
    PIECE_CENTER_OVERRIDE_MAX_DIST_PX,
    PIECE_OCCLUSION_BBOX_MARGIN_PX,
    PIECE_TO_GRID_MAX_DIST_PX,
    REAL_HEIGHT_A1_J1,
    REAL_WIDTH_A1_A9,
    REFERENCE_GRID_CSV_PATH,
    REFERENCE_GRID_JSON_PATH,
    ROBOT_COMMAND_PATH,
    ROBOT_SIDE,
    OFFSET_X,
    OFFSET_Y,
    ROBOT_INVERT_Y,
    SHADOW_BUFFER_DEFAULT,
    SHADOW_BUFFER_MAX,
    SHADOW_RADIUS_BUFFER_WEIGHT,
    SHADOW_RADIUS_MIN_PX,
    SHADOW_RADIUS_SCALE,
    SHOW_TEXT_DEFAULT,
    SHOW_TEXT_MAX,
    SNAPSHOT_WINDOW_NAME,
    THRESHOLD_DEFAULT,
    THRESHOLD_MAX,
    THINK_TIME_MS,
    WUKONG_UCI_PATH,
)
from software.control.robot_interface import (
    build_point_payload,
    send_command_to_arduino,
    write_robot_command,
)
from software.vision.board_vision import (
    compute_homography_from_corners,
    detect_grid_points,
    generate_fen_and_mapping,
    load_homography,
    load_reference_grid,
    merge_with_reference,
    save_grid_csv,
    save_homography,
    save_reference_grid,
    warp_frame_with_homography,
)


sys.stdout.reconfigure(encoding="utf-8", line_buffering=True, write_through=True)
sys.stderr.reconfigure(encoding="utf-8", line_buffering=True, write_through=True)

# Force immediate console updates for every print call.
print = partial(builtins.print, flush=True)

last_lcd_message = None
lcd_locked = False

ELO_MIN = 400
ELO_MAX = 3000
ELO_STEP = 50


def nothing(_x):
    pass


def send_lcd_message(message, force=False):
    global last_lcd_message
    if lcd_locked and not force:
        return
    if message == last_lcd_message:
        return
    last_lcd_message = message
    if not ENABLE_ARDUINO_SERIAL:
        return
    send_command_to_arduino(
        {"mode": "lcd", "msg": message},
        ARDUINO_PORT,
        ARDUINO_BAUDRATE,
        ARDUINO_RESPONSE_TIMEOUT_SEC,
    )


def _resolve_engine_strength():
    difficulty = (ENGINE_DIFFICULTY or "").strip().lower()
    presets = {
        "easy": ENGINE_ELO_PRESET_EASY,
        "medium": ENGINE_ELO_PRESET_MEDIUM,
        "hard": ENGINE_ELO_PRESET_HARD,
    }

    if difficulty in presets:
        return presets[difficulty], None, True, difficulty

    elo = ENGINE_ELO if ENGINE_ELO and ENGINE_ELO > 0 else None
    skill = ENGINE_SKILL_LEVEL if ENGINE_SKILL_LEVEL is not None and ENGINE_SKILL_LEVEL >= 0 else None
    limit_strength = ENGINE_LIMIT_STRENGTH or (elo is not None) or (skill is not None)
    return elo, skill, limit_strength, None


def _format_engine_strength(elo, skill, limit_strength, preset_name):
    if not limit_strength:
        return "Unlimited"

    parts = []
    if preset_name:
        parts.append(f"Preset={preset_name}")
    if elo is not None:
        parts.append(f"Elo={elo}")
    if skill is not None:
        parts.append(f"Skill={skill}")
    return ", ".join(parts) if parts else "Limited"


def _clamp_elo(value):
    return max(ELO_MIN, min(ELO_MAX, int(value)))


def _short_strength_label(elo, skill, limit_strength, preset_name):
    if not limit_strength:
        return "MAX"
    if preset_name:
        return preset_name.upper()
    if elo is not None:
        return f"ELO {elo}"
    if skill is not None:
        return f"SK {skill}"
    return "LIMIT"


def get_winner_lcd_message(best_move, game_over_msg):
    if not game_over_msg:
        return None
    msg_upper = game_over_msg.upper()
    if "MÁY THẮNG" in msg_upper:
        return "Robot thang"
    if best_move is None:
        return "Nguoi choi thang"
    return None


def _fen_board_part(fen_string):
    if not fen_string:
        return None
    return fen_string.strip().split()[0]


def _same_board(fen_a, fen_b):
    return _fen_board_part(fen_a) == _fen_board_part(fen_b)


def setup_control_panel():
    cv2.namedWindow(CONTROL_PANEL_WINDOW_NAME)
    cv2.resizeWindow(CONTROL_PANEL_WINDOW_NAME, CONTROL_PANEL_WIDTH, CONTROL_PANEL_HEIGHT)
    cv2.createTrackbar("Line Length", CONTROL_PANEL_WINDOW_NAME, LINE_LENGTH_DEFAULT, LINE_LENGTH_MAX, nothing)
    cv2.createTrackbar("Threshold", CONTROL_PANEL_WINDOW_NAME, THRESHOLD_DEFAULT, THRESHOLD_MAX, nothing)
    cv2.createTrackbar("Min Thickness", CONTROL_PANEL_WINDOW_NAME, MIN_THICKNESS_DEFAULT, MIN_THICKNESS_MAX, nothing)
    cv2.createTrackbar("Max Thickness", CONTROL_PANEL_WINDOW_NAME, MAX_THICKNESS_DEFAULT, MAX_THICKNESS_MAX, nothing)
    cv2.createTrackbar("Shadow Buffer", CONTROL_PANEL_WINDOW_NAME, SHADOW_BUFFER_DEFAULT, SHADOW_BUFFER_MAX, nothing)
    cv2.createTrackbar("Show Text (0/1)", CONTROL_PANEL_WINDOW_NAME, SHOW_TEXT_DEFAULT, SHOW_TEXT_MAX, nothing)


def read_control_values():
    values = {
        "length_val": max(LINE_LENGTH_MIN, cv2.getTrackbarPos("Line Length", CONTROL_PANEL_WINDOW_NAME)),
        "thresh_val": cv2.getTrackbarPos("Threshold", CONTROL_PANEL_WINDOW_NAME),
        "min_thick": cv2.getTrackbarPos("Min Thickness", CONTROL_PANEL_WINDOW_NAME),
        "max_thick": cv2.getTrackbarPos("Max Thickness", CONTROL_PANEL_WINDOW_NAME),
        "shadow_buf": cv2.getTrackbarPos("Shadow Buffer", CONTROL_PANEL_WINDOW_NAME),
        "show_text": cv2.getTrackbarPos("Show Text (0/1)", CONTROL_PANEL_WINDOW_NAME),
    }
    values["max_thick"] = max(values["min_thick"] + MAX_THICKNESS_MIN_GAP, values["max_thick"])
    return values


def get_piece_points(model, frame, show_text, annotated_frame):
    results = model.predict(source=frame, conf=CONF_THRESHOLD, verbose=False)
    yolo_pieces = []
    pieces_list = []

    for box in results[0].boxes:
        x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
        cx, cy = int((x1 + x2) / 2), int((y1 + y2) / 2)
        r = int(min(x2 - x1, y2 - y1) / 2)
        cls_name = model.names[int(box.cls[0])]

        yolo_pieces.append((cx, cy, r, cls_name, int(x1), int(y1), int(x2), int(y2)))
        pieces_list.append((cx, cy, r))

        if show_text == 1:
            cv2.putText(
                annotated_frame,
                cls_name,
                (int(x1), int(y1) - 5),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (255, 0, 255),
                2,
            )

    return yolo_pieces, pieces_list


def calibrate_homography_from_frame(frame):
    points = []
    preview = frame.copy()
    win = HOMOGRAPHY_CALIB_WINDOW_NAME

    def _on_mouse(event, x, y, _flags, _param):
        if event != cv2.EVENT_LBUTTONDOWN or len(points) >= 4:
            return
        points.append((float(x), float(y)))

    cv2.namedWindow(win)
    cv2.setMouseCallback(win, _on_mouse)

    print("\n HOMOGRAPHY: Click 4 góc ngoài của bàn cờ theo thứ tự:")
    print("  1) Trên-trái, 2) Trên-phải, 3) Dưới-phải, 4) Dưới-trái")
    print("  Nhấn ENTER để xác nhận, ESC để hủy.\n")

    while True:
        preview = frame.copy()
        for idx, (px, py) in enumerate(points):
            cv2.circle(preview, (int(px), int(py)), 6, (0, 255, 255), -1)
            cv2.putText(
                preview,
                str(idx + 1),
                (int(px) + 8, int(py) - 8),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 255),
                2,
            )

        if len(points) >= 2:
            for i in range(len(points) - 1):
                p1 = (int(points[i][0]), int(points[i][1]))
                p2 = (int(points[i + 1][0]), int(points[i + 1][1]))
                cv2.line(preview, p1, p2, (0, 255, 255), 2)
        if len(points) == 4:
            p1 = (int(points[3][0]), int(points[3][1]))
            p2 = (int(points[0][0]), int(points[0][1]))
            cv2.line(preview, p1, p2, (0, 255, 255), 2)

        hint = f"Picked {len(points)}/4 | ENTER=Save ESC=Cancel"
        cv2.putText(preview, hint, (14, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 220, 0), 2)
        cv2.imshow(win, preview)

        key = cv2.waitKey(20) & 0xFF
        if key == 27:
            cv2.destroyWindow(win)
            return None, None
        if key in (13, 10):
            if len(points) != 4:
                print(" Cần chọn đủ 4 điểm góc trước khi lưu.")
                continue
            try:
                h_matrix = compute_homography_from_corners(points, HOMOGRAPHY_WARP_WIDTH, HOMOGRAPHY_WARP_HEIGHT)
            except Exception as exc:
                print(f" Lỗi tính Homography: {exc}")
                cv2.destroyWindow(win)
                return None, None

            warped_preview = warp_frame_with_homography(frame, h_matrix, HOMOGRAPHY_WARP_WIDTH, HOMOGRAPHY_WARP_HEIGHT)
            cv2.imshow(win, warped_preview)
            cv2.waitKey(200)
            cv2.destroyWindow(win)
            return h_matrix, points


def build_and_send_robot_command(
    current_fen,
    best_move,
    grid_to_piece,
    mapped_points,
    grid_to_center_px,
):
    grid_to_center_px = grid_to_center_px or {}
    def _pixel_to_robot_xy(px, py, points):
        a1 = next((pt for pt in points if pt.get("label") == "A1"), None)
        a9 = next((pt for pt in points if pt.get("label") == "A9"), None)
        j1 = next((pt for pt in points if pt.get("label") == "J1"), None)
        if not (a1 and a9 and j1):
            return None

        dx = abs(a9["px"] - a1["px"])
        dy = j1["py"] - a1["py"]
        if dx <= 0 or dy == 0:
            return None

        rob_x = -round(((px - a1["px"]) * (REAL_WIDTH_A1_A9 / dx)) - OFFSET_X, 1)
        if ROBOT_INVERT_Y:
            y_a1 = OFFSET_Y + REAL_HEIGHT_A1_J1
            y_j1 = OFFSET_Y
        else:
            y_a1 = OFFSET_Y
            y_j1 = OFFSET_Y + REAL_HEIGHT_A1_J1
        y_mm = y_a1 + ((py - a1["py"]) * (y_j1 - y_a1) / dy)
        rob_y = round(y_mm, 1)
        return rob_x, rob_y

    start_ucci = best_move[:2]
    end_ucci = best_move[2:4]

    start_label = ucci_to_grid_label(start_ucci)
    end_label = ucci_to_grid_label(end_ucci)
    piece_name = grid_to_piece.get(start_label, "Một quân cờ")
    captured_piece_name = grid_to_piece.get(end_label)

    print(f" PIKAFISH QUYẾT ĐỊNH: Quân {piece_name.upper()} di chuyển từ {start_label} đến {end_label}")

    start_pt = next((pt for pt in mapped_points if pt.get("label") == start_label), None)
    end_pt = next((pt for pt in mapped_points if pt.get("label") == end_label), None)
    if not (start_pt and end_pt):
        return False, " CẢNH BÁO: Không lấy được tọa độ XY do khuất lưới (A1, A9, J1)!"

    start_grid_xy = _pixel_to_robot_xy(start_pt["px"], start_pt["py"], mapped_points)
    if not start_grid_xy or start_grid_xy[0] is None:
        start_grid_xy = (start_pt.get("rob_x"), start_pt.get("rob_y"))

    end_grid_xy = _pixel_to_robot_xy(end_pt["px"], end_pt["py"], mapped_points)
    if not end_grid_xy or end_grid_xy[0] is None:
        end_grid_xy = (end_pt.get("rob_x"), end_pt.get("rob_y"))

    if start_grid_xy[0] is None or end_grid_xy[0] is None:
        return False, " CẢNH BÁO: Không lấy được tọa độ XY do khuất lưới (A1, A9, J1)!"

    # Prefer the detected piece center for pick-up to reduce positioning error.
    start_pick_xy = start_grid_xy
    start_center_px = grid_to_center_px.get(start_label)
    if start_center_px:
        start_center_xy = _pixel_to_robot_xy(start_center_px[0], start_center_px[1], mapped_points)
        if start_center_xy:
            start_pick_xy = start_center_xy

    end_pick_xy = end_grid_xy
    end_center_px = grid_to_center_px.get(end_label)
    if captured_piece_name and end_center_px:
        end_center_xy = _pixel_to_robot_xy(end_center_px[0], end_center_px[1], mapped_points)
        if end_center_xy:
            end_pick_xy = end_center_xy

    start_point = build_point_payload(start_label, start_pick_xy, piece_name)
    end_point = build_point_payload(end_label, end_grid_xy, captured_piece_name)
    command_id = f"cmd_{int(time.time() * 1000)}"

    robot_command = {
        "command_id": command_id,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "fen": current_fen,
        "robot_side": ROBOT_SIDE,
        "move_uci": best_move,
        "mode": "mode_1_move",
        "steps": [
            {
                "step": "move_piece",
                "from": start_point,
                "to": end_point,
            }
        ],
    }

    if captured_piece_name:
        robot_command["mode"] = "mode_2_capture"
        robot_command["steps"] = [
            {
                "step": "remove_captured_piece",
                "from": build_point_payload(end_label, end_pick_xy, captured_piece_name),
                "to": CAPTURE_BIN_POINT,
            },
            {
                "step": "move_piece",
                "from": build_point_payload(start_label, start_pick_xy, piece_name),
                "to": build_point_payload(end_label, end_grid_xy),
            },
        ]

    write_robot_command(robot_command, ROBOT_COMMAND_PATH)

    if not ENABLE_ARDUINO_SERIAL:
        return True, "Serial disabled"

    sent_ok, sent_msg = send_command_to_arduino(
        robot_command,
        ARDUINO_PORT,
        ARDUINO_BAUDRATE,
        ARDUINO_RESPONSE_TIMEOUT_SEC,
    )
    if not sent_ok:
        print(f" CẢNH BÁO SERIAL: {sent_msg}")
    return sent_ok, sent_msg


def create_engine(preset_name, engine_elo, engine_skill, engine_limit):
    if preset_name == "easy":
        return WukongEngine(uci_js_path=WUKONG_UCI_PATH, hash_mb=ENGINE_HASH_MB)
    elif preset_name == "medium":
        return EleeyeEngine(engine_path=ELEEYE_ENGINE_PATH)
    else:
        return PikafishEngine(
            ENGINE_PATH,
            threads=ENGINE_THREADS,
            hash_mb=ENGINE_HASH_MB,
            elo=engine_elo,
            skill_level=engine_skill,
            limit_strength=engine_limit,
        )

def main():
    global last_lcd_message, lcd_locked
    print(" Đang khởi động não bộ Pikafish...")
    engine_elo, engine_skill, engine_limit, preset_name = _resolve_engine_strength()
    if engine_elo is not None:
        engine_elo = _clamp_elo(engine_elo)
    
    engine = create_engine(preset_name, engine_elo, engine_skill, engine_limit)
    try:
        engine.start()
        print(" Đã kết nối thành công với Engine!\n")
        strength_desc = _format_engine_strength(engine_elo, engine_skill, engine_limit, preset_name)
        print(
            " Engine đang dùng: "
            f"{ENGINE_PATH} | Threads={ENGINE_THREADS} | Hash={ENGINE_HASH_MB}MB | "
            f"Think={THINK_TIME_MS}ms | Strength={strength_desc}"
        )
    except FileNotFoundError:
        print(" LỖI: Không tìm thấy file pikafish.exe.")
        os._exit(1)

    print(" Đang tải mô hình Mắt Thần (YOLO)...")
    model = YOLO(MODEL_PATH)

    print("🎥 Đang kết nối Camera...")
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        print(f" KHÔNG MỞ ĐƯỢC CAMERA SỐ {CAMERA_INDEX}!")
        os._exit(1)

    setup_control_panel()

    print("\n" + "=" * 60)
    print("  HỆ THỐNG ROBOT CỜ TƯỚNG TỰ ĐỘNG  ")
    print(" - Nhấn phím H để chọn 4 góc bàn cờ và lưu Homography (camera nghiêng -> top-down).")
    print(" - Nhấn phím SPACE khi bàn trống để lưu mốc 90 điểm chuẩn.")
    print(" - Chon muc choi truoc tran: 1=De, 2=TB, 3=Kho, E=Elo, Z/X=-/+ Elo, U/0=Max.")
    print(" - Chỉ nhấn phím A khi người chơi đã đi xong để máy chụp và tính nước robot.")
    print("=" * 60 + "\n")

    awaiting_opponent_move = False
    expected_fen_after_robot_move = None
    surrender_pending = False
    game_over_pending = False
    game_over_start_time = None
    game_over_last_sec = None
    game_over_winner_msg = ""
    game_over_show_new_game = False

    homography_matrix, homography_meta = load_homography(HOMOGRAPHY_JSON_PATH)
    if homography_matrix is not None:
        print(
            f" Đã nạp Homography từ {HOMOGRAPHY_JSON_PATH} "
            f"({homography_meta.get('warp_width', HOMOGRAPHY_WARP_WIDTH)}x{homography_meta.get('warp_height', HOMOGRAPHY_WARP_HEIGHT)})."
        )
    else:
        print(" Chưa có Homography. Hãy bấm phím H để hiệu chuẩn góc nghiêng camera.")

    reference_points = load_reference_grid(REFERENCE_GRID_JSON_PATH)
    if reference_points:
        print(f" Đã nạp mốc chuẩn: {len(reference_points)} điểm từ {REFERENCE_GRID_JSON_PATH}")
    else:
        print(" Chưa có mốc chuẩn. Hãy bấm phím SPACE khi bàn trống để lưu tọa độ chuẩn.")

    try:
        game_started = False
        lcd_initial_sent = False
        while True:
            ret, frame_raw = cap.read()
            if not ret:
                break

            h, w = frame_raw.shape[:2]
            size = min(h, w)
            x = (w - size) // 2
            y = (h - size) // 2
            frame_square = cv2.resize(frame_raw[y:y + size, x:x + size], (FRAME_SQUARE_SIZE, FRAME_SQUARE_SIZE))

            control = read_control_values()
            frame = cv2.resize(frame_square, (FRAME_OUTPUT_SIZE, FRAME_OUTPUT_SIZE))

            frame_for_logic = frame
            if homography_matrix is not None:
                frame_for_logic = warp_frame_with_homography(
                    frame,
                    homography_matrix,
                    HOMOGRAPHY_WARP_WIDTH,
                    HOMOGRAPHY_WARP_HEIGHT,
                )

            cv2.imshow(LIVE_CAMERA_WINDOW_NAME, frame_for_logic)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break

            if game_over_pending:
                if game_over_start_time is None:
                    game_over_start_time = time.time()
                    game_over_last_sec = None
                now = time.time()
                elapsed = now - game_over_start_time
                remaining = max(0, 10 - int(elapsed))
                if not game_over_show_new_game:
                    if remaining != game_over_last_sec:
                        send_lcd_message(f"{game_over_winner_msg}|Tran moi ", force=True)
                        game_over_last_sec = remaining
                    if elapsed >= 10:
                        game_over_show_new_game = True
                        send_lcd_message("Tran moi", force=True)

                if key in (ord("a"), ord("A")):
                    game_started = False
                    awaiting_opponent_move = False
                    expected_fen_after_robot_move = None
                    surrender_pending = False
                    game_over_pending = False
                    game_over_show_new_game = False
                    game_over_last_sec = None
                    game_over_winner_msg = ""
                    lcd_initial_sent = False
                    lcd_locked = False
                    last_lcd_message = None
                    strength_label = _short_strength_label(engine_elo, engine_skill, engine_limit, preset_name)
                    send_lcd_message(f"Muc: {strength_label}|A:Ban B:Robot")
                    lcd_initial_sent = True
                continue

            if key == ord("h"):
                h_matrix_new, corners = calibrate_homography_from_frame(frame)
                if h_matrix_new is None:
                    print(" Đã hủy hiệu chuẩn Homography.")
                    continue

                try:
                    save_homography(
                        h_matrix_new,
                        corners,
                        HOMOGRAPHY_JSON_PATH,
                        HOMOGRAPHY_WARP_WIDTH,
                        HOMOGRAPHY_WARP_HEIGHT,
                    )
                    homography_matrix = h_matrix_new
                    print(f" Đã lưu Homography vào {HOMOGRAPHY_JSON_PATH}.")
                    print(" Từ bây giờ ảnh live sẽ được warp về top-down trước khi nhận diện.")
                except Exception as exc:
                    print(f" Lỗi lưu Homography: {exc}")
                continue

            if surrender_pending:
                if key in (ord("b"), ord("B")):
                    print(" NGUOI CHOI DAU HANG. TRAN DAU KET THUC.")
                    winner_msg = "Robot thang"
                    game_over_pending = True
                    game_over_start_time = None
                    game_over_last_sec = None
                    game_over_winner_msg = winner_msg
                    game_over_show_new_game = False
                    lcd_locked = True
                    send_lcd_message(f"{winner_msg}|Tran moi ", force=True)
                    game_started = False
                    awaiting_opponent_move = False
                    expected_fen_after_robot_move = None
                    surrender_pending = False
                    lcd_initial_sent = False
                elif key in (ord("a"), ord("A")):
                    surrender_pending = False
                    send_lcd_message("Luot nguoi choi" if awaiting_opponent_move else "Luot Robot")
                continue

            if not game_started:
                strength_changed = False

                if key == ord("1"):
                    engine_elo = _clamp_elo(ENGINE_ELO_PRESET_EASY)
                    engine_skill = None
                    engine_limit = True
                    preset_name = "easy"
                    strength_changed = True
                elif key == ord("2"):
                    engine_elo = _clamp_elo(ENGINE_ELO_PRESET_MEDIUM)
                    engine_skill = None
                    engine_limit = True
                    preset_name = "medium"
                    strength_changed = True
                elif key == ord("3"):
                    engine_elo = _clamp_elo(ENGINE_ELO_PRESET_HARD)
                    engine_skill = None
                    engine_limit = True
                    preset_name = "hard"
                    strength_changed = True
                elif key in (ord("u"), ord("U"), ord("0")):
                    engine_elo = None
                    engine_skill = None
                    engine_limit = False
                    preset_name = None
                    strength_changed = True
                elif key in (ord("e"), ord("E")):
                    if engine_elo is None:
                        engine_elo = _clamp_elo(ENGINE_ELO_PRESET_MEDIUM)
                    engine_skill = None
                    engine_limit = True
                    preset_name = None
                    strength_changed = True
                elif key in (ord("z"), ord("Z")):
                    if engine_elo is None:
                        engine_elo = _clamp_elo(ENGINE_ELO_PRESET_MEDIUM)
                    engine_elo = _clamp_elo(engine_elo - ELO_STEP)
                    engine_skill = None
                    engine_limit = True
                    preset_name = None
                    strength_changed = True
                elif key in (ord("x"), ord("X")):
                    if engine_elo is None:
                        engine_elo = _clamp_elo(ENGINE_ELO_PRESET_MEDIUM)
                    engine_elo = _clamp_elo(engine_elo + ELO_STEP)
                    engine_skill = None
                    engine_limit = True
                    preset_name = None
                    strength_changed = True

                if strength_changed:
                    engine.stop()
                    engine = create_engine(preset_name, engine_elo, engine_skill, engine_limit)
                    engine.start()
                    strength_desc = _format_engine_strength(engine_elo, engine_skill, engine_limit, preset_name)
                    print(f" Cap do choi: {strength_desc}")

                if ENABLE_ARDUINO_SERIAL:
                    strength_label = _short_strength_label(engine_elo, engine_skill, engine_limit, preset_name)
                    send_lcd_message(f"Muc: {strength_label}|A:Ban B:Robot")
                    lcd_initial_sent = True

                if key in (ord("a"), ord("A"), ord("b"), ord("B")):
                    game_started = True
                    awaiting_opponent_move = (key == ord("a") or key == ord("A"))
                    surrender_pending = False
                    send_lcd_message("Luot nguoi choi" if awaiting_opponent_move else "Luot Robot")
                continue

            if key in (ord("b"), ord("B")):
                surrender_pending = True
                send_lcd_message("Ban dau hang?|B:Co A:Khong")
                continue

            if key not in (ord("a"), ord(" ")):
                continue

            is_calibration_capture = key == ord(" ")

            annotated_frame = frame_for_logic.copy()
            yolo_pieces, pieces_list = get_piece_points(model, frame_for_logic, control["show_text"], annotated_frame)

            current_points = detect_grid_points(
                frame_for_logic,
                pieces_list,
                control["length_val"],
                control["thresh_val"],
                control["min_thick"],
                control["max_thick"],
                control["shadow_buf"],
                shadow_radius_scale=SHADOW_RADIUS_SCALE,
                shadow_radius_buffer_weight=SHADOW_RADIUS_BUFFER_WEIGHT,
                shadow_radius_min_px=SHADOW_RADIUS_MIN_PX,
                grid_neighbor_tolerance_px=GRID_NEIGHBOR_TOLERANCE_PX,
                grid_neighbor_min_same_row=GRID_NEIGHBOR_MIN_SAME_ROW,
                grid_neighbor_min_same_col=GRID_NEIGHBOR_MIN_SAME_COL,
                grid_axis_min_neighbors=GRID_AXIS_MIN_NEIGHBORS,
                grid_boundary_tolerance_px=GRID_BOUNDARY_TOLERANCE_PX,
            )

            mapped_points = merge_with_reference(
                current_points,
                reference_points,
                pieces_list,
                yolo_pieces,
                piece_center_override_max_dist_px=PIECE_CENTER_OVERRIDE_MAX_DIST_PX,
                piece_occlusion_bbox_margin_px=PIECE_OCCLUSION_BBOX_MARGIN_PX,
            )

            for pt in mapped_points:
                source = pt.get("point_source", "detected")
                color = (0, 255, 255)
                if source == "piece_center":
                    color = (0, 165, 255)
                elif source == "reference":
                    color = (255, 200, 0)

                cv2.circle(annotated_frame, (pt["px"], pt["py"]), 3, color, -1)
                if control["show_text"] == 1 and "rob_x" in pt and "rob_y" in pt:
                    cv2.putText(
                        annotated_frame,
                        f"{pt['label']}[{int(pt['rob_x'])},{int(pt['rob_y'])}]",
                        (pt["px"] - 35, pt["py"] + 18),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.35,
                        color,
                        1,
                    )
                if pt["label"] == "A1":
                    cv2.circle(annotated_frame, (pt["px"], pt["py"]), 8, (255, 0, 0), -1)

            if is_calibration_capture:
                if len(current_points) < 90:
                    print(f" Lỗi: chỉ phát hiện {len(current_points)} điểm. Hãy để bàn trống rõ hơn rồi bấm SPACE lại.")
                    cv2.imshow(SNAPSHOT_WINDOW_NAME, annotated_frame)
                    continue

                save_reference_grid(current_points, REFERENCE_GRID_JSON_PATH, REFERENCE_GRID_CSV_PATH)
                reference_points = load_reference_grid(REFERENCE_GRID_JSON_PATH)
                cv2.imshow(SNAPSHOT_WINDOW_NAME, annotated_frame)
                continue

            cv2.imshow(SNAPSHOT_WINDOW_NAME, annotated_frame)

            if not mapped_points:
                print(" Lỗi: Không bắt được lưới bàn cờ. Vui lòng kiểm tra ánh sáng!")
                continue

            current_fen, grid_to_piece, grid_to_center_px = generate_fen_and_mapping(
                mapped_points,
                yolo_pieces,
                FEN_MAP,
                ROBOT_SIDE,
                piece_to_grid_max_dist_px=PIECE_TO_GRID_MAX_DIST_PX,
            )
            save_grid_csv(LIVE_GRID_CSV_PATH, mapped_points, grid_to_piece)
            print(f" MÃ FEN HIỆN TẠI TỪ CAMERA:\n ---> {current_fen} <---")

            if awaiting_opponent_move:
                if expected_fen_after_robot_move is None:
                    # First human move has no baseline to validate against.
                    awaiting_opponent_move = False
                    send_lcd_message("Luot Robot")
                else:
                    if _same_board(current_fen, expected_fen_after_robot_move):
                        print(" Chưa thấy đối thủ đi. Hãy đi quân xong rồi bấm A.")
                        send_lcd_message("Ban chua di")
                        continue

                    opponent_side = "w" if ROBOT_SIDE == "b" else "b"
                    is_valid_move, invalid_reason, move_label = validate_opponent_transition(
                        expected_fen_after_robot_move,
                        current_fen,
                        opponent_side,
                    )
                    if not is_valid_move:
                        print(" NƯỚC ĐI KHÔNG HỢP LỆ. Vui lòng đi lại theo đúng luật cờ tướng.")
                        print(f" Chi tiết: {invalid_reason}")
                        send_lcd_message("Nuoc di sai")
                        continue

                    print(f" NƯỚC ĐI HỢP LỆ: {move_label}")
                    awaiting_opponent_move = False
                    expected_fen_after_robot_move = None
                    send_lcd_message("Luot Robot")

            # Pump OpenCV events while waiting for engine output to avoid Windows "Not Responding".
            best_move, game_over_msg = engine.get_best_move(
                current_fen,
                THINK_TIME_MS,
                keep_alive_cb=lambda: cv2.waitKey(1),
            )

            if best_move:
                sent_ok, sent_msg = build_and_send_robot_command(
                    current_fen,
                    best_move,
                    grid_to_piece,
                    mapped_points,
                    grid_to_center_px,
                )
                if not sent_ok:
                    print(f" {sent_msg}")
                else:
                    awaiting_opponent_move = True
                    expected_fen_after_robot_move = apply_ucci_move_to_fen_board(
                        current_fen,
                        best_move,
                        ROBOT_SIDE,
                    )

                winner_msg = get_winner_lcd_message(best_move, game_over_msg)
                if winner_msg:
                    game_over_pending = True
                    game_over_start_time = None
                    game_over_last_sec = None
                    game_over_winner_msg = winner_msg
                    game_over_show_new_game = False
                    lcd_locked = True
                    send_lcd_message(f"{winner_msg}|Tran moi ", force=True)
                    awaiting_opponent_move = False
                    expected_fen_after_robot_move = None
                elif sent_ok:
                    send_lcd_message("Luot nguoi choi")

                if game_over_msg:
                    print(f"\n {game_over_msg}\n")
            else:
                print(f"\n {game_over_msg}\n")
                winner_msg = get_winner_lcd_message(best_move, game_over_msg)
                if winner_msg:
                    game_over_pending = True
                    game_over_start_time = None
                    game_over_last_sec = None
                    game_over_winner_msg = winner_msg
                    game_over_show_new_game = False
                    lcd_locked = True
                    send_lcd_message(f"{winner_msg}|Tran moi ", force=True)
                    awaiting_opponent_move = False
                    expected_fen_after_robot_move = None

    finally:
        cap.release()
        cv2.destroyAllWindows()
        engine.stop()


if __name__ == "__main__":
    main()
