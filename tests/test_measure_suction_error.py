"""Kiểm tra ảnh tổng hợp và serial giả; không mở COM/camera, không chạy robot."""
import csv
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from software.measurement.measure_suction_error import (
    Calibration,
    CameraGeometry,
    MeasurementApp,
    ResultStore,
    RobotLink,
    capture_startup_perspective,
    capture_startup_reference,
    detect_marker,
    main,
    parse_args,
    perspective_from_corners,
    transform_xy,
)
from software.vision.board_vision import detect_grid_points


def synthetic_calibration(directory):
    """Mốc kiểm tra độc lập với dữ liệu camera do người dùng tạo/xóa."""
    points = [dict(label=f"{label}{col + 1}", px=54 + round(col * 529 / 8),
                   py=588 - round(row * 534 / 9), rob_x=119 - col * 238 / 8,
                   rob_y=200 + row * 240 / 9)
              for row, label in enumerate("ABCDEFGHIJ") for col in range(9)]
    data = dict(homography=np.eye(3).tolist(), corners=[], warp_width=640, warp_height=640,
                frame_square_size=640, frame_output_size=640, points=points,
                reference_source="synthetic_test_only")
    path = Path(directory) / "synthetic_calibration.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return Calibration(path)


class FakeSerial:
    def __init__(self):
        self.writes = []
        self.pending = bytearray()

    def write(self, data):
        self.writes.append(data)
        return len(data)

    @property
    def in_waiting(self):
        return len(self.pending)

    def read(self, count):
        data = bytes(self.pending[:count])
        del self.pending[:count]
        return data


class MeasurementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.cal = synthetic_calibration(directory.name)

    def test_exact_saved_target_is_zero_without_fit_residual(self):
        p = self.cal.points["A3"]
        result = self.cal.error("A3", (p["px"], p["py"]))
        self.assertEqual(result["error_mm"], 0)

    def test_signed_robot_axes_and_euclidean_error(self):
        p = self.cal.points["A3"]
        result = self.cal.error("A3", (p["px"] + 10, p["py"] - 4))
        self.assertAlmostEqual(result["dx_mm"], -10 * 238 / 529, delta=.003)
        self.assertAlmostEqual(result["dy_mm"], 4 * 240 / 534, delta=.003)
        self.assertAlmostEqual(result["error_mm"], np.hypot(result["dx_mm"], result["dy_mm"]))

    def test_target_does_not_change_when_marker_at_different_grid(self):
        p = self.cal.points["A4"]
        result = self.cal.error("A3", (p["px"], p["py"]))
        self.assertEqual(result["target_px"], self.cal.points["A3"]["px"])
        self.assertGreater(result["error_mm"], 25)

    def test_missing_duplicate_nonfinite_calibration_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.json"
            for mutation in (lambda d: d["points"].pop(),
                             lambda d: d["points"][1].update(label="A1"),
                             lambda d: d["points"][0].update(rob_x=float("nan")),
                             lambda d: d.update(homography=[[0] * 3] * 3)):
                data = json.loads(self.cal.source_bytes)
                mutation(data)
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(ValueError):
                    Calibration(path)

    def test_marker_plane_mapping_and_reference_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "marker.json"
            samples = [dict(label=label, marker_px=self.cal.points[label]["px"] + 12,
                            marker_py=self.cal.points[label]["py"] - 9)
                       for label in ("A1", "A9", "J9", "J1")]
            data = dict(calibration_sha256=self.cal.digest, samples=samples)
            path.write_text(json.dumps(data))
            corrected = Calibration(self.cal.path, path)
            p = self.cal.points["A3"]
            self.assertAlmostEqual(corrected.error("A3", (p["px"] + 12, p["py"] - 9))["error_mm"],
                                   0, places=5)
            np.testing.assert_allclose(corrected.expected_marker("A3"), (p["px"] + 12, p["py"] - 9))
            data["calibration_sha256"] = "wrong"
            path.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                Calibration(self.cal.path, path)

    def test_circle_center_and_rejection_of_board_lines(self):
        frame = np.full((200, 200, 3), 255, np.uint8)
        cv2.line(frame, (10, 90), (170, 90), (0, 0, 0), 2)
        cv2.line(frame, (90, 10), (90, 170), (0, 0, 0), 2)
        cv2.circle(frame, (112, 121), 6, (0, 0, 0), -1)
        candidates = detect_marker(frame, (100, 100))
        self.assertEqual(len(candidates), 1)
        self.assertAlmostEqual(candidates[0]["px"], 112, places=3)
        self.assertAlmostEqual(candidates[0]["py"], 121, places=3)

    def test_multiple_candidates_are_retained_and_missing_not_zero(self):
        frame = np.full((200, 200, 3), 255, np.uint8)
        self.assertEqual(detect_marker(frame, (100, 100)), [])
        for point in ((90, 100), (115, 100)):
            cv2.circle(frame, point, 6, (0, 0, 0), -1)
        self.assertEqual(len(detect_marker(frame, (100, 100))), 2)
        self.assertEqual(detect_marker(frame, (5, 5), radius=20), [])

    def test_default_matches_released_requirement(self):
        self.assertEqual(parse_args([]).phase, "released")

    def test_snapshot_audit_images_and_no_duplicate_save(self):
        with tempfile.TemporaryDirectory() as directory:
            args = parse_args(["--manual", "--output", directory])
            store = ResultStore(directory, self.cal, args)
            app = MeasurementApp(args, self.cal, None, store)
            app.detector_options = lambda: dict(radius=50, threshold=65, min_area=8, max_area=450)
            frame = np.full((640, 640, 3), 255, np.uint8)
            p = self.cal.points["A3"]
            cv2.circle(frame, (p["px"] + 10, p["py"] - 5), 6, (0, 0, 0), -1)
            original = frame.copy()
            with patch("cv2.namedWindow"), patch("cv2.setMouseCallback"):
                app.capture(frame, frame)
            app.save()
            with self.assertRaises(ValueError):
                app.save()
            with (store.path / "measurements.csv").open(newline="", encoding="utf-8") as handle:
                records = list(csv.DictReader(handle))
            self.assertEqual(len(records), 1)
            self.assertEqual(records[0]["status"], "accepted")
            np.testing.assert_array_equal(frame, original)
            saved = cv2.imdecode(np.frombuffer((store.path / records[0]["snapshot_image"]).read_bytes(),
                                               np.uint8), cv2.IMREAD_COLOR)
            np.testing.assert_array_equal(saved, original)
            blank = np.full_like(frame, 255)
            with patch("cv2.namedWindow"), patch("cv2.setMouseCallback"):
                app.capture(blank, blank)
            app.finalize_unaccepted()
            with (store.path / "measurements.csv").open(newline="", encoding="utf-8") as handle:
                missing = list(csv.DictReader(handle))[-1]
            self.assertEqual(missing["status"], "marker_missing")
            self.assertEqual(missing["error_mm"], "")

    def test_ambiguous_capture_requires_select_before_save(self):
        with tempfile.TemporaryDirectory() as directory:
            args = parse_args(["--manual"])
            app = MeasurementApp(args, self.cal, None, ResultStore(directory, self.cal, args))
            app.detector_options = lambda: dict(radius=50, threshold=65, min_area=8, max_area=450)
            frame = np.full((640, 640, 3), 255, np.uint8)
            for point in ((176, 580), (206, 580)):
                cv2.circle(frame, point, 6, (0, 0, 0), -1)
            with patch("cv2.namedWindow"), patch("cv2.setMouseCallback"):
                app.capture(frame, frame)
            with self.assertRaises(ValueError):
                app.save()
            app.choose_marker(cv2.EVENT_LBUTTONDOWN, 206, 580, 0, None)
            app.save()
            self.assertTrue(app.accepted)


class StartupReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.seed = synthetic_calibration(directory.name)

    def make_store(self, directory):
        args = parse_args(["--output", directory])
        return args, ResultStore(directory, self.seed, args, pending_reference=True)

    def grid(self):
        points = json.loads(self.seed.source_bytes)["points"]
        for point in points:
            point["px"] += 2
        return points

    def gui(self, stack, keys):
        stack.enter_context(patch("software.measurement.measure_suction_error.capture_startup_perspective", return_value=self.seed))
        for name in ("namedWindow", "createTrackbar", "imshow", "destroyWindow"):
            stack.enter_context(patch("cv2." + name))
        stack.enter_context(patch("cv2.getWindowProperty", return_value=1))
        stack.enter_context(patch("cv2.waitKey", side_effect=keys))
        stack.enter_context(patch("cv2.getTrackbarPos", side_effect=lambda name, _: {
            "Grid threshold": 97, "Line length": 100, "Min thickness": 1,
            "Max thickness": 20}[name]))
        clock = iter(range(0, 100, 2))
        stack.enter_context(patch("software.measurement.measure_suction_error.time.monotonic", side_effect=lambda: next(clock)))

    def test_motion_and_measurement_locked_before_reference_saved(self):
        with tempfile.TemporaryDirectory() as directory:
            args, store = self.make_store(directory)
            serial = FakeSerial()
            link = RobotLink(serial)
            link.state = "IDLE"
            app = MeasurementApp(args, self.seed, link, store)
            for key in (ord("m"), ord("h"), 32):
                with self.assertRaisesRegex(ValueError, "90 giao điểm"):
                    app.key(key, None, None)
            self.assertEqual(serial.writes, [])
            self.assertFalse((store.path / "calibration.json").exists())

    def test_capture_confirm_uses_frozen_new_points_and_images(self):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            _, store = self.make_store(directory)
            captured = np.full((640, 640, 3), 40, np.uint8)
            later = np.full_like(captured, 180)
            cap = Mock()
            cap.read.side_effect = [(True, captured), (True, later)]
            self.gui(stack, [ord("g"), 13])
            points = self.grid()
            stack.enter_context(patch("software.measurement.measure_suction_error.detect_grid_points", return_value=points))
            current = capture_startup_reference(cap, self.seed, store)
            self.assertTrue(store.reference_ready)
            self.assertEqual(current.points["A3"]["px"], self.seed.points["A3"]["px"] + 2)
            self.assertNotEqual(current.digest, self.seed.digest)
            self.assertEqual(current.data["raw_frame_size"], [640, 640])
            np.testing.assert_array_equal(cv2.imread(str(store.path / "reference_raw.png")), captured)
            with (store.path / "reference_points.csv").open(encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 90)
            self.assertEqual(float(next(p for p in rows if p["label"] == "A3")["px"]),
                             current.points["A3"]["px"])
            metadata = json.loads((store.path / "session.json").read_text(encoding="utf-8"))
            self.assertTrue(metadata["reference_ready"])
            self.assertEqual(metadata["calibration_sha256"], current.digest)
            args = parse_args([])
            link = RobotLink(FakeSerial())
            link.state = "IDLE"
            app = MeasurementApp(args, current, link, store)
            app.key(ord("m"), None, None)
            self.assertEqual(link.state, "MOVING")

    def test_bad_retake_invalidates_previous_good_candidate(self):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            _, store = self.make_store(directory)
            cap = Mock()
            cap.read.return_value = (True, np.full((640, 640, 3), 255, np.uint8))
            self.gui(stack, [13, ord("g"), ord("g"), 13, ord("q")])
            stack.enter_context(patch("software.measurement.measure_suction_error.detect_grid_points",
                                      side_effect=[self.grid(), self.grid()[:-1]]))
            self.assertIsNone(capture_startup_reference(cap, self.seed, store))
            self.assertFalse(store.reference_ready)
            self.assertFalse((store.path / "calibration.json").exists())

    def test_serial_not_opened_if_capture_cancelled_or_failed(self):
        for result in (None, OSError("camera failed")):
            with self.subTest(result=result), tempfile.TemporaryDirectory() as directory:
                with patch("cv2.VideoCapture") as camera, patch("serial.Serial") as serial, \
                        patch("cv2.destroyAllWindows"), \
                        patch("software.measurement.measure_suction_error.capture_startup_reference") as capture:
                    camera.return_value.isOpened.return_value = True
                    if isinstance(result, Exception):
                        capture.side_effect = result
                    else:
                        capture.return_value = result
                    self.assertEqual(main(["--output", directory, "--calibration", "missing.json"]),
                                     1 if result else 0)
                    serial.assert_not_called()
                    camera.return_value.release.assert_called_once()

    def test_failed_save_keeps_motion_locked(self):
        with tempfile.TemporaryDirectory() as directory:
            args, store = self.make_store(directory)
            frame = np.full((640, 640, 3), 255, np.uint8)
            with patch.object(store, "image", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    store.save_reference(self.seed, frame, frame, self.grid(), {})
            self.assertFalse(store.reference_ready)
            link = RobotLink(FakeSerial())
            link.state = "IDLE"
            with self.assertRaisesRegex(ValueError, "90 giao điểm"):
                MeasurementApp(args, self.seed, link, store).key(ord("m"), frame, frame)

    def test_actual_grid_detector_on_empty_board(self):
        frame = np.full((640, 640, 3), 255, np.uint8)
        for x in range(50, 579, 66):
            cv2.line(frame, (x, 50), (x, 581), (0, 0, 0), 2)
        for y in range(50, 582, 59):
            cv2.line(frame, (50, y), (578, y), (0, 0, 0), 2)
        points = detect_grid_points(frame, [], 100, 97, 1, 20, 0)
        self.assertEqual(len(points), 90)
        self.assertEqual({p["label"] for p in points}, set(self.seed.points))


class PerspectiveTests(unittest.TestCase):
    corners = [(30, 40), (600, 65), (570, 590), (65, 605)]

    def gui(self, stack, actions):
        for name in ("namedWindow", "createTrackbar", "imshow", "destroyWindow"):
            stack.enter_context(patch("cv2." + name))
        callback = stack.enter_context(patch("cv2.setMouseCallback"))
        stack.enter_context(patch("cv2.getWindowProperty", return_value=1))
        stack.enter_context(patch("cv2.getTrackbarPos", side_effect=lambda name, _: {
            "Grid threshold": 97, "Line length": 100, "Min thickness": 1,
            "Max thickness": 20}[name]))
        sequence = iter(actions)

        def key(_delay):
            action = next(sequence)
            if isinstance(action, list):
                on_mouse = callback.call_args.args[1]
                for x, y in action:
                    on_mouse(cv2.EVENT_LBUTTONDOWN, x, y, 0, None)
                return 255
            return action

        stack.enter_context(patch("cv2.waitKey", side_effect=key))
        clock = iter(range(0, 100, 2))
        stack.enter_context(patch("software.measurement.measure_suction_error.time.monotonic", side_effect=lambda: next(clock)))

    def make_store(self, directory):
        return ResultStore(directory, None, parse_args([]), pending_reference=True)

    def test_corner_mapping_and_camera_resolution(self):
        raw = np.zeros((720, 1280, 3), np.uint8)
        geometry = CameraGeometry.fresh()
        selected = perspective_from_corners(geometry, raw, self.corners)
        expected = [[0, 0], [geometry.width - 1, 0],
                    [geometry.width - 1, geometry.height - 1], [0, geometry.height - 1]]
        actual = [transform_xy(selected.homography, xy) for xy in self.corners]
        np.testing.assert_allclose(actual, expected, atol=1e-5)
        self.assertEqual(selected.data["raw_frame_size"], [1280, 720])
        self.assertEqual(selected.frame(raw).shape, (geometry.height, geometry.width, 3))
        with self.assertRaisesRegex(ValueError, "Độ phân giải"):
            selected.frame(np.zeros((640, 640, 3), np.uint8))

    def test_invalid_corners_rejected(self):
        raw = np.zeros((640, 640, 3), np.uint8)
        for corners in (self.corners[:3], self.corners[::-1],
                        [(10, 10)] * 4, [(10, 10), (20, 20), (30, 30), (40, 40)],
                        [self.corners[i] for i in (0, 2, 1, 3)],
                        [(-1, 40), *self.corners[1:]],
                        [(float("nan"), 40), *self.corners[1:]]):
            with self.subTest(corners=corners), self.assertRaises(ValueError):
                perspective_from_corners(CameraGeometry.fresh(), raw, corners)

    def test_full_startup_saves_new_homography_and_uses_it_for_grid(self):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            store = self.make_store(directory)
            raw = np.full((640, 640, 3), 40, np.uint8)
            later = np.full_like(raw, 180)
            cap = Mock()
            cap.read.side_effect = [(True, raw), (True, later), (True, later)]
            self.gui(stack, [self.corners, 13, ord("g"), 13])
            old = synthetic_calibration(directory)
            detector = stack.enter_context(patch("software.measurement.measure_suction_error.detect_grid_points",
                                                 return_value=list(old.points.values())))
            current = capture_startup_reference(cap, old, store)
            expected = perspective_from_corners(CameraGeometry.fresh(), raw, self.corners)
            np.testing.assert_allclose(current.homography, expected.homography)
            np.testing.assert_array_equal(detector.call_args.args[0], expected.frame(later))
            np.testing.assert_array_equal(cv2.imread(str(store.path / "perspective_raw.png")), raw)
            np.testing.assert_array_equal(cv2.imread(str(store.path / "reference_raw.png")), later)
            saved = json.loads((store.path / "board_homography.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["corners"], [list(xy) for xy in self.corners])
            self.assertEqual(current.data["corners"], saved["corners"])
            self.assertTrue(store.reference_ready)
            self.assertTrue((store.path / "reference_points.csv").is_file())

    def test_retake_clears_old_corners_and_freezes_new_image(self):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            store = self.make_store(directory)
            first = np.full((640, 640, 3), 40, np.uint8)
            second = np.full_like(first, 180)
            cap = Mock()
            cap.read.side_effect = [(True, first), (True, second)]
            new_corners = [(x + 2, y + 3) for x, y in self.corners]
            self.gui(stack, [self.corners, ord("r"), new_corners, 13])
            selected = capture_startup_perspective(cap, store)
            self.assertEqual(selected.data["corners"], [list(xy) for xy in new_corners])
            np.testing.assert_array_equal(cv2.imread(str(store.path / "perspective_raw.png")), second)
            self.assertFalse(store.reference_ready)  # Chưa chụp/lưu 90 mốc.
            self.assertFalse((store.path / "calibration.json").exists())

    def test_incomplete_corners_cannot_be_saved(self):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            store = self.make_store(directory)
            cap = Mock()
            cap.read.return_value = (True, np.zeros((640, 640, 3), np.uint8))
            self.gui(stack, [13, self.corners[:3], 13, 27])
            self.assertIsNone(capture_startup_perspective(cap, store))
            self.assertFalse((store.path / "board_homography.json").exists())
            self.assertFalse(store.reference_ready)

    def test_cancel_corners_never_opens_serial_in_either_app(self):
        from software.game_manager.play_and_measure import main as engine_main
        for entrypoint in (main, engine_main):
            with self.subTest(app=entrypoint.__module__), tempfile.TemporaryDirectory() as directory:
                with patch("cv2.VideoCapture") as camera, patch("cv2.destroyAllWindows"), \
                        patch("serial.Serial") as serial, \
                        patch("software.measurement.measure_suction_error.capture_startup_perspective", return_value=None), \
                        patch("software.measurement.measure_suction_error.detect_grid_points") as detector:
                    camera.return_value.isOpened.return_value = True
                    self.assertEqual(entrypoint(["--output", directory, "--calibration", "missing.json"]), 0)
                    serial.assert_not_called()
                    detector.assert_not_called()
                    camera.return_value.release.assert_called_once()


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.serial = FakeSerial()
        self.link = RobotLink(self.serial)
        self.source = dict(rob_x=119.0, rob_y=200.0)
        self.target = dict(rob_x=60.1, rob_y=200.0)

    def test_no_motion_until_handshake_and_home(self):
        with self.assertRaises(ValueError):
            self.link.start(self.source, self.target, "released")
        self.link.receive("MEASURE_V1 UNHOMED")
        with self.assertRaises(ValueError):
            self.link.start(self.source, self.target, "released")
        self.link.home()
        self.link.receive("Y done")
        self.assertEqual(self.link.state, "HOMING")
        self.link.receive("MEASURE_DONE " + self.link.job)
        self.assertEqual(self.link.state, "IDLE")

    def test_ready_id_and_continue_order(self):
        self.link.receive("MEASURE_V1 IDLE")
        job = self.link.start(self.source, self.target, "released")
        self.assertEqual(self.serial.writes[-1],
                         f"measure {job} 119.0 200.0 60.1 200.0 released\n".encode())
        with self.assertRaises(ValueError):
            self.link.resume()
        for line in ("LCD OK", "MEASURE_ACCEPTED " + job, "MEASURE_READY stale", "MEASURE_DONE " + job):
            self.link.receive(line)
        self.assertEqual(self.link.state, "MOVING")
        self.link.receive("MEASURE_READY " + job)
        self.assertEqual(self.link.state, "PAUSED")
        self.assertIsNotNone(self.link.ready_at)
        with self.assertRaises(ValueError):
            self.link.home()
        self.link.resume()
        self.assertEqual(self.link.state, "FINISHING")
        self.link.receive("MEASURE_DONE stale")
        self.assertEqual(self.link.state, "FINISHING")
        self.link.receive("MEASURE_DONE " + job)
        self.assertEqual(self.link.state, "IDLE")

    def test_fragmented_serial_lines_and_timeout_does_not_resend(self):
        self.link.last_ping = time.monotonic()
        self.serial.pending.extend(b"MEASURE_V1 ID")
        self.link.poll()
        self.assertEqual(self.link.state, "CONNECTING")
        self.serial.pending.extend(b"LE\r\n")
        self.link.poll()
        self.link.start(self.source, self.target, "released")
        self.link.deadline = time.monotonic() - 1
        self.link.poll()
        self.assertEqual(self.link.state, "FAULT")
        self.assertEqual(len(self.serial.writes), 1)

    def test_firmware_reset_faults_active_move(self):
        self.link.receive("MEASURE_V1 IDLE")
        self.link.start(self.source, self.target, "released")
        self.link.receive("MEASURE_BOOT V1")
        self.assertEqual(self.link.state, "FAULT")

    def test_out_of_reach_does_not_send_command(self):
        self.link.receive("MEASURE_V1 IDLE")
        with self.assertRaises(ValueError):
            self.link.start(self.source, dict(rob_x=900, rob_y=0), "released")
        self.assertEqual(self.serial.writes, [])


if __name__ == "__main__":
    unittest.main()
