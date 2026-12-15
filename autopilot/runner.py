from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from threading import Event

import cv2

from .nes_rules import HYPERTAP_FRAMES, Board, correction_pose, gravity_frames
from .capture import FceuxCapture
from .config import AppConfig
from .controller import SafeController
from .gameplay import BoardContinuity, GameplayGate, has_playfield
from .planner import Placement, plan, route_to_landing
from .recording import GameRecording
from .safety import SafetyMonitor
from .stats import ClearCounter, PlayerStats
from .tracker import infer_pose
from .vision import Vision
from .weights import BASELINE, WEIGHTS_FILE, BoardWeights


def next_action(route: tuple[str, ...], current_y: int, landing_y: int) -> str | None:
    """Choose one correction, or soft-drop once the planned column is aligned."""
    if route:
        return route[0]
    return "down" if current_y < landing_y else None


def next_actions(route: tuple[str, ...], current_y: int, landing_y: int,
                 max_hyper_taps: int = 5) -> tuple[str, ...]:
    """Batch same-direction taps; stop the burst before a rotation or turn."""
    if route and route[0] == "wait":
        return ()
    if route and route[0] in ("left", "right"):
        direction = route[0]
        count = 0
        for action in route:
            if action != direction or count >= max_hyper_taps:
                break
            count += 1
        return (direction,) * count
    if route:
        return (route[0],)
    action = next_action((), current_y, landing_y)
    return (action,) if action else ()


def next_sequence(route: tuple[str, ...], current_y: int, landing_y: int,
                  level: int | None) -> tuple[str, ...]:
    """Return the route prefix that fits before gravity lands the piece (hypertap rate)."""
    prefix = []
    for action in route:
        if action == "wait":
            break
        prefix.append(action)
    rows = max(1, landing_y - current_y)
    budget = max(1, gravity_frames(max(0, level or 0)) * rows // HYPERTAP_FRAMES - 1)
    return tuple(prefix[:budget])


def sequence_reached(actions: tuple[str, ...], piece: str, before: tuple[int, int, int],
                     after: tuple[int, int, int]) -> bool:
    """Confirm the rotation and column after an open-loop route (gravity moves y freely)."""
    pose = before
    for action in actions:
        pose = correction_pose(piece, pose, action)
    return after[:2] == pose[:2] and after[2] >= before[2]


def input_timing(level: int | None) -> tuple[float, float]:
    """Return key hold and decision intervals scaled to NES gravity speed."""
    frames = gravity_frames(max(0, level or 0))
    hold = min(.045, max(1 / 60, frames / 120))
    return hold, min(.06, hold)


def action_reached(action: str | tuple[str, ...], piece: str, before: tuple[int, int, int],
                   after: tuple[int, int, int]) -> bool:
    """Confirm one tap or a same-direction burst against the observed pose."""
    old_rotation, old_x, old_y = before
    rotation, x, y = after
    actions = (action,) if isinstance(action, str) else action
    if actions and all(item == actions[0] for item in actions):
        direction = actions[0]
        if direction in ("left", "right"):
            delta = len(actions) * (-1 if direction == "left" else 1)
            return x == old_x + delta and rotation == old_rotation
    if len(actions) != 1:
        return False
    action = actions[0]
    if action.endswith(("rotate_a", "rotate_b")):
        expected = correction_pose(piece, before, action)
        return (rotation, x) == expected[:2] and y >= expected[2]
    return action == "down" and x == old_x and rotation == old_rotation and y > old_y


def run(config: AppConfig, dry_run: bool = False, *, stop: Event | None = None,
        publish: Callable[[PlayerStats], None] | None = None, record_video: bool = False, record_audio: bool = False) -> None:
    if config.board is None:
        raise RuntimeError("No board ROI configured. Run: python -m autopilot calibrate --config config.yaml")
    weights_path = config.directory / WEIGHTS_FILE
    weights = BASELINE
    if config.strategy == "level29" and weights_path.exists():
        weights = BoardWeights.load(weights_path)
        print(f"Using learned board weights from {weights_path}")
    capture = FceuxCapture(config.window_title_contains)
    vision = Vision(config.board, config.next_piece, config.hud,
                    str(config.vision.get("digit_templates", "assets/digit_templates")),
                    int(config.vision.get("min_cell_value", 72)),
                    expected_size=(
                        tuple(reversed(config.vision["calibration_client_size"]))
                        if len(config.vision.get("calibration_client_size", [])) == 2 else None
                    ))
    threshold = float(config.vision.get("confidence_threshold", .72))
    safety = SafetyMonitor(confidence_threshold=threshold)
    controller = SafeController(config.keys, config.stop_key)
    if stop is not None:
        controller.stop = stop
    controller.start()
    print("Visual-only autopilot running. Focus FCEUX; press ESC to stop.")
    last_decision = 0.0
    last_logged = None
    last_wait_notice = 0.0
    last_full_board_notice = 0.0
    last_capture_notice = 0.0
    last_planner_notice = 0.0
    pending_input: tuple[tuple[str, ...], str, int, int, int, float] | None = None
    blocked_pose: tuple[str, int, int, int] | None = None
    goal: Placement | None = None
    goal_piece: str | None = None
    goal_board: Board | None = None
    last_pose: tuple[str, int, int, int] | None = None
    missing_piece_frames = 0
    replay = None
    counter = ClearCounter()
    gameplay = GameplayGate()
    continuity = BoardContinuity()
    was_playfield = False
    stats = PlayerStats("Waiting for FCEUX")
    ended = False
    recording: GameRecording | None = None

    def report(status: str, **data: object) -> None:
        nonlocal stats
        if publish is not None:
            updated = replace(stats, status=status, **data)
            if updated != stats:
                stats = updated
                publish(stats)

    def record(event: str, **data: object) -> None:
        if replay is not None:
            replay.write(json.dumps({"event": event, "time": time.monotonic(), **data}) + chr(10))

    def finish_video() -> None:
        nonlocal recording
        if recording is not None:
            recording.finish()
            if recording.error:
                report(stats.status, recording=f"Recording failed: {recording.error}")
            elif recording.path:
                report(stats.status, recording=f"Saved {recording.path.name}")
            recording = None

    try:
        if record_video:
            report(stats.status, recording="Video armed · Start a game in FCEUX")
        if config.record_games and not dry_run:
            replays = config.directory / "replays"
            replays.mkdir(exist_ok=True)
            filename = datetime.now().strftime("play-%Y%m%d-%H%M%S-%f.jsonl")
            replay = (replays / filename).open("x", encoding="utf-8", buffering=1)
            record("start", strategy=config.strategy, weights=vars(weights))
        last_debug_shot = 0.0
        debug_shots = 0
        periods: list[float] = []
        capture_ms: list[float] = []
        vision_ms: list[float] = []
        previous_start: float | None = None
        while not controller.stop.is_set():
            capture_started = time.monotonic()
            if previous_start is not None:
                periods.append(capture_started - previous_start)
            previous_start = capture_started
            if len(periods) >= 240:
                # Loop timing for replays: a period well above 1/60 s means the bot is missing frames.
                ordered = sorted(periods)
                record("timing", loops=len(periods), mean_ms=1000 * sum(periods) / len(periods),
                       p95_ms=1000 * ordered[int(len(ordered) * .95)], max_ms=1000 * ordered[-1],
                       over_50ms=sum(p > .05 for p in periods),
                       capture_ms=sum(capture_ms) / max(1, len(capture_ms)),
                       vision_ms=sum(vision_ms) / max(1, len(vision_ms)))
                periods.clear(); capture_ms.clear(); vision_ms.clear()
            try:
                shot = capture.capture()
                capture_ms.append(1000 * (time.monotonic() - capture_started))
            except Exception as error:
                if recording is not None:
                    recording.pause()
                report("Waiting for FCEUX")
                controller.release_all()
                gameplay.reset()
                continuity.reset()
                vision.reset()
                goal = goal_piece = last_pose = pending_input = blocked_pose = None
                now = time.monotonic()
                if now - last_capture_notice >= 2.0:
                    print(f"Waiting for FCEUX screen capture ({type(error).__name__}: {error}); "
                          "retrying. Press ESC to exit.")
                    last_capture_notice = now
                time.sleep(.5)
                continue
            focused = dry_run or capture.is_focused(shot.window)
            playfield = has_playfield(shot.image, config.board)
            if not playfield or not focused:
                if recording is not None:
                    recording.pause()
                controller.release_all()
                gameplay.reset()
                continuity.reset()
                if was_playfield:
                    vision.reset()
                was_playfield = False
                goal = goal_piece = last_pose = pending_input = blocked_pose = None
                report("Start a game in FCEUX" if focused else "Focus FCEUX to resume")
                controller.stop.wait(.03)
                continue
            was_playfield = True
            vision_started = time.monotonic()
            state = vision.recognize(shot.image)
            vision_ms.append(1000 * (time.monotonic() - vision_started))
            pose = infer_pose(state.active_cells)
            if state.game_over:
                continuity.reset()
            elif pose is not None and state.confidence >= threshold and not continuity.accept(pose, state.board):
                pose = None
            armed = gameplay.accept(True, pose if state.confidence >= threshold else None,
                                    state.board, game_over=state.game_over)
            if record_video and armed and recording is None:
                recording = GameRecording(config.directory / "recordings", with_audio=record_audio)
                report(stats.status, recording="Recording gameplay")
            if recording is not None:
                recording.offer(shot.image)
                if recording.error or state.game_over:
                    finish_video()
                    if not state.game_over:
                        record_video = False
            if state.game_over:
                ended = True
                report("Game over · Start a new game in FCEUX")
            elif armed and pose is not None:
                if ended:
                    counter.reset()
                    ended = False
                lines_cleared = counter.observe(state.board, pose[0])
                if lines_cleared:
                    record("clear", lines=lines_cleared, counts=counter.clears)
                report("Playing" if not dry_run else "Watching",
                       level=state.level, score=state.score, lines=state.lines,
                       clears=tuple(counter.clears), piece=pose[0], next_piece=state.next_piece,
                       confidence=state.confidence)
            else:
                report("Waiting for a falling piece", confidence=state.confidence)
            if pose is None:
                missing_piece_frames += 1
                if missing_piece_frames >= 8:
                    goal = None
                    goal_piece = None
                    last_pose = None
            else:
                missing_piece_frames = 0
                current_piece, _, _, current_y = pose
                if goal is not None and (current_piece != goal_piece or state.board != goal_board or
                                         (last_pose is not None and current_y < last_pose[3] - 2)):
                    record("piece_change", last_seen=last_pose, next_pose=pose,
                           board=state.board.rows, lines=state.lines)
                    goal = None
                    goal_piece = None
                    pending_input = None
                last_pose = pose
            if pending_input is not None and pose is None:
                actions, _, _, _, _, sent_at = pending_input
                if actions == ("down",) and time.monotonic() - sent_at > .15:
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
                if pose is None and replay is not None and sum(map(sum, state.board.rows)) >= 40 \
                        and time.monotonic() - last_debug_shot >= 1.0 and debug_shots < 12:
                    # Keep a few frames where the piece is lost so vision failures can be diagnosed offline.
                    cv2.imwrite(str(config.directory / "replays" / f"lost-{datetime.now():%H%M%S-%f}.png"), shot.image)
                    last_debug_shot = time.monotonic(); debug_shots += 1
                if time.monotonic() - last_wait_notice >= 1.0:
                    occupied = sum(map(sum, state.board.rows))
                    print(f"Waiting: confidence={state.confidence:.2f}, need>={threshold:.2f}; "
                          f"active cells={len(state.active_cells)}, occupied={occupied}/200")
                    last_wait_notice = time.monotonic()
                controller.stop.wait(.008 if gameplay.armed else .025)
                continue
            if not armed:
                controller.release_all()
                controller.stop.wait(.01)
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
                    actions, old_piece, old_rotation, old_x, old_y, sent_at = pending_input
                    if current != old_piece:
                        pending_input = None
                        safety.mismatch_count = 0
                    else:
                        if len(set(actions)) > 1 or "+" in actions[0]:
                            reached = sequence_reached(actions, current, (old_rotation, old_x, old_y),
                                                       (rotation, x, y))
                        else:
                            reached = action_reached(actions, current,
                                                     (old_rotation, old_x, old_y),
                                                     (rotation, x, y))
                        if reached:
                            record("confirmed", actions=actions, pose=pose,
                                   latency=time.monotonic() - sent_at)
                            safety.mismatch_count = 0
                            pending_input = None
                        elif time.monotonic() - sent_at > (.05 if state.level is not None
                                                           and state.level >= 19 else .2):
                            record("unconfirmed", actions=actions, pose=pose,
                                   latency=time.monotonic() - sent_at)
                            if not safety.mismatch():
                                blocked_pose = (current, rotation, x, y)
                                safety.mismatch_count = 0
                                print("Input not confirmed after three taps; pausing until the visible piece moves")
                            pending_input = None
                if pending_input is not None:
                    controller.stop.wait(.003)
                    continue
                try:
                    route = None
                    if goal is not None:
                        route = route_to_landing(state.board, current, (rotation, x, y),
                                                 (goal.rotation, goal.x, goal.y), state.level or 0)
                    if route is None:
                        goal = plan(state.board, current, state.next_piece, config.strategy,
                                    start=(rotation, x, y), level=state.level,
                                    capture_fps=config.capture_fps, weights=weights)
                        goal_piece = current if goal is not None else None
                        goal_board = state.board
                        placement = goal
                    else:
                        placement = replace(goal, route=route)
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
                        record("decision", pose=pose, next_piece=state.next_piece, level=state.level,
                               score=state.score, lines=state.lines, board=state.board.rows,
                               placement=vars(placement))
                        print(f"piece={current} next={state.next_piece} confidence={state.confidence:.2f} "
                              f"level={state.level} lines={state.lines} score={state.score} "
                              f"target=({placement.x},{placement.y}) r={placement.rotation} "
                              f"route={list(placement.route)} utility={placement.utility:.1f}")
                        last_logged = signature
                    waiting_for_tuck = placement.route[:1] == ("wait",)
                    last_decision = 0.0 if waiting_for_tuck else time.monotonic()
                    if not dry_run and pending_input is None:
                        # Correct horizontal/rotation first; soft-drop only when aligned.
                        actions = next_sequence(placement.route, y, placement.y, state.level)
                        if not actions or len(set(actions)) == 1 and "+" not in actions[0]:
                            actions = next_actions(placement.route, y, placement.y)
                        # At 2 frames per row or faster, repeated soft-drop taps
                        # consume observation time without speeding up gravity.
                        if actions == ("down",) and state.level is not None and state.level >= 19:
                            actions = ()
                        if actions:
                            if len(set(actions)) > 1 or "+" in actions[0]:
                                sent = controller.play_sequence(actions, shot.window)
                            elif actions[0] in ("left", "right"):
                                sent = controller.tap_burst(actions[0], len(actions), shot.window)
                            else:
                                sent = controller.press(actions[0], shot.window, hold_seconds)
                            if sent:
                                record("input", actions=actions, pose=pose, captured_at=shot.timestamp)
                                pending_input = (actions, current, rotation, x, y, time.monotonic())
                            else:
                                print(f"Input skipped for {actions[0]}: window focus lost or stop requested")
                    if waiting_for_tuck:
                        controller.stop.wait(.002)
                        continue
            controller.stop.wait(max(0.0, 1.0 / max(1, config.capture_fps)
                                     - (time.monotonic() - capture_started)))
    except KeyboardInterrupt:
        pass
    finally:
        controller.close()
        capture.close()
        finish_video()
        if replay is not None:
            replay.close()
        print("Autopilot stopped; injected keys released.")
