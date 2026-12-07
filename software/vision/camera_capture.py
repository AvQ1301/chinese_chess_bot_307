"""Open a configured camera and verify that it supplies frames."""
import os
import time

import cv2


def open_camera(index, warmup_seconds=3.0):
    backends = [("DirectShow", cv2.CAP_DSHOW), ("MSMF", cv2.CAP_MSMF)] if os.name == "nt" else []
    backends.append(("AUTO", cv2.CAP_ANY))
    for name, backend in backends:
        print(f"CAMERA: thu index={index}, backend={name}", flush=True)
        cap = cv2.VideoCapture(index, backend)
        accepted = False
        try:
            if not cap.isOpened():
                continue
            deadline = time.monotonic() + warmup_seconds
            while time.monotonic() < deadline:
                ok, frame = cap.read()
                if ok and frame is not None and frame.size:
                    accepted = True
                    print(f"CAMERA: da nhan anh {frame.shape[1]}x{frame.shape[0]} ({name})", flush=True)
                    return cap
                time.sleep(0.05)
        finally:
            if not accepted:
                cap.release()
    raise RuntimeError(
        f"Khong doc duoc camera index={index}. Mo Iriun tren PC va dien thoai, "
        "kiem tra PC da co hinh; dong ung dung khac dung camera. "
        "Neu sai thiet bi, thu --camera-index 1 (hoac 2)."
    )
