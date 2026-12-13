from __future__ import annotations

import time

from .nes_rules import rotations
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
    last_focus_notice = 0.0
    pending_input: tuple[str, str, int, int, float] | None = None
    try:
        while not controller.stop.is_set():
            shot = capture.capture()
            state = vision.recognize(shot.image)
            pose = infer_pose(state.active_cells)
            if pose is None and sum(map(sum, state.board.rows)) >= 180:
                if not dry_run:
                    controller.release_all()
                print("Stopping: no moving piece is visible and the board estimate is nearly full")
                break
            if not safety.accept(shot.timestamp, state.confidence, shot.image):
                if not dry_run:
                    controller.release_all()
                if time.monotonic() - last_wait_notice >= 1.0:
                    occupied = sum(map(sum, state.board.rows))
                    print(f"Waiting: confidence={state.confidence:.2f}, need>={threshold:.2f}; "
                          f"active cells={len(state.active_cells)}, occupied={occupied}/200")
                    last_wait_notice = time.monotonic()
                time.sleep(.1)
                continue
            if not dry_run and not capture.is_focused(shot.window):
                controller.release_all()
                pending_input = None
                if time.monotonic() - last_focus_notice >= 1.0:
                    print("Waiting: focus the FCEUX window to allow controller input")
                    last_focus_notice = time.monotonic()
                time.sleep(.05)
                continue
            if pose and time.monotonic() - last_decision > .06:
                current, rotation, x, y = pose
                if pending_input is not None:
                    action, old_piece, old_rotation, old_x, sent_at = pending_input
                    if current != old_piece:
                        pending_input = None
                        safety.mismatch_count = 0
                    else:
                        reached = ((action == "left" and x == old_x - 1 and rotation == old_rotation)
                                   or (action == "right" and x == old_x + 1 and rotation == old_rotation)
                                   or (action == "rotate_a" and
                                       rotation == (old_rotation + 1) % len(rotations(current))))
                        if reached:
                            safety.mismatch_count = 0
                            pending_input = None
                        elif time.monotonic() - sent_at > .2:
                            if not safety.mismatch():
                                print("Stopping: three key taps did not match the observed piece movement")
                                break
                            pending_input = None
                placement = plan(state.board, current, state.next_piece, config.strategy,
                                 start=(rotation, x, y))
                if placement:
                    signature = (current, state.next_piece, rotation, x, y,
                                 placement.x, placement.y, placement.rotation, placement.route)
                    if signature != last_logged:
                        print(f"piece={current} next={state.next_piece} confidence={state.confidence:.2f} "
                              f"level={state.level} lines={state.lines} score={state.score} "
                              f"target=({placement.x},{placement.y}) r={placement.rotation} "
                              f"route={list(placement.route)} utility={placement.utility:.1f}")
                        last_logged = signature
                    last_decision = time.monotonic()
                    if not dry_run and pending_input is None:
                        # Make one corrective tap, then derive the pose again from pixels.
                        if placement.route:
                            action = placement.route[0]
                            if controller.press(action, shot.window):
                                pending_input = (action, current, rotation, x, time.monotonic())
                            else:
                                print(f"Input skipped for {action}: window focus lost or stop requested")
            time.sleep(max(0.0, 1.0 / max(1, config.capture_fps) - .003))
    except KeyboardInterrupt:
        pass
    finally:
        controller.close()
        capture.close()
        print("Autopilot stopped; injected keys released.")
