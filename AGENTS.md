# AGENTS.md

## Cursor Cloud specific instructions

### Project overview

CCR3 is a Chinese Chess (Xiangqi) robot project. The software side has three main Python modules under `software/`:
- **chess_engine** – Pikafish UCI integration and move validation (most complete module)
- **vision** – YOLOv8 piece detection + FEN export (requires camera + trained `.pt` model)
- **game_manager** – State machine entry point (mostly stubs/TODOs)

Firmware (Arduino/PlatformIO) lives in `firmware/` but is skeleton code.

### Python environment

- Python 3.12 virtual environment at `.venv/`.
- Activate with `source .venv/bin/activate`.
- Dependencies listed in `requirements.txt` (opencv-python, numpy, ultralytics, platformio).

### Pikafish chess engine

- The Pikafish binary and its NNUE network file (`pikafish.nnue`) must be present at `software/chess_engine/pikafish` and `software/chess_engine/pikafish.nnue`.
- These are **not** in the Git repo (binary is ~1MB, NNUE is ~49MB). They are built/downloaded during environment setup.
- To build Pikafish from source: `git clone --depth 1 https://github.com/official-pikafish/Pikafish.git /tmp/pikafish-build && cd /tmp/pikafish-build/src && make -j$(nproc) build ARCH=x86-64 && cp pikafish /workspace/software/chess_engine/pikafish`.
- NNUE download: `curl -L -o software/chess_engine/pikafish.nnue https://github.com/official-pikafish/Networks/releases/download/master-net/pikafish.nnue`.
- When launching Pikafish as a subprocess, set `cwd` to `software/chess_engine/` so the engine can find `pikafish.nnue` in the same directory.

### Running modules

- **Game Manager**: `python3 software/game_manager/main.py` (starts an infinite loop with TODO stubs; use Ctrl+C or timeout to stop)
- **Chess Engine standalone**: `cd software/chess_engine && python3 __init__.py` (interactive CLI that plays chess against Pikafish; note: the code hardcodes `pikafish.exe` as the binary name, which only works on Windows; on Linux, you need to either symlink or modify the path)
- **Vision/testpikafish2.py**: Requires a USB camera, trained YOLO `.pt` model, and X11 display—not runnable in headless cloud VMs

### Key gotchas

1. The chess engine code (`__init__.py`, `testpikafish2.py`) references `pikafish.exe` (Windows convention). On Linux the binary is just `pikafish`. A symlink `ln -s pikafish pikafish.exe` in `software/chess_engine/` allows the existing code to work unmodified.
2. `testpikafish2.py` requires OpenCV GUI (`cv2.imshow`, `cv2.namedWindow`), a live camera, and a trained YOLO model file. These are not available in headless environments.
3. The `.gitignore` excludes `*.pt` model files but does **not** exclude the `pikafish` binary or `pikafish.nnue`. Be careful not to accidentally commit them.
4. No automated tests exist yet (`tests/__init__.py` is a placeholder).
5. No linter configuration exists in the repo. The CONTRIBUTING.md mentions PEP 8 compliance for Python.
