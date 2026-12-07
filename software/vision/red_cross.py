"""Tìm giao hai nét đỏ; không dùng trọng tâm mảng sơn tại giao điểm."""
import math

import cv2
import numpy as np


def detect_red_cross(frame, center, radius=65, threshold=65, **_unused):
    cx, cy = center
    x0, y0 = max(0, int(cx - radius)), max(0, int(cy - radius))
    x1, y1 = min(frame.shape[1], int(cx + radius + 1)), min(frame.shape[0], int(cy + radius + 1))
    if x1 <= x0 or y1 <= y0:
        return []
    hsv = cv2.cvtColor(frame[y0:y1, x0:x1], cv2.COLOR_BGR2HSV)
    mask = (((hsv[:, :, 0] <= 12) | (hsv[:, :, 0] >= 168))
            & (hsv[:, :, 1] >= max(20, threshold)) & (hsv[:, :, 2] >= 25)).astype(np.uint8) * 255
    segments = cv2.HoughLinesP(mask, 1, np.pi / 180, threshold=12,
                               minLineLength=20, maxLineGap=5)
    if segments is None:
        return []
    ys, xs = np.nonzero(mask)
    pixels = np.column_stack((xs, ys)).astype(np.float32)
    lines = []
    # Giới hạn công việc khi vùng tìm chứa nhiều chữ/quân màu đỏ.
    segments = sorted(segments[:, 0], key=lambda s: -math.hypot(s[2] - s[0], s[3] - s[1]))[:80]
    for segment in segments:
        a, b = np.asarray(segment[:2], float), np.asarray(segment[2:], float)
        direction = (b - a) / np.linalg.norm(b - a)
        normal = np.array([-direction[1], direction[0]])
        near = pixels[np.abs((pixels - a) @ normal) <= 2.5]
        if len(near) < 15:
            continue
        vx, vy, px, py = cv2.fitLine(near, cv2.DIST_HUBER, 0, .01, .01).ravel()
        direction, origin = np.array([vx, vy], float), np.array([px, py], float)
        normal = np.array([-direction[1], direction[0]])
        if any(abs(direction @ d) > .985 and abs((origin - p) @ normal) < 5 for p, d in lines):
            continue
        lines.append((origin, direction))
        if len(lines) >= 16:
            break

    # Mỗi nhánh phải có nét đỏ thực, không suy giao điểm từ hai đoạn rời xa nhau.
    support = cv2.dilate(mask, np.ones((3, 3), np.uint8))

    def has_four_arms(point, directions):
        distances = np.arange(7, 23, dtype=float)
        for direction in directions:
            for sign in (-1, 1):
                samples = np.rint(point + sign * distances[:, None] * direction).astype(int)
                valid = ((samples[:, 0] >= 0) & (samples[:, 0] < mask.shape[1])
                         & (samples[:, 1] >= 0) & (samples[:, 1] < mask.shape[0]))
                if not valid.all() or np.mean(support[samples[:, 1], samples[:, 0]] > 0) < .75:
                    return False
        return True

    candidates = []
    for i, (p, d) in enumerate(lines):
        for q, e in lines[i + 1:]:
            if abs(d @ e) > math.cos(math.radians(35)):
                continue
            t = np.linalg.solve(np.column_stack((d, -e)), q - p)[0]
            local = p + t * d
            actual = local + [x0, y0]
            if np.linalg.norm(actual - center) > radius or not has_four_arms(local, (d, e)):
                continue
            if any(math.hypot(c['px'] - actual[0], c['py'] - actual[1]) < 6 for c in candidates):
                continue
            candidates.append(dict(px=float(actual[0]), py=float(actual[1]),
                                   method="red_line_intersection",
                                   lines=[[(actual - 25 * v).tolist(), (actual + 25 * v).tolist()]
                                          for v in (d, e)]))
    return sorted(candidates, key=lambda c: (c['px'], c['py']))
