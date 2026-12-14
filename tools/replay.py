"""Print visual estimates for a folder of PNG frames (no emulator access)."""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2

from autopilot.config import AppConfig
from autopilot.tracker import infer_pose
from autopilot.vision import Vision


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()
    config = AppConfig.load(args.config)
    if not config.board:
        parser.error("config must contain a calibrated board ROI")
    vision = Vision(config.board, config.next_piece, config.hud,
                    str(config.vision.get("digit_templates", "assets/digit_templates")),
                    int(config.vision.get("min_cell_value", 72)),
                    expected_size=(
                        tuple(reversed(config.vision["calibration_client_size"]))
                        if len(config.vision.get("calibration_client_size", [])) == 2 else None
                    ))
    for path in sorted(args.folder.glob("*.png")):
        image = cv2.imread(str(path))
        if image is None:
            continue
        state = vision.recognize(image)
        print(path.name, "active=", infer_pose(state.active_cells),
              "next=", state.next_piece, "confidence=", round(state.confidence, 3),
              "occupied=", sum(map(sum, state.board.rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
