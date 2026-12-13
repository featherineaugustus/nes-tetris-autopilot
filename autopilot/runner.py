from __future__ import annotations

import time
from dataclasses import replace

from .nes_rules import gravity_frames, rotations
from .capture import FceuxCapture
from .config import AppConfig
from .controller import SafeController
from .planner import Placement, _route, plan
from .safety import SafetyMonitor
from .tracker import infer_pose
from .vision import Vision


def next_action(route: tuple[str, ...], current_y: int, landing_y: int) -> str | None:
    """Choose one correction, or soft-drop once the planned column is aligned."""
    if route:
        return route[0]
    return "down" if current_y < landing_y else None


def input_timing(level: int | None) -> tuple[float, float]:
    """Return key hold and decision intervals scaled to NES gravity speed."""
    frames = gravity_frames(max(0, level or 0))
    hold = min(.045, max(1 / 60, frames / 120))
    return hold, min(.06, hold)


def action_reached(action: str, piece: str, before: tuple[int, int, int],
                   after: tuple[int, int, int]) -> bool:
    """Confirm a tap against observed (rotation, x, y) poses."""
    old_rotation, old_x, old_y = before
    rotation, x, y = after
    rotation_count = len(rotations(piece))
    return (
        (action == "left" and x == old_x - 1 and rotation == old_rotation)
        or (action == "right" and x == old_x + 1 and rotation == old_rotation)
        or (action == "rotate_a" and rotation == (old_rotation + 1) % rotation_count)
        or (action == "rotate_b" and rotation == (old_rotation - 1) % rotation_count)
        or (action == "down" and x == old_x and rotation == old_rotation and y > old_y)
    )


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
    last_full_board_notice = 0.0
    last_focus_notice = 0.0
    last_capture_notice = 0.0
    last_planner_notice = 0.0
    pending_input: tuple[str, str, int, int, int, float] | None = None
    blocked_pose: tuple[str, int, int, int] | None = None
    goal: Placement | None = None
    goal_piece: str | None = None
    last_pose: tuple[str, int, int, int] | None = None
    missing_piece_frames = 0
    try:
        while not controller.stop.is_set():
            try:
                shot = capture.capture()
            except Exception as error:
                controller.release_all()
                pending_input = None
                now = time.monotonic()
                if now - last_capture_notice >= 2.0:
                    print(f"Waiting for FCEUX screen capture ({type(error).__name__}: {error}); "
                          "retrying. Press ESC to exit.")
                    last_capture_notice = now
                time.sleep(.5)
                continue
            state = vision.recognize(shot.image)
            pose = infer_pose(state.active_cells)
            if pose is None:
                missing_piece_frames += 1
                if missing_piece_frames >= 8:
                    goal = None
                    goal_piece = None
                    last_pose = None
            else:
                missing_piece_frames = 0
                current_piece, _, _, current_y = pose
                if goal is not None and (current_piece != goal_piece or
                                         (last_pose is not None and current_y < last_pose[3] - 2)):
                    goal = None
                    goal_piece = None
                last_pose = pose
            if pending_input is not None and pose is None:
                action, _, _, _, _, sent_at = pending_input
                if action == "down" and time.monotonic() - sent_at > .15:
                    pending_input = None
                    safety.mismatch_count = 0
            if pose is None and sum(map(sum, state.board.rows)) >= 180:
                if not dry_run:
                    controller.release_all()
                now = time.monotonic()
                if now - last_full_board_notice >= 2.0:
                    print("Waiting: no moving piece is visible and the board looks full; "
                          "start or restart a game to resume. Press ESC to exit.")
                    last_full_board_notice = now
                time.sleep(.5)
                continue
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
            hold_seconds, decision_interval = input_timing(state.level)
            if pose and time.monotonic() - last_decision > decision_interval:
                current, rotation, x, y = pose
                if blocked_pose is not None:
                    if pose == blocked_pose:
                        time.sleep(max(0.0, 1.0 / max(1, config.capture_fps) - .003))
                        continue
                    blocked_pose = None
                if pending_input is not None:
                    action, old_piece, old_rotation, old_x, old_y, sent_at = pending_input
                    if current != old_piece:
                        pending_input = None
                        safety.mismatch_count = 0
                    else:
                        reached = action_reached(action, current,
                                                 (old_rotation, old_x, old_y),
                                                 (rotation, x, y))
                        if reached:
                            safety.mismatch_count = 0
                            pending_input = None
                        elif time.monotonic() - sent_at > .2:
                            if not safety.mismatch():
                                blocked_pose = (current, rotation, x, y)
                                safety.mismatch_count = 0
                                print("Input not confirmed after three taps; pausing until the visible piece moves")
                            pending_input = None
                try:
                    if goal is None:
                        goal = plan(state.board, current, state.next_piece, config.strategy,
                                    start=(rotation, x, y))
                        goal_piece = current if goal is not None else None
                    if goal is not None:
                        route = _route(state.board, current, (rotation, x, y),
                                       (goal.rotation, goal.x))
                        if route is None:
                            goal = plan(state.board, current, state.next_piece, config.strategy,
                                        start=(rotation, x, y))
                            goal_piece = current if goal is not None else None
                            route = goal.route if goal is not None else None
                        placement = replace(goal, route=route) if goal is not None and route is not None else None
                    else:
                        placement = None
                except Exception as error:
                    controller.release_all()
                    pending_input = None
                    now = time.monotonic()
                    if now - last_planner_notice >= 2.0:
                        print(f"Waiting after an invalid visual plan ({type(error).__name__}: {error}); "
                              "retrying from the next frame. Press ESC to exit.")
                        last_planner_notice = now
                    time.sleep(.1)
                    continue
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
                        # Correct horizontal/rotation first; soft-drop only when aligned.
                        action = next_action(placement.route, y, placement.y)
                        if action:
                            if controller.press(action, shot.window, hold_seconds):
                                pending_input = (action, current, rotation, x, y, time.monotonic())
                            else:
                                print(f"Input skipped for {action}: window focus lost or stop requested")
            time.sleep(max(0.0, 1.0 / max(1, config.capture_fps) - .003))
    except KeyboardInterrupt:
        pass
    finally:
        controller.close()
        capture.close()
        print("Autopilot stopped; injected keys released.")
