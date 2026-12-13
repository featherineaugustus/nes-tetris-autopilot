from __future__ import annotations

import time

from .capture import FceuxCapture
from .config import AppConfig
from .controller import SafeController
from .planner import plan
from .safety import SafetyMonitor
from .tracker import infer_pose
from .vision import Vision


def run(config: AppConfig, dry_run: bool = False) -> None:
    if config.board is None:
        raise RuntimeError("No board ROI configured. Run: python -m autopilot calibrate --config config.yaml")
    capture = FceuxCapture(config.window_title_contains)
    vision = Vision(config.board, config.next_piece, config.hud,
                    str(config.vision.get("digit_templates", "assets/digit_templates")))
    threshold = float(config.vision.get("confidence_threshold", .72))
    safety = SafetyMonitor(confidence_threshold=threshold)
    controller = SafeController(config.keys, config.stop_key)
    controller.start()
    print("Visual-only autopilot running. Focus FCEUX; press ESC to stop.")
    last_decision = 0.0
    last_logged = None
    last_wait_notice = 0.0
    try:
        while not controller.stop.is_set():
            shot = capture.capture()
            state = vision.recognize(shot.image)
            pose = infer_pose(state.active_cells)
            if not safety.accept(shot.timestamp, state.confidence, shot.image):
                if not dry_run:
                    controller.release_all()
                if time.monotonic() - last_wait_notice >= 1.0:
                    print(f"Waiting: confidence={state.confidence:.2f}, need>={threshold:.2f}")
                    last_wait_notice = time.monotonic()
                time.sleep(.1)
                continue
            if not dry_run and not capture.is_focused(shot.window):
                controller.release_all()
                time.sleep(.05)
                continue
            if pose and time.monotonic() - last_decision > .06:
                current, rotation, x, y = pose
                placement = plan(state.board, current, state.next_piece, config.strategy,
                                 start=(rotation, x, y))
                if placement:
                    signature = (current, state.next_piece, rotation, x, y,
                                 placement.x, placement.y, placement.rotation)
                    if signature != last_logged:
                        print(f"piece={current} next={state.next_piece} confidence={state.confidence:.2f} "
                              f"level={state.level} lines={state.lines} score={state.score} "
                              f"target=({placement.x},{placement.y}) r={placement.rotation} "
                              f"utility={placement.utility:.1f}")
                        last_logged = signature
                    last_decision = time.monotonic()
                    if not dry_run:
                        # Make one corrective tap, then derive the pose again from pixels.
                        if placement.route:
                            controller.press(placement.route[0], shot.window)
            time.sleep(max(0.0, 1.0 / max(1, config.capture_fps) - .003))
    except KeyboardInterrupt:
        pass
    finally:
        controller.close()
        capture.close()
        print("Autopilot stopped; injected keys released.")
