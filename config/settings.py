"""Centralized runtime, vision, engine, and hardware configuration for CCR3."""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = PROJECT_ROOT / "software" / "vision" / "models"
CALIBRATION_DIR = PROJECT_ROOT / "config" / "calibration"


def _load_dotenv(dotenv_path):
    """Populate os.environ from a local .env file without overriding explicit env vars."""
    if not dotenv_path.is_file():
        return
    for raw_line in dotenv_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if key:
            os.environ.setdefault(key, value)


_load_dotenv(PROJECT_ROOT / ".env")


def _get_str(name, default):
    return os.getenv(name, default)


def _get_int(name, default):
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_float(name, default):
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _get_bool(name, default):
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _resolve_path(raw_value, *preferred_dirs):
    """Resolve relative asset paths against project root and structured subdirs."""
    candidate = Path(raw_value)
    if candidate.is_absolute():
        return str(candidate)

    root_candidate = PROJECT_ROOT / candidate
    if root_candidate.exists():
        return str(root_candidate)

    for directory in preferred_dirs:
        nested = Path(directory) / candidate
        if nested.exists():
            return str(nested)
        by_name = Path(directory) / candidate.name
        if by_name.exists():
            return str(by_name)

    if preferred_dirs and len(candidate.parts) == 1:
        return str(Path(preferred_dirs[0]) / candidate.name)
    return str(root_candidate)


# Core runtime
MODEL_PATH = _resolve_path(
    _get_str("MODEL_PATH", "software/vision/models/best_val_loss.pt"),
    MODELS_DIR,
)
CONF_THRESHOLD = _get_float("CONF_THRESHOLD", 0.5)
CAMERA_INDEX = _get_int("CAMERA_INDEX", 1)
THINK_TIME_MS = _get_int("THINK_TIME_MS", 100)
ENGINE_THREADS = _get_int("ENGINE_THREADS", 4)
ENGINE_HASH_MB = _get_int("ENGINE_HASH_MB", 256)

ENGINE_PATH = _resolve_path(_get_str("ENGINE_PATH", "pikafish.exe"), PROJECT_ROOT)
ELEEYE_ENGINE_PATH = _resolve_path(_get_str("ELEEYE_ENGINE_PATH", "eleeye.exe"), PROJECT_ROOT)
WUKONG_UCI_PATH = _resolve_path(
    _get_str("WUKONG_UCI_PATH", "wukong-xiangqi-main/wukong-xiangqi-main/src/engine/uci.js"),
    PROJECT_ROOT,
)
ENGINE_DIFFICULTY = _get_str("ENGINE_DIFFICULTY", "")
ENGINE_ELO = _get_int("ENGINE_ELO", 0)
ENGINE_SKILL_LEVEL = _get_int("ENGINE_SKILL_LEVEL", -1)
ENGINE_LIMIT_STRENGTH = _get_bool("ENGINE_LIMIT_STRENGTH", False)
ENGINE_ELO_PRESET_EASY = _get_int("ENGINE_ELO_PRESET_EASY", 900)
ENGINE_ELO_PRESET_MEDIUM = _get_int("ENGINE_ELO_PRESET_MEDIUM", 1400)
ENGINE_ELO_PRESET_HARD = _get_int("ENGINE_ELO_PRESET_HARD", 1900)

# Calibration & command file paths
ROBOT_COMMAND_PATH = _resolve_path(
    _get_str("ROBOT_COMMAND_PATH", "config/calibration/robot_command.json"),
    CALIBRATION_DIR,
)
REFERENCE_GRID_JSON_PATH = _resolve_path(
    _get_str("REFERENCE_GRID_JSON_PATH", "config/calibration/board_reference_points.json"),
    CALIBRATION_DIR,
)
REFERENCE_GRID_CSV_PATH = _resolve_path(
    _get_str("REFERENCE_GRID_CSV_PATH", "config/calibration/board_reference_points.csv"),
    CALIBRATION_DIR,
)
LIVE_GRID_CSV_PATH = _resolve_path(
    _get_str("LIVE_GRID_CSV_PATH", "config/calibration/grid_coordinates.csv"),
    CALIBRATION_DIR,
)
HOMOGRAPHY_JSON_PATH = _resolve_path(
    _get_str("HOMOGRAPHY_JSON_PATH", "config/calibration/board_homography.json"),
    CALIBRATION_DIR,
)

# Serial communication
ENABLE_ARDUINO_SERIAL = _get_bool("ENABLE_ARDUINO_SERIAL", True)
ARDUINO_PORT = _get_str("ARDUINO_PORT", "COM5")
ARDUINO_BAUDRATE = _get_int("ARDUINO_BAUDRATE", 9600)
ARDUINO_RESPONSE_TIMEOUT_SEC = _get_float("ARDUINO_RESPONSE_TIMEOUT_SEC", 1.0)
SERIAL_OPEN_TIMEOUT_SEC = _get_float("SERIAL_OPEN_TIMEOUT_SEC", 0.2)
SERIAL_WRITE_TIMEOUT_SEC = _get_float("SERIAL_WRITE_TIMEOUT_SEC", 1.0)
SERIAL_BOOT_WAIT_SEC = _get_float("SERIAL_BOOT_WAIT_SEC", 3.0)

# Grid/piece tuning
PIECE_TO_GRID_MAX_DIST_PX = _get_int("PIECE_TO_GRID_MAX_DIST_PX", 30)
GRID_NEIGHBOR_TOLERANCE_PX = _get_int("GRID_NEIGHBOR_TOLERANCE_PX", 15)
GRID_NEIGHBOR_MIN_SAME_ROW = _get_int("GRID_NEIGHBOR_MIN_SAME_ROW", 5)
GRID_NEIGHBOR_MIN_SAME_COL = _get_int("GRID_NEIGHBOR_MIN_SAME_COL", 4)
GRID_AXIS_MIN_NEIGHBORS = _get_int("GRID_AXIS_MIN_NEIGHBORS", 5)
GRID_BOUNDARY_TOLERANCE_PX = _get_int("GRID_BOUNDARY_TOLERANCE_PX", 10)
PIECE_CENTER_OVERRIDE_MAX_DIST_PX = _get_int("PIECE_CENTER_OVERRIDE_MAX_DIST_PX", 24)
PIECE_OCCLUSION_BBOX_MARGIN_PX = _get_int("PIECE_OCCLUSION_BBOX_MARGIN_PX", 4)

SHADOW_RADIUS_SCALE = _get_float("SHADOW_RADIUS_SCALE", 0.55)
SHADOW_RADIUS_BUFFER_WEIGHT = _get_float("SHADOW_RADIUS_BUFFER_WEIGHT", 0.5)
SHADOW_RADIUS_MIN_PX = _get_int("SHADOW_RADIUS_MIN_PX", 6)

# Vision internals
GRID_SCALE_MIN = _get_int("GRID_SCALE_MIN", 5)
GRID_SCALE_BASE = _get_int("GRID_SCALE_BASE", 120)
GRID_MASK_DILATE_KERNEL = _get_int("GRID_MASK_DILATE_KERNEL", 3)
GRID_MASK_DILATE_ITERATIONS = _get_int("GRID_MASK_DILATE_ITERATIONS", 5)
GRID_MIN_FINAL_POINTS = _get_int("GRID_MIN_FINAL_POINTS", 10)
GRID_RIVER_TOP_RATIO = _get_float("GRID_RIVER_TOP_RATIO", 4.2)
GRID_RIVER_BOTTOM_RATIO = _get_float("GRID_RIVER_BOTTOM_RATIO", 4.8)
GRID_MAX_COL_INDEX = _get_int("GRID_MAX_COL_INDEX", 8)
GRID_MAX_ROW_INDEX = _get_int("GRID_MAX_ROW_INDEX", 9)
PIECE_OCCLUSION_RADIUS_MARGIN_RATIO = _get_float("PIECE_OCCLUSION_RADIUS_MARGIN_RATIO", 0.15)
PIECE_CENTER_FALLBACK_DIST_PX = _get_int("PIECE_CENTER_FALLBACK_DIST_PX", 36)

# Board conversion in vision
ROW_LABELS = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"]
BOARD_FLIP_X = _get_bool("BOARD_FLIP_X", False)
BOARD_FLIP_Y = _get_bool("BOARD_FLIP_Y", True)
REAL_WIDTH_A1_A9 = _get_float("REAL_WIDTH_A1_A9", 238)
REAL_HEIGHT_A1_J1 = _get_float("REAL_HEIGHT_A1_J1", 240)
ROBOT_INVERT_Y = _get_bool("ROBOT_INVERT_Y", False)
OFFSET_X = _get_float("OFFSET_X", 119)
OFFSET_Y = _get_float("OFFSET_Y", 200)

# Robot/chess domain
CAPTURE_BIN_POINT = {
    "label": _get_str("CAPTURE_BIN_LABEL", "CAPTURE_BIN"),
    "x_mm": _get_float("CAPTURE_BIN_X_MM", 180.0),
    "y_mm": _get_float("CAPTURE_BIN_Y_MM", 320.0),
}

ROBOT_SIDE = _get_str("ROBOT_SIDE", "b")  # "b" for black, "w" for red

# UI / frame geometry
CONTROL_PANEL_WINDOW_NAME = _get_str("CONTROL_PANEL_WINDOW_NAME", "Control Panel")
LIVE_CAMERA_WINDOW_NAME = _get_str("LIVE_CAMERA_WINDOW_NAME", "LIVE CAMERA - Nhan SPACE de luu ban trong, A de tinh nuoc")
SNAPSHOT_WINDOW_NAME = _get_str("SNAPSHOT_WINDOW_NAME", "KẾT QUẢ QUÉT AI (SNAPSHOT)")

CONTROL_PANEL_WIDTH = _get_int("CONTROL_PANEL_WIDTH", 450)
CONTROL_PANEL_HEIGHT = _get_int("CONTROL_PANEL_HEIGHT", 450)

LINE_LENGTH_DEFAULT = _get_int("LINE_LENGTH_DEFAULT", 100)
LINE_LENGTH_MAX = _get_int("LINE_LENGTH_MAX", 100)
THRESHOLD_DEFAULT = _get_int("THRESHOLD_DEFAULT", 97)
THRESHOLD_MAX = _get_int("THRESHOLD_MAX", 255)
MIN_THICKNESS_DEFAULT = _get_int("MIN_THICKNESS_DEFAULT", 1)
MIN_THICKNESS_MAX = _get_int("MIN_THICKNESS_MAX", 20)
MAX_THICKNESS_DEFAULT = _get_int("MAX_THICKNESS_DEFAULT", 20)
MAX_THICKNESS_MAX = _get_int("MAX_THICKNESS_MAX", 50)
SHADOW_BUFFER_DEFAULT = _get_int("SHADOW_BUFFER_DEFAULT", 8)
SHADOW_BUFFER_MAX = _get_int("SHADOW_BUFFER_MAX", 30)
SHOW_TEXT_DEFAULT = _get_int("SHOW_TEXT_DEFAULT", 1)
SHOW_TEXT_MAX = _get_int("SHOW_TEXT_MAX", 1)

CROP_LEFT_DEFAULT = _get_int("CROP_LEFT_DEFAULT", 0)
CROP_RIGHT_DEFAULT = _get_int("CROP_RIGHT_DEFAULT", 0)
CROP_TOP_DEFAULT = _get_int("CROP_TOP_DEFAULT", 0)
CROP_BOTTOM_DEFAULT = _get_int("CROP_BOTTOM_DEFAULT", 0)
CROP_TRACKBAR_MAX = _get_int("CROP_TRACKBAR_MAX", 300)

LINE_LENGTH_MIN = _get_int("LINE_LENGTH_MIN", 1)
MAX_THICKNESS_MIN_GAP = _get_int("MAX_THICKNESS_MIN_GAP", 1)

FRAME_SQUARE_SIZE = _get_int("FRAME_SQUARE_SIZE", 640)
FRAME_OUTPUT_SIZE = _get_int("FRAME_OUTPUT_SIZE", 640)
CROP_SUM_LIMIT = _get_int("CROP_SUM_LIMIT", 630)

# Homography (tilted camera -> top-down board)
HOMOGRAPHY_WARP_WIDTH = _get_int("HOMOGRAPHY_WARP_WIDTH", FRAME_OUTPUT_SIZE)
HOMOGRAPHY_WARP_HEIGHT = _get_int("HOMOGRAPHY_WARP_HEIGHT", FRAME_OUTPUT_SIZE)
HOMOGRAPHY_CALIB_WINDOW_NAME = _get_str("HOMOGRAPHY_CALIB_WINDOW_NAME", "HOMOGRAPHY CALIBRATION - Click 4 corners")

FEN_MAP = {
    "r_general": "K", "r_advisor": "A", "r_elephant": "B", "r_horse": "N", "r_chariot": "R", "r_cannon": "C", "r_soldier": "P",
    "b_general": "k", "b_advisor": "a", "b_elephant": "b", "b_horse": "n", "b_chariot": "r", "b_cannon": "c", "b_soldier": "p",
}
