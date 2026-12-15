from __future__ import annotations

import argparse
from pathlib import Path

from .calibration import calibrate
from .config import AppConfig


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m autopilot")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("calibrate", "run"):
        p = sub.add_parser(command)
        p.add_argument("--config", default="config.yaml")
        if command == "run":
            p.add_argument("--dry-run", action="store_true")
            p.add_argument("--record", action="store_true", help="save an MP4 of each game under recordings/")
    args = parser.parse_args(argv)
    if args.command == "calibrate":
        base = Path("config.example.yaml")
        config = AppConfig.load(args.config) if Path(args.config).exists() else AppConfig.load(base)
        calibrate(config, args.config)
        return 0
    from .runner import run
    config_path = Path(args.config)
    if not config_path.exists():
        raise SystemExit(f"Config not found: {config_path}. Run python -m autopilot calibrate first.")
    run(AppConfig.load(config_path), args.dry_run, record_video=args.record)
    return 0
