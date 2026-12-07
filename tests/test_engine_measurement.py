"""Kiểm tra tích hợp engine/đo bằng bàn cờ, YOLO và serial giả; không chạy robot."""
import json
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

import config as cfg
from software.chess_engine.engines import _parse_fen, apply_ucci_move_to_fen_board
from software.measurement.measure_suction_error import ResultStore
from tests.test_measure_suction_error import FakeSerial, synthetic_calibration
from software.game_manager.play_and_measure import (
    EngineWorker,
    GameMeasurementApp,
    GameRobotLink,
    map_detections,
    parse_args,
    plan_move,
    main,
)

INITIAL = "rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR b - - 0 1"


def scanned(fen, cal):
    rows = _parse_fen(fen)[0]
    class_by_symbol = {v: k for k, v in cfg.FEN_MAP.items()}
    detections = []
    for row in range(10):
        for col in range(9):
            symbol = rows[row][col]
            if symbol == ".":
                continue
            point = cal.points[f"{'ABCDEFGHIJ'[row]}{col + 1}"]
            detections.append(dict(**{"class": class_by_symbol[symbol]},
                                   cx=point["px"], cy=point["py"], radius=15, confidence=.95))
    return map_detections(detections, cal, "b")


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cal = synthetic_calibration(self.temp.name)
        self.args = parse_args(["--output", self.temp.name, "--settle", "0"])
        self.serial = FakeSerial()
        self.link = GameRobotLink(self.serial)
        self.link.state = "IDLE"
        self.link.capabilities = {"capture"}
        self.store = ResultStore(self.temp.name, self.cal, self.args)
        self.worker = Mock(difficulty="hard")
        self.worker.poll.return_value = None
        self.app = GameMeasurementApp(self.args, self.cal, self.link, self.store, Mock(), self.worker)
        self.scan = scanned(INITIAL, self.cal)
        self.frame = np.full((640, 640, 3), 255, np.uint8)
        self.app.observe = Mock(return_value=self.scan)

    def robot_first(self, move="a6a5"):
        self.app.key(ord("b"), self.frame, self.frame)
        self.worker.poll.return_value = (move, None)
        self.app.tick(self.frame, self.frame)
        self.worker.poll.return_value = None

    def test_first_human_board_is_saved_before_human_move(self):
        self.app.key(ord("a"), self.frame, self.frame)
        self.assertEqual(self.app.stage, "WAIT_HUMAN")
        self.assertEqual(self.serial.writes, [])
        self.worker.submit.assert_not_called()
        with self.assertRaises(ValueError):
            self.app.key(ord("a"), self.frame, self.frame)
        after = apply_ucci_move_to_fen_board(INITIAL, "a3a4", "w")
        self.app.observe.return_value = scanned(after, self.cal)
        self.app.key(ord("a"), self.frame, self.frame)
        self.assertEqual(self.app.history, ["a3a4"])
        self.assertEqual(self.app.stage, "THINKING")
        self.assertEqual(self.serial.writes, [])

    def test_engine_move_drives_robot_once_and_click_cannot_change_target(self):
        self.robot_first()
        self.assertEqual(self.app.stage, "ROBOT_MOVE")
        self.assertEqual((self.app.source, self.app.target), ("D1", "E1"))
        self.assertTrue(self.serial.writes[0].startswith(b"measure "))
        self.app.key(ord("a"), self.frame, self.frame)
        self.app.key(ord("m"), self.frame, self.frame)
        self.app.choose_grid(cv2.EVENT_RBUTTONDOWN, 318, 589, 0, None)
        self.assertEqual(self.app.target, "E1")
        self.assertEqual(len(self.serial.writes), 1)

    def test_capture_uses_enemy_pickup_but_preserves_saved_destination(self):
        self.app.key(ord("b"), self.frame, self.frame)
        self.app.current_scan["centers"]["J2"] = (self.cal.points["J2"]["px"] + 7,
                                                  self.cal.points["J2"]["py"] + 3)
        self.worker.poll.return_value = ("b7b0", None)
        self.app.tick(self.frame, self.frame)
        self.assertEqual(self.app.stage, "ROBOT_MOVE")
        self.assertTrue(self.serial.writes[0].startswith(b"measure_capture "))
        self.assertEqual(self.app.plan["destination"], self.cal.points["J2"])
        self.assertNotEqual(self.app.plan["enemy"]["rob_x"], self.cal.points["J2"]["rob_x"])
        fields = self.serial.writes[0].decode().split()
        self.assertEqual(fields[6:8], [f"{self.cal.points['J2']['rob_x']:.1f}",
                                      f"{self.cal.points['J2']['rob_y']:.1f}"])

    def test_pause_photo_and_done_then_verify_before_human_turn(self):
        self.robot_first()
        job = self.app.job
        self.app.capture = Mock()
        self.serial.pending.extend(f"MEASURE_READY {job}\n".encode())
        self.app.tick(self.frame, self.frame)
        self.app.capture.assert_called_once()
        self.app.tick(self.frame, self.frame)
        self.app.capture.assert_called_once()
        self.assertEqual(self.app.stage, "ROBOT_MOVE")
        self.assertEqual(self.app.history, [])
        with self.assertRaises(ValueError):
            self.app.key(ord("c"), self.frame, self.frame)
        self.app.accepted = True
        self.app.key(ord("c"), self.frame, self.frame)
        self.assertEqual(self.link.state, "FINISHING")
        self.app.tick(self.frame, self.frame)
        self.assertEqual(self.app.stage, "ROBOT_MOVE")
        self.serial.pending.extend(f"MEASURE_DONE {job}\n".encode())
        # Ảnh bàn chưa đổi: dù DONE vẫn chưa cho người chơi đi.
        self.app.tick(self.frame, self.frame)
        self.assertEqual(self.app.stage, "VERIFY_RETRY")
        self.assertEqual(self.app.history, [])
        self.app.observe.return_value = scanned(self.app.plan["predicted"], self.cal)
        self.app.key(ord("a"), self.frame, self.frame)
        self.assertEqual(self.app.stage, "WAIT_HUMAN")
        self.assertEqual(self.app.history, ["a6a5"])

    def test_stale_ready_does_not_take_photo(self):
        self.robot_first()
        self.app.capture = Mock()
        self.serial.pending.extend(b"MEASURE_READY old\n")
        self.app.tick(self.frame, self.frame)
        self.app.capture.assert_not_called()

    def test_illegal_engine_move_never_sends_serial(self):
        self.robot_first("a9b8")  # Xe đi chéo.
        self.assertEqual(self.app.stage, "ENGINE_ERROR")
        self.assertEqual(self.serial.writes, [])

    def test_missing_engine_move_with_legal_moves_is_error(self):
        self.robot_first(None)
        self.assertEqual(self.app.stage, "ENGINE_ERROR")
        self.assertEqual(self.serial.writes, [])

    def test_old_firmware_cannot_start_game_or_capture(self):
        self.link.capabilities.clear()
        with self.assertRaisesRegex(ValueError, "Firmware"):
            self.app.key(ord("b"), self.frame, self.frame)
        with self.assertRaisesRegex(ValueError, "nạp lại"):
            self.link.start_capture(self.cal.points["C2"], self.cal.points["J2"], self.cal.points["J2"])
        self.assertEqual(self.serial.writes, [])
        self.link.receive("MEASURE_CAPS capture")
        self.assertIn("capture", self.link.capabilities)

    def test_duplicate_or_missing_general_detections_are_rejected(self):
        detections = self.scan["detections"]
        with self.assertRaises(ValueError):
            map_detections(detections + [detections[0]], self.cal, "b")
        with self.assertRaises(ValueError):
            map_detections([d for d in detections if d["class"] != "r_general"], self.cal, "b")

    def test_startup_cancel_never_loads_model_or_serial(self):
        with patch("cv2.VideoCapture") as camera, patch("cv2.destroyAllWindows"), \
                patch("serial.Serial") as serial, \
                patch("software.game_manager.play_and_measure.capture_startup_reference", return_value=None):
            camera.return_value.isOpened.return_value = True
            self.assertEqual(main(["--output", self.temp.name, "--model", "missing.pt",
                                   "--calibration", "missing.json"]), 0)
            serial.assert_not_called()

    def test_save_measurement_contains_engine_move_and_keeps_reference(self):
        self.robot_first()
        self.serial.pending.extend(f"MEASURE_READY {self.app.job}\n".encode())
        target = self.cal.points[self.app.target]
        cv2.circle(self.frame, (target["px"] + 8, target["py"] - 3), 6, (0, 0, 0), -1)
        self.app.detector_options = lambda: dict(radius=30, threshold=65, min_area=8, max_area=450)
        with patch("cv2.namedWindow"), patch("cv2.setMouseCallback"):
            self.app.tick(self.frame, self.frame)
        self.app.key(ord("s"), self.frame, self.frame)
        import csv
        with (self.store.path / "measurements.csv").open(encoding="utf-8", newline="") as handle:
            row = list(csv.DictReader(handle))[0]
        self.assertEqual(row["move_uci"], "a6a5")
        self.assertEqual(row["target"], "E1")
        self.assertEqual(row["engine"], "hard")
        self.assertGreater(float(row["error_mm"]), 0)
        self.assertEqual(self.link.state, "PAUSED")
        self.assertEqual(self.cal.points["E1"], target)


class EngineWorkerTests(unittest.TestCase):
    def test_engine_timeout_stops_search(self):
        worker = EngineWorker("hard", 100, 1)
        worker.future = Mock()
        worker.future.done.return_value = False
        worker.started = time.monotonic() - 2
        with patch.object(worker, "close") as close:
            with self.assertRaises(ValueError):
                worker.poll()
            close.assert_called_once()
        worker.pool.shutdown(wait=False)


if __name__ == "__main__":
    unittest.main()
