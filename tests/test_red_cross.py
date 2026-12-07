"""Kiểm tra giao nét đỏ và ghi kết quả đo, không mở phần cứng."""
import csv
import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from software.vision.red_cross import detect_red_cross
from software.measurement.measure_suction_error import MeasurementApp, ResultStore, parse_args
from tests.test_measure_suction_error import synthetic_calibration


def cross(frame, center, angle=0, color=(20, 20, 170)):
    theta = np.deg2rad(angle)
    for direction in (np.array([np.cos(theta), np.sin(theta)]),
                      np.array([-np.sin(theta), np.cos(theta)])):
        a = tuple(np.rint(center - 45 * direction).astype(int))
        b = tuple(np.rint(center + 70 * direction).astype(int))
        cv2.line(frame, a, b, color, 2)


class RedCrossTests(unittest.TestCase):
    def test_rotation_dark_red_and_unequal_arms(self):
        for angle in (0, 23, 45, 78):
            with self.subTest(angle=angle):
                frame = np.full((220, 220, 3), 220, np.uint8)
                cross(frame, np.array([109, 117]), angle)
                candidates = detect_red_cross(frame, (100, 100), 90)
                self.assertEqual(len(candidates), 1)
                np.testing.assert_allclose([candidates[0]['px'], candidates[0]['py']], [109, 117], atol=1.5)

    def test_not_centroid_of_asymmetric_paint_blob(self):
        frame = np.full((220, 220, 3), 220, np.uint8)
        cross(frame, np.array([109, 117]))
        cv2.circle(frame, (113, 120), 6, (0, 0, 180), -1)
        candidates = detect_red_cross(frame, (100, 100), 90)
        self.assertEqual(len(candidates), 1)
        np.testing.assert_allclose([candidates[0]['px'], candidates[0]['py']], [109, 117], atol=1.5)

    def test_missing_single_line_blob_and_t_not_accepted(self):
        for shape in ('blank', 'line', 'blob', 't', 'black'):
            with self.subTest(shape=shape):
                frame = np.full((220, 220, 3), 220, np.uint8)
                if shape in ('line', 't'):
                    cv2.line(frame, (45, 110), (175, 110), (0, 0, 180), 2)
                if shape == 't':
                    cv2.line(frame, (110, 110), (110, 175), (0, 0, 180), 2)
                if shape == 'blob':
                    cv2.circle(frame, (110, 110), 9, (0, 0, 180), -1)
                if shape == 'black':
                    cross(frame, np.array([110, 110]), color=(0, 0, 0))
                self.assertEqual(detect_red_cross(frame, (110, 110), 90), [])

    def test_multiple_crosses_remain_ambiguous(self):
        frame = np.full((300, 300, 3), 220, np.uint8)
        cross(frame, np.array([85, 90]))
        cross(frame, np.array([215, 210]))
        self.assertEqual(len(detect_red_cross(frame, (150, 150), 145)), 2)

    def test_saved_error_is_against_target_not_nearest_point(self):
        with tempfile.TemporaryDirectory() as directory:
            calibration = synthetic_calibration(directory)
            args = parse_args(['--manual'])
            self.assertEqual(args.marker, 'red-cross')
            store = ResultStore(directory, calibration, args)
            app = MeasurementApp(args, calibration, None, store)
            app.detector_options = lambda: dict(marker='red-cross', radius=65, threshold=65)
            target = calibration.points['A3']
            frame = np.full((640, 640, 3), 220, np.uint8)
            cross(frame, np.array([target['px'] + 10, target['py'] - 8]))
            with patch('cv2.namedWindow'), patch('cv2.setMouseCallback'):
                app.capture(frame, frame)
            self.assertIsNotNone(app.selection)
            app.save()
            with (store.path / 'measurements.csv').open(encoding='utf-8', newline='') as handle:
                row = next(csv.DictReader(handle))
            self.assertEqual(row['marker_type'], 'red-cross')
            self.assertEqual(row['target'], 'A3')
            self.assertAlmostEqual(float(row['dx_px']), 10, delta=1)
            self.assertAlmostEqual(float(row['dy_px']), -8, delta=1)
            self.assertAlmostEqual(float(row['error_px']), np.hypot(10, 8), delta=1)


if __name__ == '__main__':
    unittest.main()
