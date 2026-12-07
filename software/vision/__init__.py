"""Computer vision utilities for board grid detection, homography, and piece mapping."""

from .board_vision import (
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
from .camera_capture import open_camera
from .red_cross import detect_red_cross

__all__ = [
    "compute_homography_from_corners",
    "detect_grid_points",
    "detect_red_cross",
    "generate_fen_and_mapping",
    "load_homography",
    "load_reference_grid",
    "merge_with_reference",
    "open_camera",
    "save_grid_csv",
    "save_homography",
    "save_reference_grid",
    "warp_frame_with_homography",
]
