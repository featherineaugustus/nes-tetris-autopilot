from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .calibration import calibrate
from .config import AppConfig


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _resource(name: str) -> Path:
    bundle_dir = Path(getattr(sys, "_MEIPASS", _app_dir()))
    return bundle_dir / name


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(line_buffering=True)
    parser = argparse.ArgumentParser(description="Launch the visual NES Tetris autopilot")
    parser.add_argument("--dry-run", action="store_true", help="show decisions without sending game input")
    parser.add_argument("--calibrate", action="store_true", help="select the board and screen regions, then exit")
    parser.add_argument("--config", type=Path, help="configuration path (defaults beside the executable)")
    args = parser.parse_args(argv)

    app_dir = _app_dir()
    os.chdir(app_dir)
    config_path = (args.config if args.config and args.config.is_absolute()
                   else app_dir / args.config if args.config else app_dir / "config.yaml")
    if config_path.exists():
        config = AppConfig.load(config_path)
    else:
        example = _resource("config.example.yaml")
        if not example.exists():
            raise SystemExit(f"Missing {config_path} and bundled config.example.yaml")
        config = AppConfig.load(example)

    if args.calibrate or not config_path.exists() or config.board is None:
        print("Select the playfield and preview/HUD regions in the calibration windows.")
        calibrate(config, config_path)
        if args.calibrate:
            return 0

    from .runner import run
    run(config, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"NES Tetris Autopilot could not start: {error}", file=sys.stderr)
        if getattr(sys, "frozen", False):
            input("Press Enter to close this window...")
        raise SystemExit(1)
