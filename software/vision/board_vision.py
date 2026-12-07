"""Board perspective calibration, morphological grid extraction, occlusion merging, and FEN export."""

import cv2
import json
import math
import numpy as np
import os
import time
from config import (
	BOARD_FLIP_X,
	BOARD_FLIP_Y,
	ROBOT_INVERT_Y,
	GRID_MASK_DILATE_ITERATIONS,
	GRID_MASK_DILATE_KERNEL,
	GRID_MAX_COL_INDEX,
	GRID_MAX_ROW_INDEX,
	GRID_MIN_FINAL_POINTS,
	GRID_RIVER_BOTTOM_RATIO,
	GRID_RIVER_TOP_RATIO,
	GRID_SCALE_BASE,
	GRID_SCALE_MIN,
	OFFSET_X,
	OFFSET_Y,
	PIECE_CENTER_FALLBACK_DIST_PX,
	PIECE_OCCLUSION_RADIUS_MARGIN_RATIO,
	REAL_HEIGHT_A1_J1,
	REAL_WIDTH_A1_A9,
	ROW_LABELS,
)


def generate_fen_and_mapping(mapped_points, yolo_pieces, fen_map, robot_side, piece_to_grid_max_dist_px=30):
	board = [["" for _ in range(9)] for _ in range(10)]
	grid_to_piece = {}
	grid_to_center_px = {}

	for p in yolo_pieces:
		cx, cy, cls_name = p[0], p[1], p[3]
		cls_key = str(cls_name).strip()
		best_dist = float('inf')
		best_row, best_col = -1, -1
		best_label = ""

		for pt in mapped_points:
			dist = math.sqrt((cx - pt['px']) ** 2 + (cy - pt['py']) ** 2)
			if dist < best_dist:
				best_dist = dist
				try:
					row_idx = ROW_LABELS.index(pt['label'][0])
				except ValueError:
					row_idx = -1
				col_idx = int(pt['label'][1:]) - 1
				best_row = row_idx
				best_col = col_idx
				best_label = pt['label']

		if best_row != -1 and best_col != -1 and best_dist < piece_to_grid_max_dist_px:
			fen_piece = fen_map.get(cls_key, fen_map.get(cls_key.lower(), ""))
			board[best_row][best_col] = fen_piece
			grid_to_piece[best_label] = cls_name
			grid_to_center_px[best_label] = (int(cx), int(cy))

	fen_rows = []
	for row in board:
		empty_count = 0
		row_str = ""
		for cell in row:
			if cell == "":
				empty_count += 1
			else:
				if empty_count > 0:
					row_str += str(empty_count)
					empty_count = 0
				row_str += cell
		if empty_count > 0:
			row_str += str(empty_count)
		fen_rows.append(row_str)

	fen_string = "/".join(fen_rows) + f" {robot_side} - - 0 1"
	return fen_string, grid_to_piece, grid_to_center_px


def save_grid_csv(csv_path, mapped_points, grid_to_piece=None):
	grid_to_piece = grid_to_piece or {}
	with open(csv_path, "w", encoding="utf-8") as f:
		f.write("Label,Row,Col,Robot_X_mm,Robot_Y_mm,Pixel_X,Pixel_Y,Has_Piece,Piece_Name,Point_Source\\n")
		for pt in sorted(mapped_points, key=lambda p: p['label']):
			label = pt['label']
			piece_name = grid_to_piece.get(label, "")
			point_source = pt.get("point_source", "detected")
			f.write(
				f"{label},{label[0]},{label[1:]},{pt.get('rob_x', 0)},{pt.get('rob_y', 0)},{pt['px']},{pt['py']},{1 if piece_name else 0},{piece_name},{point_source}\\n"
			)


def save_reference_grid(mapped_points, reference_grid_json_path, reference_grid_csv_path):
	payload = {
		"created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
		"points": [
			{
				"label": pt["label"],
				"px": int(pt["px"]),
				"py": int(pt["py"]),
				"rob_x": float(pt.get("rob_x", 0.0)),
				"rob_y": float(pt.get("rob_y", 0.0)),
				"point_source": "reference",
			}
			for pt in sorted(mapped_points, key=lambda p: p["label"])
		],
	}

	temp_path = f"{reference_grid_json_path}.tmp"
	with open(temp_path, "w", encoding="utf-8") as f:
		json.dump(payload, f, ensure_ascii=False, indent=2)
	os.replace(temp_path, reference_grid_json_path)

	save_grid_csv(reference_grid_csv_path, payload["points"], grid_to_piece={})


def load_reference_grid(reference_grid_json_path):
	if not os.path.exists(reference_grid_json_path):
		return None

	try:
		with open(reference_grid_json_path, "r", encoding="utf-8") as f:
			data = json.load(f)

		points = data.get("points", [])
		if len(points) < 90:
			return None

		cleaned = []
		for pt in points:
			cleaned.append(
				{
					"label": str(pt["label"]),
					"px": int(pt["px"]),
					"py": int(pt["py"]),
					"rob_x": float(pt.get("rob_x", 0.0)),
					"rob_y": float(pt.get("rob_y", 0.0)),
					"point_source": "reference",
				}
			)
		return sorted(cleaned, key=lambda p: p["label"])
	except Exception as exc:
		print(f" CẢNH BÁO: Không đọc được mốc bàn cờ chuẩn: {exc}")
		return None


def _order_quad_points(corners):
	pts = np.array(corners, dtype=np.float32)
	if pts.shape != (4, 2):
		raise ValueError("Cần đúng 4 điểm góc bàn cờ.")

	# Order points as top-left, top-right, bottom-right, bottom-left.
	s = pts.sum(axis=1)
	d = np.diff(pts, axis=1).reshape(-1)

	ordered = np.zeros((4, 2), dtype=np.float32)
	ordered[0] = pts[np.argmin(s)]
	ordered[2] = pts[np.argmax(s)]
	ordered[1] = pts[np.argmin(d)]
	ordered[3] = pts[np.argmax(d)]
	return ordered


def compute_homography_from_corners(corners, warp_width, warp_height):
	src = _order_quad_points(corners)
	dst = np.array(
		[
			[0, 0],
			[warp_width - 1, 0],
			[warp_width - 1, warp_height - 1],
			[0, warp_height - 1],
		],
		dtype=np.float32,
	)
	h_matrix = cv2.getPerspectiveTransform(src, dst)
	return h_matrix


def warp_frame_with_homography(frame, h_matrix, warp_width, warp_height):
	if h_matrix is None:
		return frame
	return cv2.warpPerspective(frame, h_matrix, (int(warp_width), int(warp_height)))


def save_homography(h_matrix, corners, homography_json_path, warp_width, warp_height):
	if h_matrix is None:
		raise ValueError("Không có ma trận Homography để lưu.")

	payload = {
		"created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
		"warp_width": int(warp_width),
		"warp_height": int(warp_height),
		"corners": [[float(x), float(y)] for x, y in corners],
		"homography": np.asarray(h_matrix, dtype=float).tolist(),
	}

	temp_path = f"{homography_json_path}.tmp"
	with open(temp_path, "w", encoding="utf-8") as f:
		json.dump(payload, f, ensure_ascii=False, indent=2)
	os.replace(temp_path, homography_json_path)


def load_homography(homography_json_path):
	if not os.path.exists(homography_json_path):
		return None, None

	try:
		with open(homography_json_path, "r", encoding="utf-8") as f:
			data = json.load(f)

		h_raw = data.get("homography")
		if h_raw is None:
			return None, None

		h_matrix = np.array(h_raw, dtype=np.float32)
		if h_matrix.shape != (3, 3):
			return None, None

		warp_width = int(data.get("warp_width", 0))
		warp_height = int(data.get("warp_height", 0))
		meta = {
			"warp_width": warp_width,
			"warp_height": warp_height,
			"corners": data.get("corners", []),
			"created_at": data.get("created_at"),
		}
		return h_matrix, meta
	except Exception as exc:
		print(f" CẢNH BÁO: Không đọc được Homography: {exc}")
		return None, None


def detect_grid_points(
	frame,
	pieces_list,
	length_val,
	thresh_val,
	min_thick,
	max_thick,
	shadow_buf,
	shadow_radius_scale=0.55,
	shadow_radius_buffer_weight=0.5,
	shadow_radius_min_px=6,
	grid_neighbor_tolerance_px=15,
	grid_neighbor_min_same_row=5,
	grid_neighbor_min_same_col=4,
	grid_axis_min_neighbors=5,
	grid_boundary_tolerance_px=10,
	grid_scale_min=GRID_SCALE_MIN,
	grid_scale_base=GRID_SCALE_BASE,
	grid_mask_dilate_kernel=GRID_MASK_DILATE_KERNEL,
	grid_mask_dilate_iterations=GRID_MASK_DILATE_ITERATIONS,
	grid_min_final_points=GRID_MIN_FINAL_POINTS,
	grid_river_top_ratio=GRID_RIVER_TOP_RATIO,
	grid_river_bottom_ratio=GRID_RIVER_BOTTOM_RATIO,
	grid_max_col_index=GRID_MAX_COL_INDEX,
	grid_max_row_index=GRID_MAX_ROW_INDEX,
):
	gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
	_, binary = cv2.threshold(gray, thresh_val, 255, cv2.THRESH_BINARY_INV)
	scale = max(grid_scale_min, grid_scale_base - length_val)
	h_size = int(frame.shape[1] / scale)
	v_size = int(frame.shape[0] / scale)

	mask_h = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (h_size, 1)))
	mask_v = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_size)))

	for cnt in cv2.findContours(mask_h, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
		if not (min_thick <= cv2.boundingRect(cnt)[3] <= max_thick):
			cv2.drawContours(mask_h, [cnt], -1, 0, -1)
	for cnt in cv2.findContours(mask_v, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
		if not (min_thick <= cv2.boundingRect(cnt)[2] <= max_thick):
			cv2.drawContours(mask_v, [cnt], -1, 0, -1)

	mask_joints = cv2.bitwise_and(
		cv2.dilate(mask_h, np.ones((grid_mask_dilate_kernel, grid_mask_dilate_kernel)), iterations=grid_mask_dilate_iterations),
		cv2.dilate(mask_v, np.ones((grid_mask_dilate_kernel, grid_mask_dilate_kernel)), iterations=grid_mask_dilate_iterations),
	)

	raw_points = []
	for cnt in cv2.findContours(mask_joints, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
		if cv2.contourArea(cnt) <= 0:
			continue
		m = cv2.moments(cnt)
		if m["m00"] == 0:
			continue

		cx = int(m["m10"] / m["m00"])
		cy = int(m["m01"] / m["m00"])

		is_shadow = any(
			math.sqrt((cx - px) ** 2 + (cy - py) ** 2)
			< max(shadow_radius_min_px, pr * shadow_radius_scale + shadow_buf * shadow_radius_buffer_weight)
			for px, py, pr in pieces_list
		)
		if not is_shadow:
			raw_points.append((cx, cy))

	raw_points.extend([(px, py) for px, py, _ in pieces_list])

	final_points = []
	for cx, cy in raw_points:
		same_row = sum(1 for _, ty in raw_points if abs(cy - ty) <= grid_neighbor_tolerance_px)
		same_col = sum(1 for tx, _ in raw_points if abs(cx - tx) <= grid_neighbor_tolerance_px)
		if same_row >= grid_neighbor_min_same_row and same_col >= grid_neighbor_min_same_col:
			final_points.append((cx, cy))

	if len(final_points) <= grid_min_final_points:
		return []

	xs = [p[0] for p in final_points]
	ys = [p[1] for p in final_points]
	valid_xs = [x for x in xs if sum(1 for tx in xs if abs(tx - x) <= grid_neighbor_tolerance_px) >= grid_axis_min_neighbors]
	valid_ys = [y for y in ys if sum(1 for ty in ys if abs(ty - y) <= grid_neighbor_tolerance_px) >= grid_axis_min_neighbors]

	if not valid_xs or not valid_ys:
		return []

	min_x, max_x = min(valid_xs), max(valid_xs)
	min_y, max_y = min(valid_ys), max(valid_ys)
	width, height = max_x - min_x, max_y - min_y
	if width <= 0 or height <= 0:
		return []

	step_x, step_y = width / 8.0, height / 9.0
	river_top = min_y + grid_river_top_ratio * step_y
	river_bottom = min_y + grid_river_bottom_ratio * step_y

	mapped_points = []
	pixel_a1 = pixel_a9 = pixel_j1 = None

	for cx, cy in final_points:
		if (
			cx < min_x - grid_boundary_tolerance_px
			or cx > max_x + grid_boundary_tolerance_px
			or cy < min_y - grid_boundary_tolerance_px
			or cy > max_y + grid_boundary_tolerance_px
		):
			continue
		if river_top < cy < river_bottom:
			continue

		c_idx = max(0, min(int(round((cx - min_x) / step_x)), grid_max_col_index))
		r_idx = max(0, min(int(round((cy - min_y) / step_y)), grid_max_row_index))
		if BOARD_FLIP_X:
			c_idx = grid_max_col_index - c_idx
		if BOARD_FLIP_Y:
			r_idx = grid_max_row_index - r_idx
		label_str = f"{ROW_LABELS[r_idx]}{c_idx + 1}"

		if any(pt["label"] == label_str for pt in mapped_points):
			continue

		mapped_points.append({"label": label_str, "px": cx, "py": cy, "point_source": "detected"})
		if label_str == "A1":
			pixel_a1 = (cx, cy)
		elif label_str == "A9":
			pixel_a9 = (cx, cy)
		elif label_str == "J1":
			pixel_j1 = (cx, cy)

	if not (pixel_a1 and pixel_a9 and pixel_j1):
		return mapped_points

	dx = abs(pixel_a9[0] - pixel_a1[0])
	dy = pixel_j1[1] - pixel_a1[1]
	if dx <= 0 or dy == 0:
		return mapped_points

	mapped_points.sort(key=lambda k: k["label"])
	for pt in mapped_points:
		x_mm = ((pt["px"] - pixel_a1[0]) * (REAL_WIDTH_A1_A9 / dx)) - OFFSET_X
		if ROBOT_INVERT_Y:
			y_a1 = OFFSET_Y + REAL_HEIGHT_A1_J1
			y_j1 = OFFSET_Y
		else:
			y_a1 = OFFSET_Y
			y_j1 = OFFSET_Y + REAL_HEIGHT_A1_J1
		y_mm = y_a1 + ((pt["py"] - pixel_a1[1]) * (y_j1 - y_a1) / dy)
		pt["rob_x"] = -round(x_mm, 1)
		pt["rob_y"] = round(y_mm, 1)
	return mapped_points


def _find_covering_piece_center(ref_pt, yolo_pieces, piece_occlusion_bbox_margin_px):
	rx, ry = ref_pt["px"], ref_pt["py"]
	best = None
	best_dist = float("inf")

	for piece in yolo_pieces:
		cx, cy, r, _cls_name, x1, y1, x2, y2 = piece
		margin = max(piece_occlusion_bbox_margin_px, int(r * PIECE_OCCLUSION_RADIUS_MARGIN_RATIO))
		if x1 - margin <= rx <= x2 + margin and y1 - margin <= ry <= y2 + margin:
			dist = math.sqrt((cx - rx) ** 2 + (cy - ry) ** 2)
			if dist < best_dist:
				best_dist = dist
				best = (int(cx), int(cy))

	return best


def merge_with_reference(
	current_points,
	reference_points,
	pieces_list,
	yolo_pieces,
	piece_center_override_max_dist_px=24,
	piece_occlusion_bbox_margin_px=4,
	piece_center_fallback_dist_px=PIECE_CENTER_FALLBACK_DIST_PX,
):
	if not reference_points:
		return current_points

	current_map = {pt["label"]: pt for pt in current_points}
	merged_points = []

	for ref_pt in sorted(reference_points, key=lambda p: p["label"]):
		label = ref_pt["label"]
		covering_piece = _find_covering_piece_center(ref_pt, yolo_pieces, piece_occlusion_bbox_margin_px)
		if covering_piece:
			merged_points.append(
				{
					"label": label,
					"px": int(covering_piece[0]),
					"py": int(covering_piece[1]),
					"rob_x": float(ref_pt.get("rob_x", 0.0)),
					"rob_y": float(ref_pt.get("rob_y", 0.0)),
					"point_source": "piece_center",
				}
			)
			continue

		if label in current_map:
			merged_points.append(
				{
					"label": label,
					"px": int(ref_pt["px"]),
					"py": int(ref_pt["py"]),
					"rob_x": float(ref_pt.get("rob_x", 0.0)),
					"rob_y": float(ref_pt.get("rob_y", 0.0)),
					"point_source": "reference",
				}
			)
			continue

		nearest_piece = None
		best_dist = float("inf")
		for px, py, _ in pieces_list:
			dist = math.sqrt((px - ref_pt["px"]) ** 2 + (py - ref_pt["py"]) ** 2)
			if dist < best_dist:
				best_dist = dist
				nearest_piece = (px, py)

		if nearest_piece and best_dist <= max(piece_center_override_max_dist_px, piece_center_fallback_dist_px):
			merged_points.append(
				{
					"label": label,
					"px": int(nearest_piece[0]),
					"py": int(nearest_piece[1]),
					"rob_x": float(ref_pt.get("rob_x", 0.0)),
					"rob_y": float(ref_pt.get("rob_y", 0.0)),
					"point_source": "piece_center",
				}
			)
		else:
			merged_points.append(
				{
					"label": label,
					"px": int(ref_pt["px"]),
					"py": int(ref_pt["py"]),
					"rob_x": float(ref_pt.get("rob_x", 0.0)),
					"rob_y": float(ref_pt.get("rob_y", 0.0)),
					"point_source": "reference",
				}
			)

	return merged_points
