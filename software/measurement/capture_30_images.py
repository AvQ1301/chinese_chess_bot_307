"""Preview a camera, then sample 30 frames over 10 seconds (SPACE to start)."""
import argparse
import csv
from datetime import datetime
from pathlib import Path
import time

import cv2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--camera-index', type=int, default=None, help='Chon thu cong thay cho ten camera')
    parser.add_argument('--camera-name', default='DFx 61BUC02')
    parser.add_argument('--list-cameras', action='store_true')
    parser.add_argument('--count', type=int, default=30)
    parser.add_argument('--duration', type=float, default=10.0)
    parser.add_argument('--width', type=int, default=2048)
    parser.add_argument('--height', type=int, default=1536)
    parser.add_argument('--preview-scale', type=float, default=0.5)
    parser.add_argument('--settings', action='store_true', help='Mo bang thuoc tinh driver camera')
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent / 'captured_images')
    args = parser.parse_args()
    if args.count < 1 or not 0 < args.duration < float('inf'):
        parser.error('count va duration phai lon hon 0, duration phai huu han')
    if args.width < 1 or args.height < 1 or not 0 < args.preview_scale <= 1:
        parser.error('width/height phai duong; preview-scale trong khoang (0, 1]')

    camera_index = args.camera_index
    if args.list_cameras or camera_index is None:
        try:
            from cv2_enumerate_cameras import enumerate_cameras
        except ImportError:
            raise RuntimeError('Can cai thu vien: python -m pip install cv2-enumerate-cameras') from None
        cameras = list(enumerate_cameras(cv2.CAP_DSHOW))
        for camera in cameras:
            print(f'[{camera.index}] {camera.name}')
        if args.list_cameras:
            if not cameras:
                print('Khong tim thay camera DirectShow. Kiem tra driver.')
            return
        matches = [camera for camera in cameras if args.camera_name.casefold() in camera.name.casefold()]
        if len(matches) != 1:
            raise RuntimeError(f'Can dung 1 camera khop ten "{args.camera_name}", tim thay {len(matches)}. '
                               'Kiem tra driver hoac dung --camera-name voi ten trong danh sach.')
        camera_index = matches[0].index
        print(f'Da chon: {matches[0].name}')
    cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
    frames = []
    started = None
    interval = args.duration / args.count
    window = 'Camera - SPACE: chup | Q/ESC: thoat'
    try:
        if not cap.isOpened():
            raise RuntimeError('Khong mo duoc camera. Dong IC Capture va thu --camera-index 0, 1 hoac 2.')
        if args.width:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
        if args.height:
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
        # DirectShow negotiates the source pixel format; OpenCV returns BGR
        # color frames. Do not claim that RGB32 was selected by the driver.
        cap.set(cv2.CAP_PROP_CONVERT_RGB, 1)
        if args.settings:
            cap.set(cv2.CAP_PROP_SETTINGS, 1)
        reported_format = False
        print('Nhan SPACE trong cua so camera de bat dau. Q/ESC de thoat.')
        print('Anh duoc giu trong RAM trong luc chup, sau do moi luu PNG.')
        while True:
            ok, frame = cap.read()
            now = time.perf_counter()
            if not ok or frame is None:
                raise RuntimeError('Khong nhan duoc anh. Kiem tra ket noi va driver camera.')
            if not reported_format:
                height, width = frame.shape[:2]
                print(f'Anh thuc te: {width}x{height}; xem truoc: {args.preview_scale * 100:g}%.')
                print('OpenCV nhan anh mau BGR; khong xac nhan dinh dang nguon RGB32 cua driver.')
                if (width, height) != (args.width, args.height):
                    raise RuntimeError(f'Driver tra ve {width}x{height}, khong dung '
                                       f'{args.width}x{args.height}. Kiem tra dinh dang camera.')
                reported_format = True
            if started is not None:
                elapsed = now - started
                if elapsed > args.duration:
                    print(f'HET {args.duration:g}s: chup duoc {len(frames)}/{args.count} anh. '
                          'Camera/PC khong cung cap anh kip toc do yeu cau.')
                    break
                # A late frame must not abort the run. Sample only a newly read
                # frame, at most once per read; never duplicate it to fill slots.
                target = started + len(frames) * interval
                if now >= target:
                    frames.append((elapsed, frame.copy()))
                    print(f'Chup {len(frames):02d}/{args.count}: {elapsed:.3f} s')
                    if len(frames) == args.count:
                        print(f'HOAN TAT: {args.count} anh trong {elapsed:.3f}s. Dang luu PNG...')
                        break
            preview = cv2.resize(frame, None, fx=args.preview_scale, fy=args.preview_scale,
                                 interpolation=cv2.INTER_AREA)
            label = 'SPACE: START' if started is None else f'{len(frames)}/{args.count}  {now - started:.1f}s'
            cv2.putText(preview, label, (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            cv2.imshow(window, preview)
            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord('q')) or cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1:
                break
            if key == 32 and started is None:
                started = time.perf_counter()
    finally:
        cap.release()
        cv2.destroyAllWindows()
        if frames:
            folder = args.output.resolve() / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
            folder.mkdir(parents=True, exist_ok=False)
            with (folder / 'capture_times.csv').open('w', newline='', encoding='utf-8') as handle:
                writer = csv.writer(handle)
                writer.writerow(['filename', 'elapsed_seconds'])
                for index, (elapsed, frame) in enumerate(frames, 1):
                    name = f'image_{index:03d}.png'
                    ok, encoded = cv2.imencode('.png', frame)
                    if not ok:
                        raise RuntimeError(f'Khong ma hoa duoc {name}')
                    (folder / name).write_bytes(encoded.tobytes())
                    writer.writerow([name, f'{elapsed:.6f}'])
            print(f'Da luu {len(frames)}/{args.count} anh tai: {folder}')
        else:
            print('Chua chup anh nao.')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, cv2.error) as error:
        print(f'LOI: {error}')
        raise SystemExit(1)
