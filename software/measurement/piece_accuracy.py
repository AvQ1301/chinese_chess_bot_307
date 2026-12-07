"""
CCR3 - Chinese Chess Robot
Live game loop with YOLO piece-center positioning error measurement and Excel export.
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

from software.vision.camera_capture import open_camera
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
    sent_ok, sent_msg = send_command_to_arduino(
        {"mode": "lcd", "msg": message},
        ARDUINO_PORT,
        ARDUINO_BAUDRATE,
        ARDUINO_RESPONSE_TIMEOUT_SEC,
    )
    if not sent_ok:
        print(f"CANH BAO LCD [{ARDUINO_PORT}]: {sent_msg}")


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


import argparse
import csv
import json
import math
from datetime import datetime
import numpy as np
import software.control.robot_interface as robot_io


def measurement_options():
    parser = argparse.ArgumentParser(description="Robot + piece position error + Excel")
    parser.add_argument("--camera-index", type=int, default=CAMERA_INDEX,
                        help="Chi so camera Iriun trong OpenCV (thu 0, 1, 2)")
    parser.add_argument("--wait-seconds", type=float, default=30)
    parser.add_argument("--settle-seconds", type=float, default=2)
    parser.add_argument("--done-token", default="")
    parser.add_argument("--done-timeout", type=float, default=120)
    parser.add_argument("--output", default="piece_accuracy_results")
    args=parser.parse_args()
    if min(args.wait_seconds,args.settle_seconds)<0 or args.done_timeout<=0:
        parser.error("Wait must be nonnegative; timeout must be positive")
    return args


class PieceAccuracy:
    """Fixed board reference, YOLO box centers, board mm axes (A1 -> A9/J1)."""
    def __init__(self, options):
        self.options=options
        self.directory=Path(options.output)/datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        self.directory.mkdir(parents=True)
        self.rows=[]
        self.previous_after=""
        self.last_measurement = None
        print(f"Bao cao: {self.directory.resolve()}")

    def image(self,name,frame):
        if not cv2.imwrite(str(self.directory/name),frame):
            raise IOError(f"Khong luu duoc {name}")
        return name

    def capture(self,cap,matrix,meta,response,retry=False):
        opts=self.options
        completed=retry or not opts.done_token or opts.done_token in response.split("Phan hoi: ")[-1].splitlines()
        deadline=time.monotonic()+(0 if retry else (opts.done_timeout if opts.done_token else opts.wait_seconds))
        buffer=""
        while time.monotonic()<deadline:
            if opts.done_token and completed: break
            cap.read()
            cv2.waitKey(1)
            if opts.done_token:
                ser=robot_io._global_ser
                if ser is None: raise RuntimeError("Khong co serial de cho hoan tat")
                if ser.in_waiting:
                    buffer+=ser.read(ser.in_waiting).decode("ascii",errors="ignore")
                    lines=buffer.split("\n")
                    buffer=lines.pop()
                    completed=any(line.strip()==opts.done_token for line in lines)
        if not completed: raise RuntimeError("Timeout: chua nhan tin hieu robot hoan tat")
        deadline=time.monotonic()+opts.settle_seconds
        while time.monotonic()<deadline:
            cap.read()
            cv2.waitKey(1)
        ok,raw=cap.read()
        if not ok: raise RuntimeError("Khong doc duoc camera sau robot")
        h,w=raw.shape[:2]
        size=min(h,w)
        x,y=(w-size)//2,(h-size)//2
        frame=cv2.resize(raw[y:y+size,x:x+size],(FRAME_SQUARE_SIZE,FRAME_SQUARE_SIZE))
        frame=cv2.resize(frame,(FRAME_OUTPUT_SIZE,FRAME_OUTPUT_SIZE))
        if matrix is not None:
            frame=warp_frame_with_homography(frame,matrix,meta.get("warp_width",HOMOGRAPHY_WARP_WIDTH),meta.get("warp_height",HOMOGRAPHY_WARP_HEIGHT))
        return frame

    def record(self,before,cap,model,move,names,centers,reference,matrix,meta,sent_ok,response,retry=False):
        if not retry:
            self.last_measurement = (before.copy(), move, dict(names), dict(centers),
                [dict(p) for p in reference or []], matrix.copy() if matrix is not None else None,
                dict(meta or {}), sent_ok, response)
        number=len(self.rows) if retry else len(self.rows)+1
        previous_row = self.rows[-1] if retry else None
        prefix=f"{number:04d}"
        source,target=ucci_to_grid_label(move[:2]),ucci_to_grid_label(move[2:4])
        row=dict(move_no=number,timestamp=datetime.now().isoformat(timespec="milliseconds"),move=move,
            source=source,target=target,piece=names.get(source,""),status="unmeasured",region="",
            before_image=self.image(prefix+"_before.png",before),after_image="",previous_after_image=self.previous_after,
            message=response,completion_method="serial_token" if self.options.done_token else "timed_wait")
        if retry:
            row["timestamp"] = previous_row["timestamp"]
            row["previous_after_image"] = previous_row.get("previous_after_image", "")
        row["retry_count"] = previous_row.get("retry_count", 0)+1 if retry else 0
        if response.startswith("manual_after_unconfirmed_write | "):
            row["completion_method"] = "manual_after_unconfirmed_write"
        started=None
        try:
            if not sent_ok or not ENABLE_ARDUINO_SERIAL:
                raise RuntimeError(f"Chua gui lenh thanh cong hoac serial dang tat: {response}")
            after=self.capture(cap,matrix,meta or {},response,retry=retry)
            row["captured_at"]=datetime.now().isoformat(timespec="milliseconds")
            started=time.perf_counter()
            row["after_image"]=self.image(prefix+"_after.png",after)
            self.previous_after=row["after_image"]
            points={p["label"]:p for p in reference or []}
            if not all(k in points for k in ("A1","A9","J1",target)): raise RuntimeError("Chua co luoi chuan: de ban trong roi nhan G")
            xy=lambda label:np.array([points[label]["px"],points[label]["py"]],dtype=float)
            origin=xy("A1")
            basis=np.column_stack((xy("A9")-origin,xy("J1")-origin))
            if abs(np.linalg.det(basis))<1e-6: raise RuntimeError("Luoi chuan suy bien")
            to_mm=np.diag([REAL_WIDTH_A1_A9,REAL_HEIGHT_A1_J1])@np.linalg.inv(basis)
            expected=xy(target)
            uv=np.linalg.solve(basis,expected-origin)
            row["region"]="center" if .25<=uv[0]<=.75 and .25<=uv[1]<=.75 else "outer"
            candidates=[]
            for box in model.predict(source=after,conf=CONF_THRESHOLD,verbose=False)[0].boxes:
                if model.names[int(box.cls[0])]!=names.get(source): continue
                x1,y1,x2,y2=map(float,box.xyxy[0].cpu().numpy())
                center=np.array([(x1+x2)/2,(y1+y2)/2])
                nearest=min(points,key=lambda k:np.linalg.norm(xy(k)-center))
                if nearest==target and np.linalg.norm(center-expected)<=PIECE_TO_GRID_MAX_DIST_PX: candidates.append(center)
            if len(candidates)!=1: raise RuntimeError(f"Nhan dien dich khong ro: {len(candidates)} tam quan")
            measured=candidates[0]
            delta=measured-expected
            mm=to_mm@delta
            target_mm=to_mm@(expected-origin)
            actual_mm=to_mm@(measured-origin)
            row.update(status="ok",target_x_px=float(expected[0]),target_y_px=float(expected[1]),after_x_px=float(measured[0]),after_y_px=float(measured[1]),
                target_x_mm=float(target_mm[0]),target_y_mm=float(target_mm[1]),after_x_mm=float(actual_mm[0]),after_y_mm=float(actual_mm[1]),
                dx_px=float(delta[0]),dy_px=float(delta[1]),dx_mm=float(mm[0]),dy_mm=float(mm[1]),error_mm=float(np.linalg.norm(mm)))
            if source in centers:
                start=np.array(centers[source],dtype=float)
                movement=to_mm@(measured-start)
                planned=float(np.linalg.norm(to_mm@(expected-start)))
                row.update(before_x_px=float(start[0]),before_y_px=float(start[1]),movement_dx_mm=float(movement[0]),movement_dy_mm=float(movement[1]),
                    planned_distance_mm=planned,error_percent=row["error_mm"]/planned*100 if planned>1e-9 else None)
            row["calculation_ms"]=(time.perf_counter()-started)*1000
            row["measured_at"]=datetime.now().isoformat(timespec="milliseconds")
            annotated=after.copy()
            a=tuple(np.round(expected).astype(int))
            b=tuple(np.round(measured).astype(int))
            cv2.circle(annotated,a,7,(0,255,0),2)
            cv2.circle(annotated,b,5,(0,0,255),2)
            cv2.arrowedLine(annotated,a,b,(0,255,255),2)
            row["annotated_image"]=self.image(prefix+"_annotated.png",annotated)
            h,w=after.shape[:2]
            radius=max(45,int(np.linalg.norm(delta))+20)
            left,top=max(0,a[0]-radius),max(0,a[1]-radius)
            crop=after[top:min(h,a[1]+radius),left:min(w,a[0]+radius)]
            zoom=cv2.resize(crop,None,fx=4,fy=4,interpolation=cv2.INTER_CUBIC)
            za=tuple(np.round((expected-[left,top])*4).astype(int))
            zb=tuple(np.round((measured-[left,top])*4).astype(int))
            cv2.drawMarker(zoom,za,(0,255,0),cv2.MARKER_CROSS,22,2)
            cv2.circle(zoom,zb,10,(0,0,255),2)
            cv2.arrowedLine(zoom,za,zb,(0,255,255),2,tipLength=.25)
            width=max(820,zoom.shape[1])
            panel=np.zeros((zoom.shape[0]+260,width,3),dtype=np.uint8)
            panel[260:,:zoom.shape[1]]=zoom
            region="TAM BAN CO" if row["region"]=="center" else "NGOAI TAM BAN CO"
            percent=f"{row['error_percent']:.3f}%" if row.get("error_percent") is not None else "N/A"
            lines=[f"LUOT {number}: {source} -> {target} | {region}",f"SAI LECH: {row['error_mm']:.3f} mm | {percent}",
                f"X: {mm[0]:+.3f} mm   Y: {mm[1]:+.3f} mm",f"Tinh toan: {row['calculation_ms']:.2f} ms | {row['measured_at']}",
                "Green=target | Red=piece | Yellow=offset","Percent = error / planned travel distance x 100"]
            for i,text in enumerate(lines):
                cv2.putText(panel,text,(15,35+i*39),cv2.FONT_HERSHEY_SIMPLEX,.75 if i<3 else .55,(0,255,255) if i==1 else (255,255,255),2)
            row["detail_image"]=self.image(prefix+"_error_detail.png",panel)
            cv2.namedWindow("PIECE POSITION ERROR",cv2.WINDOW_NORMAL)
            cv2.resizeWindow("PIECE POSITION ERROR",width,min(panel.shape[0],900))
            cv2.imshow("PIECE POSITION ERROR",panel)
            cv2.waitKey(1)
            print(f"Sai lech {target}: {row['error_mm']:.3f} mm | {percent} | {region} | {row['calculation_ms']:.2f} ms")
        except Exception as exc:
            row["message"]=str(exc)
            if started is not None and "calculation_ms" not in row: row["calculation_ms"]=(time.perf_counter()-started)*1000
            panel=np.zeros((260,820,3),dtype=np.uint8)
            cv2.putText(panel,f"LUOT {number}: {source} -> {target}: CHUA DO DUOC",(15,50),cv2.FONT_HERSHEY_SIMPLEX,.7,(0,0,255),2)
            cv2.putText(panel,str(exc)[:95],(15,105),cv2.FONT_HERSHEY_SIMPLEX,.5,(255,255,255),1)
            cv2.imshow("PIECE POSITION ERROR",panel)
            cv2.waitKey(1)
            print(f"Khong do duoc {move}: {exc}")
        if retry:
            self.rows[-1] = row
        else:
            self.rows.append(row)
        self.export()

    def retry_last(self, cap, model):
        if self.last_measurement is None or not self.rows:
            print("Chua co nuoc robot de do lai.")
            return
        if self.rows[-1]["status"] == "ok":
            print("Nuoc vua roi da do thanh cong; khong ghi de ket qua.")
            return
        before, move, names, centers, reference, matrix, meta, sent_ok, response = self.last_measurement
        if not sent_ok and response.startswith("Da ghi lenh '"):
            print("DO THU CONG: phim R xac nhan ban da thay robot dat quan xong va dung. Khong gui lai lenh.")
            response = "manual_after_unconfirmed_write | " + response
            sent_ok = True
        if not sent_ok or not ENABLE_ARDUINO_SERIAL:
            print("Nuoc vua roi chua gui robot thanh cong; khong the do lai.")
            return
        print(f"Do lai {move}: giu nguyen ban co, robot phai dung va ra khoi anh. Khong gui lenh robot.")
        self.record(before, cap, model, move, names, centers, reference, matrix, meta, sent_ok, response, retry=True)

    def export(self):
        columns=list(dict.fromkeys(k for row in self.rows for k in row))
        with (self.directory/"measurements.csv").open("w",encoding="utf-8-sig",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=columns)
            writer.writeheader()
            writer.writerows(self.rows)
        summary={}
        for region in ("center","outer","all"):
            errors=[r["error_mm"] for r in self.rows if r["status"]=="ok" and (region=="all" or r["region"]==region)]
            summary[region]=dict(count=len(errors),mean_mm=float(np.mean(errors)) if errors else None,
                rms_mm=float(np.sqrt(np.mean(np.square(errors)))) if errors else None,max_mm=max(errors) if errors else None)
        (self.directory/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
        self.export_excel(summary)

    def export_excel(self,summary):
        from openpyxl import Workbook
        from openpyxl.drawing.image import Image
        from openpyxl.styles import Font,PatternFill
        from openpyxl.utils import get_column_letter
        book=Workbook()
        overview=book.active
        overview.title="Tong hop"
        overview.append(["BAO CAO SAI LECH TAM QUAN CO"])
        overview.append(["Tam: 25-75% chieu rong/cao A1-A9-J1; ngoai tam: phan con lai."])
        overview.append(["Sai lech = tam quan sau dat - giao diem dich chuan. He mm: goc A1, X->A9, Y->J1."])
        overview.append(["Phan tram = sai lech / quang duong du kien x 100. Thieu tam/duong di 0: N/A."])
        overview.append(["Thoi gian tinh: sau chup anh den ket qua YOLO + doi mm; gom luu anh sau, khong gom cho robot/ve anh/Excel."])
        overview.append(["Cap nhat sau moi nuoc, khong do lien tuc. Luot khong do duoc khong tinh la sai so 0."])
        overview.append(["Vung","So luot thanh cong","Trung binh (mm)","RMS (mm)","Lon nhat (mm)","Chua do duoc"])
        labels={"center":"Tam ban co","outer":"Ngoai tam","all":"Toan bo"}
        for region in labels:
            st=summary[region]
            failed=sum(r["status"]!="ok" and (region=="all" or r.get("region")==region) for r in self.rows)
            overview.append([labels[region],st["count"],st["mean_mm"],st["rms_mm"],st["max_mm"],failed])
        overview.append(["Chua xac dinh vung",sum(r["status"]!="ok" and not r.get("region") for r in self.rows)])
        overview.column_dimensions["A"].width=34
        for col in "BCDEF": overview.column_dimensions[col].width=24
        fields=[("move_no","Luot"),("timestamp","Thoi diem lenh"),("captured_at","Thoi diem chup"),("measured_at","Thoi diem co ket qua"),
            ("move","Nuoc di"),("source","Diem gap"),("target","Diem dich"),("piece","Quan co"),("region","Tam / ngoai tam"),("status","Trang thai"),
            ("target_x_px","Dich X (px)"),("target_y_px","Dich Y (px)"),("after_x_px","Tam X (px)"),("after_y_px","Tam Y (px)"),
            ("target_x_mm","Dich X (mm)"),("target_y_mm","Dich Y (mm)"),("after_x_mm","Tam X (mm)"),("after_y_mm","Tam Y (mm)"),
            ("dx_mm","Sai lech X (mm)"),("dy_mm","Sai lech Y (mm)"),("error_mm","Sai lech tong (mm)"),("planned_distance_mm","Quang duong du kien (mm)"),
            ("error_percent","Sai lech (%)"),("calculation_ms","Thoi gian tinh (ms)"),("retry_count","So lan do lai"),("completion_method","Cach cho robot"),("message","Thong tin"),
            ("before_image","Anh truoc"),("after_image","Anh sau"),("detail_image","Anh sai lech")]
        for name,region in (("Tat ca luot",None),("Tam ban co","center"),("Ngoai tam","outer")):
            sheet=book.create_sheet(name)
            sheet.append([title for _,title in fields])
            for row in self.rows:
                if region and row.get("region")!=region: continue
                values=[]
                for key,_ in fields:
                    value=row.get(key)
                    if key=="region": value=labels.get(value,"Chua xac dinh")
                    if key=="status": value="Da do" if value=="ok" else "Chua do duoc"
                    values.append(value)
                sheet.append(values)
                for col,(key,_) in enumerate(fields,1):
                    cell=sheet.cell(sheet.max_row,col)
                    if key.endswith("_image") and row.get(key):
                        cell.hyperlink=row[key]
                        cell.style="Hyperlink"
                    if isinstance(cell.value,float): cell.number_format="0.000"
            sheet.freeze_panes="A2"
            sheet.auto_filter.ref=sheet.dimensions
            for col,(key,_) in enumerate(fields,1): sheet.column_dimensions[get_column_letter(col)].width=45 if key=="message" else 23
        images=book.create_sheet("Anh sai lech")
        images.append(["Xanh: dich chuan | Do: tam quan | Vang: sai lech"])
        images.column_dimensions["A"].width=115
        anchor=3
        for row in self.rows:
            filename=row.get("detail_image")
            if not filename: continue
            images.cell(anchor,1,f"Luot {row['move_no']} - {row['target']} - {labels.get(row['region'])} - {row['error_mm']:.3f} mm")
            picture=Image(str(self.directory/filename))
            scale=min(1,750/picture.width)
            picture.width,picture.height=int(picture.width*scale),int(picture.height*scale)
            images.add_image(picture,f"A{anchor+1}")
            anchor+=math.ceil(picture.height/20)+4
        for sheet in book:
            for cell in sheet[7 if sheet==overview else 1]:
                cell.font=Font(bold=True,color="FFFFFF")
                cell.fill=PatternFill("solid",fgColor="24536B")
        temp=self.directory/"coordinate_errors.tmp.xlsx"
        book.save(temp)
        try:
            temp.replace(self.directory/"coordinate_errors.xlsx")
            print(f"Excel: {(self.directory/'coordinate_errors.xlsx').resolve()}")
        except PermissionError:
            print(f"Excel dang mo. Ban cap nhat: {temp.resolve()}; dong Excel truoc luot tiep theo.")



def detect_centers_only(model, frame, reference, directory):
    """Snapshot centers without changing game state or sending robot commands."""
    directory = Path(directory) / "center_snapshots" / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    directory.mkdir(parents=True)
    annotated = frame.copy()
    points = {p["label"]: p for p in reference or []}
    origin = transform = None
    if all(k in points for k in ("A1", "A9", "J1")):
        xy = lambda k: np.array([points[k]["px"], points[k]["py"]], dtype=float)
        origin = xy("A1")
        basis = np.column_stack((xy("A9")-origin, xy("J1")-origin))
        if abs(np.linalg.det(basis)) > 1e-6:
            transform = np.diag([REAL_WIDTH_A1_A9, REAL_HEIGHT_A1_J1]) @ np.linalg.inv(basis)
    rows = []
    for box in model.predict(source=frame, conf=CONF_THRESHOLD, verbose=False)[0].boxes:
        x1,y1,x2,y2 = map(float, box.xyxy[0].cpu().numpy())
        center = np.array([(x1+x2)/2, (y1+y2)/2])
        name = model.names[int(box.cls[0])]
        label = ""
        if points:
            nearest = min(points, key=lambda k: math.hypot(points[k]["px"]-center[0], points[k]["py"]-center[1]))
            if math.hypot(points[nearest]["px"]-center[0], points[nearest]["py"]-center[1]) <= PIECE_TO_GRID_MAX_DIST_PX:
                label = nearest
        row = dict(piece=name, label=label, center_x_px=float(center[0]), center_y_px=float(center[1]),
                   board_x_mm=None, board_y_mm=None, confidence=float(box.conf[0]))
        if transform is not None:
            mm = transform @ (center-origin)
            row.update(board_x_mm=float(mm[0]), board_y_mm=float(mm[1]))
        rows.append(row)
        pixel = tuple(np.round(center).astype(int))
        cv2.drawMarker(annotated, pixel, (0,0,255), cv2.MARKER_CROSS, 18, 2)
        text = f"{label or '?'} {name} ({center[0]:.1f},{center[1]:.1f})px"
        cv2.putText(annotated, text, (max(0,pixel[0]-65), max(15,pixel[1]-12)), cv2.FONT_HERSHEY_SIMPLEX, .4, (0,255,255), 1)
        print(f"Tam {name} [{label or 'chua gan o'}]: {center[0]:.2f}, {center[1]:.2f} px" +
              (f" | {row['board_x_mm']:.2f}, {row['board_y_mm']:.2f} mm (goc A1)" if transform is not None else " | Chua co luoi chuan de doi mm"))
    fields = ["piece", "label", "center_x_px", "center_y_px", "board_x_mm", "board_y_mm", "confidence"]
    with (directory / "piece_centers.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    for filename, image in (("snapshot.png", frame), ("centers.png", annotated)):
        if not cv2.imwrite(str(directory / filename), image):
            raise IOError(f"Khong luu duoc {filename}")
    cv2.imshow("DETECT PIECE CENTERS - D", annotated)
    print(f"Da detect {len(rows)} tam quan, chua gui lenh robot. Ket qua: {directory.resolve()}")
    return rows


def main():
    global last_lcd_message, lcd_locked
    options = measurement_options()
    accuracy = PieceAccuracy(options)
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
    try:
        cap = open_camera(options.camera_index)
    except RuntimeError as exc:
        print(f"LOI CAMERA: {exc}")
        engine.stop()
        return

    setup_control_panel()
    print("SETUP: H = 4 goc; G/SPACE = luu luoi; D = detect tam; R = do lai nuoc vua roi, khong chay robot; A = chup va chay.")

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
                print("LOI CAMERA: Mat khung hinh. Kiem tra ket noi Iriun PC/dien thoai.")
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

            if key in (ord("r"), ord("R")):
                accuracy.retry_last(cap, model)
                continue

            if key in (ord("d"), ord("D")):
                detect_centers_only(model, frame_for_logic, reference_points, accuracy.directory)
                continue

            # Setup shortcut: no robot move, available before starting a game.
            if key in (ord("g"), ord("G"), ord(" ")):
                annotated_frame = frame_for_logic.copy()
                yolo_pieces, pieces_list = get_piece_points(model, frame_for_logic, control["show_text"], annotated_frame)
                if yolo_pieces:
                    print("Lay het quan co khoi ban roi nhan G de luu luoi chuan.")
                    continue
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
                labels = {p.get("label") for p in current_points}
                expected_labels = {f"{row}{col}" for row in "ABCDEFGHIJ" for col in range(1,10)}
                if len(current_points) != 90 or labels != expected_labels:
                    print(f"Chua luu: nhan duoc {len(current_points)}/90 diem. Chinh camera/anh sang roi G lai.")
                    missing = sorted(expected_labels - labels)
                    print("Thieu nhan: " + ", ".join(missing))
                    for point in current_points:
                        position = (int(point["px"]), int(point["py"]))
                        cv2.circle(annotated_frame, position, 4, (0, 255, 0), -1)
                        cv2.putText(annotated_frame, point["label"],
                                    (position[0] + 5, max(12, position[1] - 5)),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 0, 255), 1)
                    cv2.putText(annotated_frame, f"Grid: {len(current_points)}/90 | H: calibrate | G: retry",
                                (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
                    gray = cv2.cvtColor(frame_for_logic, cv2.COLOR_BGR2GRAY)
                    _, binary = cv2.threshold(gray, control["thresh_val"], 255, cv2.THRESH_BINARY_INV)
                    cv2.imshow(SNAPSHOT_WINDOW_NAME, annotated_frame)
                    cv2.imshow("GRID THRESHOLD - white lines on black background", binary)
                    accuracy.image("grid_failed_frame.png", frame_for_logic)
                    accuracy.image("grid_failed_points.png", annotated_frame)
                    accuracy.image("grid_failed_threshold.png", binary)
                    print(f"Anh chan doan: {accuracy.directory.resolve()} / grid_failed_*.png")
                    continue
                save_reference_grid(current_points, REFERENCE_GRID_JSON_PATH, REFERENCE_GRID_CSV_PATH)
                reference_points = load_reference_grid(REFERENCE_GRID_JSON_PATH)
                save_grid_csv(LIVE_GRID_CSV_PATH, current_points, {})
                for point in current_points:
                    cv2.circle(annotated_frame, (int(point["px"]), int(point["py"])), 3, (0,255,0), -1)
                cv2.imshow(SNAPSHOT_WINDOW_NAME, annotated_frame)
                print(f"Da luu 90 diem: {REFERENCE_GRID_JSON_PATH}, {REFERENCE_GRID_CSV_PATH}, {LIVE_GRID_CSV_PATH}")
                continue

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

            if key in (ord("h"), ord("H")):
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
                    homography_meta = {"warp_width": HOMOGRAPHY_WARP_WIDTH, "warp_height": HOMOGRAPHY_WARP_HEIGHT}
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
                    if awaiting_opponent_move:
                        print("Ban di truoc. Di quan xong, nhan A de robot chup va di.")
                        continue
                    print("Robot di truoc: dang chup ban co va tinh nuoc...")
                    key = ord("a")
                else:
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

            if key not in (ord("a"), ord("A"), ord(" ")):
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
                print(f"SERIAL [{ARDUINO_PORT}, {ARDUINO_BAUDRATE} baud] "
                      f"{'OK' if sent_ok else 'FAILED'}: {sent_msg}")
                accuracy.record(frame_for_logic, cap, model, best_move, grid_to_piece,
                                grid_to_center_px, reference_points, homography_matrix,
                                homography_meta, sent_ok, sent_msg)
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
        robot_io.close_serial()
        engine.stop()


if __name__ == "__main__":
    main()
