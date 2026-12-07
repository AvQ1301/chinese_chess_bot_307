"""Arduino serial communication and JSON command payload builder for SCARA moves."""

import importlib
import json
import os
import time
from config import SERIAL_BOOT_WAIT_SEC, SERIAL_OPEN_TIMEOUT_SEC, SERIAL_WRITE_TIMEOUT_SEC


def build_point_payload(label, xy, piece_name=None):
	if not xy or xy[0] is None or xy[1] is None:
		return None

	point_data = {
		"label": label,
		"x_mm": xy[0],
		"y_mm": xy[1],
	}
	if piece_name:
		point_data["piece"] = piece_name
	return point_data


def write_robot_command(command_data, robot_command_path):
	temp_path = f"{robot_command_path}.tmp"
	with open(temp_path, "w", encoding="utf-8") as f:
		json.dump(command_data, f, ensure_ascii=False, indent=2)
	os.replace(temp_path, robot_command_path)


def _read_serial_line(ser, timeout_sec):
	deadline = time.time() + timeout_sec
	while time.time() < deadline:
		line = ser.readline().decode("ascii", errors="ignore").strip()
		if line:
			return line
	return None


def build_arduino_command_text(command_data):
	mode = command_data.get("mode", "")
	steps = command_data.get("steps", [])
	msg = command_data.get("msg", "")

	if mode == "mode_1_move":
		if not steps:
			return None, "Khong co step cho mode_1_move"

		move_step = steps[0]
		from_pt = move_step.get("from", {})
		to_pt = move_step.get("to", {})
		cmd = f"move {from_pt.get('x_mm', 0):.1f} {from_pt.get('y_mm', 0):.1f} {to_pt.get('x_mm', 0):.1f} {to_pt.get('y_mm', 0):.1f}"
		return cmd, None

	if mode == "mode_2_capture":
		if len(steps) < 2:
			return None, "Khong du step cho mode_2_capture"

		enemy_pt = steps[0].get("from", {})
		my_pt = steps[1].get("from", {})
		cmd = f"capture {enemy_pt.get('x_mm', 0):.1f} {enemy_pt.get('y_mm', 0):.1f} {my_pt.get('x_mm', 0):.1f} {my_pt.get('y_mm', 0):.1f}"
		return cmd, None

	if mode == "lcd":
		payload = "" if msg is None else str(msg)
		if payload:
			return f"lcd {payload}", None
		return "lcd", None

	return None, f"Mode khong ho tro: {mode}"


_global_ser = None


def close_serial():
	global _global_ser
	ser, _global_ser = _global_ser, None
	if ser is not None:
		try:
			ser.close()
		except Exception as exc:
			print(f"SERIAL: Loi dong cong: {exc}", flush=True)


def close_serial():
	global _global_ser
	ser, _global_ser = _global_ser, None
	if ser is not None:
		try:
			ser.close()
		except Exception as exc:
			print(f"SERIAL: Loi dong cong: {exc}", flush=True)

def send_command_to_arduino(
	command_data,
	arduino_port,
	arduino_baudrate,
	arduino_response_timeout_sec,
):
	global _global_ser
	try:
		serial_module = importlib.import_module("serial")
	except ModuleNotFoundError:
		return False, "Chua cai pyserial. Cai bang: pip install pyserial"

	command_text, err_msg = build_arduino_command_text(command_data)
	if err_msg:
		return False, err_msg

	try:
		if _global_ser is None:
			# Retry opening only: a failed write may already have reached the robot.
			for attempt in range(3):
				candidate = None
				try:
					candidate = serial_module.Serial(
						port=None, baudrate=arduino_baudrate,
						timeout=SERIAL_OPEN_TIMEOUT_SEC,
						write_timeout=SERIAL_WRITE_TIMEOUT_SEC,
						xonxoff=False, rtscts=False, dsrdtr=False,
					)
					candidate.port = arduino_port
					candidate.open()
					_global_ser = candidate
					break
				except (serial_module.SerialException, OSError) as open_error:
					if candidate is not None:
						try:
							candidate.close()
						except Exception:
							pass
					if attempt == 2:
						raise
					print(f"SERIAL: Khong mo duoc {arduino_port}: {open_error} | thu lai {attempt + 2}/3...", flush=True)
					time.sleep(1.0)
			time.sleep(SERIAL_BOOT_WAIT_SEC)
			# Opening an Uno resets it. Discard its boot banner before sending.
			_global_ser.reset_input_buffer()

		serial_line = f"{command_text}\n"
		encoded = serial_line.encode("ascii")
		written = _global_ser.write(encoded)
		if written != len(encoded):
			raise IOError(f"Chi ghi duoc {written}/{len(encoded)} byte")
		response = _read_serial_line(_global_ser, arduino_response_timeout_sec)
		mode = command_data.get("mode")
		expected = {"mode_1_move": "=== MOVE ===", "mode_2_capture": "=== CAPTURE ==="}.get(mode)
		if expected:
			deadline = time.monotonic() + arduino_response_timeout_sec
			lines = []
			while True:
				if response:
					lines.append(response)
					if response == expected:
						return True, f"Arduino da nhan lenh '{command_text}' | Phan hoi: {response}"
				remaining = deadline - time.monotonic()
				if remaining <= 0:
					break
				response = _read_serial_line(_global_ser, remaining)
			return False, (f"Da ghi lenh '{command_text}' nhung chua nhan '{expected}'. "
			               f"Phan hoi: {' | '.join(lines) or '(khong co)'}. "
			               "Trang thai chuyen dong chua ro; khong tu dong gui lai lenh.")

		if response:
			return True, f"Da gui lenh '{command_text}' | Phan hoi: {response}"
		return True, f"Da gui lenh '{command_text}'"
	except Exception as exc:
		if _global_ser is not None:
			_global_ser.close()
			_global_ser = None
		return False, f"Loi serial: {exc}"
