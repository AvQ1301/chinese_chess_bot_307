"""Standalone simulation/debug listener polling JSON commands and writing robot state."""

import json
import os
import time

from config import ROBOT_COMMAND_PATH

COMMAND_FILE = ROBOT_COMMAND_PATH
STATE_FILE = "robot_state.json"
POLL_INTERVAL_SEC = 0.2


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None
    except json.JSONDecodeError:
        # File may be in the middle of update; retry next cycle.
        return None


def write_state(data):
    tmp = f"{STATE_FILE}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_FILE)


def execute_step(step):
    step_name = step.get("step", "unknown")
    start = step.get("from", {})
    end = step.get("to", {})

    print(f"[ROBOT] Step: {step_name}")
    print(f"        FROM {start.get('label')} -> X={start.get('x_mm')} Y={start.get('y_mm')}")
    print(f"        TO   {end.get('label')} -> X={end.get('x_mm')} Y={end.get('y_mm')}")

    # TODO: Thay bằng điều khiển phần cứng thật:
    # 1) move_to(start.x_mm, start.y_mm)
    # 2) gripper_close()
    # 3) move_to(end.x_mm, end.y_mm)
    # 4) gripper_open()
    time.sleep(0.2)
    return True


def execute_command(command):
    command_id = command.get("command_id", "unknown")
    mode = command.get("mode", "unknown")
    steps = command.get("steps", [])

    write_state({
        "command_id": command_id,
        "mode": mode,
        "state": "running",
        "current_step": 0,
        "total_steps": len(steps),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })

    for idx, step in enumerate(steps, start=1):
        ok = execute_step(step)
        if not ok:
            write_state({
                "command_id": command_id,
                "mode": mode,
                "state": "error",
                "current_step": idx,
                "total_steps": len(steps),
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            })
            return False

        write_state({
            "command_id": command_id,
            "mode": mode,
            "state": "running",
            "current_step": idx,
            "total_steps": len(steps),
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })

    write_state({
        "command_id": command_id,
        "mode": mode,
        "state": "done",
        "current_step": len(steps),
        "total_steps": len(steps),
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    return True


def main():
    print("[ROBOT] Dang cho lenh tu robot_command.json ...")
    last_command_id = None

    while True:
        cmd = read_json(COMMAND_FILE)
        if not cmd:
            time.sleep(POLL_INTERVAL_SEC)
            continue

        command_id = cmd.get("command_id")
        if not command_id:
            # Fallback cho file cu khong co command_id.
            command_id = f"legacy_{cmd.get('move_uci', 'none')}"

        if command_id == last_command_id:
            time.sleep(POLL_INTERVAL_SEC)
            continue

        print(f"[ROBOT] Nhan lenh moi: {command_id} | mode={cmd.get('mode')}")
        execute_command(cmd)
        last_command_id = command_id
        time.sleep(POLL_INTERVAL_SEC)


if __name__ == "__main__":
    main()
