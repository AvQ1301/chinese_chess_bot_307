"""Unified CLI dispatcher for CCR3 runtime modes (play, measure, accuracy, suction)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def main(argv=None):
    """Route CCR3 invocation to the requested gameplay or measurement entrypoint."""
    parser = argparse.ArgumentParser(description="CCR3 - Chinese Chess Robot Launcher")
    parser.add_argument(
        "--mode",
        choices=("play", "measure", "accuracy", "suction"),
        default="play",
        help="Che do chay: play (choi co), measure (choi + do giac hut), accuracy (do sai so quan), suction (do giac hut don le)",
    )
    args, remaining = parser.parse_known_args(argv)

    if args.mode == "play":
        from software.game_manager.play_robot import main as play_main

        sys.argv = [sys.argv[0], *remaining]
        play_main()
        return 0
    if args.mode == "measure":
        from software.game_manager.play_and_measure import main as measure_main

        return measure_main(remaining)
    if args.mode == "accuracy":
        from software.measurement.piece_accuracy import main as accuracy_main

        sys.argv = [sys.argv[0], *remaining]
        accuracy_main()
        return 0
    if args.mode == "suction":
        from software.measurement.measure_suction_error import main as suction_main

        return suction_main(remaining)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
