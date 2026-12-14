from __future__ import annotations

from pathlib import Path

import cv2

from .capture import FceuxCapture
from .config import AppConfig, ROI


def calibrate(config: AppConfig, output: str | Path) -> None:
    capture = FceuxCapture(config.window_title_contains)
    try:
        frame = capture.capture().image
        monitor = capture.screen.monitors[0]
    finally:
        capture.close()
    config.vision["calibration_client_size"] = [int(frame.shape[1]), int(frame.shape[0])]
    title = "FCEUX calibration"
    cv2.namedWindow(title, cv2.WINDOW_NORMAL)
    cv2.imshow(title, frame)
    scale = min(1.0, (monitor["width"] - 80) / frame.shape[1],
                (monitor["height"] - 100) / frame.shape[0])
    cv2.resizeWindow(title, max(1, int(frame.shape[1] * scale)),
                     max(1, int(frame.shape[0] * scale)))
    cv2.waitKey(1)
    print("Drag a box, then press ENTER or SPACE to confirm. Press ESC or C to cancel/skip. "
          "The window's X button does not work during selection.")
    rect = cv2.selectROI(title, frame, showCrosshair=True, fromCenter=False)
    if rect[2] <= 0 or rect[3] <= 0:
        cv2.destroyAllWindows()
        raise RuntimeError("Board calibration was cancelled")
    config.board = ROI(*(int(v) for v in rect))
    next_rect = cv2.selectROI(title, frame, showCrosshair=True, fromCenter=False)
    if next_rect[2] > 0 and next_rect[3] > 0:
        config.next_piece = ROI(*(int(v) for v in next_rect))
    hud_rois = {}
    for name in ("score", "level", "lines"):
        rect = cv2.selectROI(f"Select {name} digits only (Cancel to skip)", frame,
                             showCrosshair=True, fromCenter=False)
        if rect[2] > 0 and rect[3] > 0:
            hud_rois[name] = ROI(*(int(v) for v in rect))
    config.hud = hud_rois
    cv2.destroyAllWindows()
    config.save(output)
    print(f"Saved ROIs to {output}. Verify the board covers exactly 10 columns by 20 visible rows.")
