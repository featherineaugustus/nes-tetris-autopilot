"""Interactively label digit glyphs from a local emulator screenshot."""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("image", type=Path, help="local screenshot PNG; not uploaded or shared")
    parser.add_argument("--out", type=Path, default=Path("assets/digit_templates"))
    args = parser.parse_args()
    image = cv2.imread(str(args.image))
    if image is None:
        parser.error(f"could not read {args.image}")
    args.out.mkdir(parents=True, exist_ok=True)
    print("Select one clean HUD digit at a time. Enter its displayed digit in this console.")
    while True:
        rect = cv2.selectROI("Digit template selection (Esc finishes)", image,
                             showCrosshair=True, fromCenter=False)
        if rect[2] <= 0 or rect[3] <= 0:
            break
        x, y, w, h = map(int, rect)
        label = input("Digit label 0-9 (blank skips): ").strip()
        if label not in "0123456789" or len(label) != 1:
            continue
        cv2.imwrite(str(args.out / f"{label}.png"), image[y:y+h, x:x+w])
        print(f"Saved {label}.png")
    cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
