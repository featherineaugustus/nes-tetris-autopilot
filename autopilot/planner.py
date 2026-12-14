from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass

from .nes_rules import HYPERTAP_FRAMES, Board, correction_pose, gravity_frames, rotate_pose, rotations
from .dellacherie import evaluate_placement, evaluate_stacker
from .simulator import landing_y, legal_landings, resulting_board
from .weights import BASELINE, BoardWeights


TIMING_FREE = 0.8
DEEP_WEIGHT = 0.0  # expected third-piece reply; 0.5 was ~15x slower with no measurable gain


@dataclass(frozen=True)
class Placement:
    rotation: int
    x: int
    y: int
    utility: float
    route: tuple[str, ...] = ()


def _route(board: Board, piece: str, start: tuple[int, int, int],
           target: tuple[int, int]) -> tuple[str, ...] | None:
    return next((path for pose, path in _routes(board, piece, start) if pose == target), None)


def _routes(board: Board, piece: str, start: tuple[int, int, int]
            ) -> Iterator[tuple[tuple[int, int], tuple[str, ...]]]:
    """Yield shortest correction routes at the currently observed height."""
    for (rotation, x, _), path in _pose_routes(board, piece, start, None):
        yield (rotation, x), path


def _pose_routes(board: Board, piece: str, start: tuple[int, int, int],
                 level: int | None) -> Iterator[tuple[tuple[int, int, int], tuple[str, ...]]]:
    """Search legal shifts, original NES rotations and optional gravity steps."""
    shapes = rotations(piece)
    queue = deque([(start, (), 0)])
    visited = {start: 0}
    max_moves = max(1, gravity_frames(level) // 2) if level is not None else 0
    while queue:
        pose, path, moves = queue.popleft()
        rotation, x, y = pose
        yield pose, path
        options = []
        if level is None or moves < max_moves:
            options = [("left", (rotation, x - 1, y)), ("right", (rotation, x + 1, y)),
                       ("rotate_a", rotate_pose(piece, pose, 1)),
                       ("rotate_b", rotate_pose(piece, pose, -1))]
            # The NES tests the shift first. A paired input can't go through a
            # blocked intermediate pose, even when the final rotation fits.
            if level is not None and len(shapes) > 1:
                for direction, shifted in options[:2]:
                    if board.can_place(shapes[rotation], shifted[1], shifted[2]):
                        for turn in ("rotate_a", "rotate_b"):
                            action = f"{direction}+{turn}"
                            options.append((action, correction_pose(piece, pose, action)))
        if level is not None:
            options.append(("wait", (rotation, x, y + 1)))
        for action, state in options:
            ri, px, py = state
            steps = 0 if action == "wait" or level is None else moves + 1
            if (steps >= visited.get(state, float("inf")) or py < -2
                    or not board.can_place(shapes[ri], px, py)):
                continue
            visited[state] = steps
            queue.append((state, path + (action,), steps))


def _reachable_landings(board: Board, piece: str, start: tuple[int, int, int],
                        level: int) -> dict[tuple[int, int, int], tuple[str, ...]]:
    shapes = rotations(piece)
    landings = {}
    for (rotation, x, y), path in _pose_routes(board, piece, start, None):
        landing = landing_y(board, shapes[rotation], x, y)
        if landing is not None:
            landings[rotation, x, landing] = path
    # A tuck can only improve on a straight drop when there is a covered cell.
    seen = 0
    for row in board.rows:
        occupied = sum(value << x for x, value in enumerate(row))
        if seen & ~occupied:
            break
        seen |= occupied
    else:
        return landings
    for (rotation, x, y), path in _pose_routes(board, piece, start, level):
        if y >= 0 and not board.can_place(shapes[rotation], x, y + 1):
            landings.setdefault((rotation, x, y), path)
    return landings


def route_to_landing(board: Board, piece: str, start: tuple[int, int, int],
                     target: tuple[int, int, int], level: int) -> tuple[str, ...] | None:
    shapes = rotations(piece)
    for (rotation, x, y), route in _pose_routes(board, piece, start, None):
        if (rotation, x) == target[:2] and landing_y(board, shapes[rotation], x, y) == target[2]:
            return route
    if board.can_place(shapes[target[0]], target[1], target[2] + 1):
        return None
    return next((path for pose, path in _pose_routes(board, piece, start, level)
                 if pose == target), None)


def board_utility(board: Board, lines: int, strategy: str = "tetris") -> float:
    heights = []
    holes = 0
    for x in range(10):
        ys = [y for y in range(20) if board.rows[y][x]]
        h = 20 - min(ys) if ys else 0
        heights.append(h)
        if ys:
            holes += sum(not board.rows[y][x] for y in range(min(ys), 20))
    aggregate = sum(heights)
    bump = sum(abs(a - b) for a, b in zip(heights, heights[1:]))
    top = max(heights)
    if strategy == "tetris":
        rewards = (0.0, 1.0, 3.0, 6.0, 45.0)
        # A vertical I stops on the highest block in column 9. Only the four
        # rows immediately above that block can contribute to its clear.
        well_floor = 20 - heights[9]
        well_rows = board.rows[max(0, well_floor - 4):well_floor]
        well_progress = 0.0
        if len(well_rows) == 4:
            for row in well_rows:
                filled = sum(row[:9])
                well_progress += 0.8 * filled + 1.0 * max(0, filled - 6) ** 2
        room = min(1.0, max(0.0, (17 - top) / 5))
        danger = max(0, top - 12)
        return (rewards[min(max(0, lines), 4)] + room * (well_progress - 2.0 * heights[9])
                - 8.0 * holes - 0.6 * aggregate - 0.5 * bump - 3.0 * top
                - 1.5 * danger * danger - (100 if top >= 18 else 0))
    line_weight, height_weight, bump_weight = (
        (1.0, 7.0, 0.55) if strategy == "survival" else (3.0, 3.0, 0.5)
    )
    well = heights[9] - sum(heights[5:9]) / 4 if lines == 4 else 0
    return (line_weight * lines - 8 * holes - 0.6 * aggregate - bump_weight * bump
            - height_weight * top + 0.7 * well - (100 if top >= 18 else 0))


def _evaluate(strategy: str, board, after, cells, y, lines, weights) -> float:
    if strategy == "stacker":
        return evaluate_stacker(board, after, cells, y, lines)
    if strategy == "level29":
        return evaluate_placement(board, after, cells, y, lines, weights)
    return board_utility(after, lines, strategy)


def _best_future_utility(board: Board, piece: str, strategy: str,
                         weights: BoardWeights = BASELINE) -> float | None:
    scores = []
    for _, x, y, cells in legal_landings(board, piece):
        future_board, future_lines, topout = resulting_board(board, cells, x, y)
        if not topout:
            scores.append(_evaluate(strategy, board, future_board, cells, y, future_lines, weights))
    return max(scores, default=None)


def _top_futures(board: Board, piece: str, strategy: str, weights: BoardWeights,
                 count: int) -> list[tuple[float, Board]]:
    scored = []
    for _, x, y, cells in legal_landings(board, piece):
        after, lines, topout = resulting_board(board, cells, x, y)
        if not topout:
            scored.append((_evaluate(strategy, board, after, cells, y, lines, weights), after))
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[:count]


def _deep_future_utility(board: Board, next_piece: str, strategy: str, weights: BoardWeights,
                         width: int = 3) -> float | None:
    """Best known-next placement, plus the average best reply over every unseen piece."""
    best = None
    for score, after in _top_futures(board, next_piece, strategy, weights, width):
        replies = [top[0][0] for piece in "TJZOSLI"
                   if (top := _top_futures(after, piece, strategy, weights, 1))]
        total = score + DEEP_WEIGHT * (sum(replies) / len(replies) if replies else -1000.0)
        if best is None or total > best:
            best = total
    return best


def plan(board: Board, piece: str, next_piece: str | None = None,
         strategy: str = "tetris",
         start: tuple[int, int, int] | None = None,
         beam_width: int = 6,
         level: int | None = None,
         capture_fps: int = 60,
         weights: BoardWeights = BASELINE) -> Placement | None:
    candidates: list[tuple[Placement, Board]] = []
    shapes = rotations(piece)
    if start is None:
        landings = {(r, x, y): () for r, x, y, _ in legal_landings(board, piece)}
    else:
        landings = _reachable_landings(board, piece, start, level or 0)
    for (rotation, x, y), route in landings.items():
        cells = shapes[rotation]
        timing_penalty = 0.0
        if start is not None and level is not None:
            rows_to_land = max(1, y - start[2])
            frames_to_land = rows_to_land * gravity_frames(max(0, level))
            # Routes are hypertapped open-loop at 20 Hz (one press edge per
            # HYPERTAP_FRAMES), so the whole fall time is usable; keep a margin.
            frames_for_route = sum(action != "wait" for action in route) * HYPERTAP_FRAMES + 1
            ratio = frames_for_route / frames_to_land
            urgency = max(0.0, ratio - TIMING_FREE)
            timing_penalty = (60.0 * urgency * urgency + 100.0 * max(0.0, ratio - 0.95)
                              + (300.0 + 300.0 * (ratio - 1.0) if ratio > 1.0 else 0.0))
        after, lines, topout = resulting_board(board, cells, x, y)
        if topout:
            continue
        score = _evaluate(strategy, board, after, cells, y, lines, weights)
        score -= timing_penalty + ((weights.tuck if strategy in ("level29", "stacker") else 2.0)
                                   if "wait" in route else 0.0)
        candidate = Placement(rotation, x, y, score, route)
        candidates.append((candidate, after))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0].utility, reverse=True)
    beam = candidates[:max(1, beam_width)] if next_piece else candidates[:1]
    best: Placement | None = None
    for candidate, after in beam:
        score = candidate.utility
        if next_piece:
            if strategy == "stacker" and DEEP_WEIGHT:
                best_future = _deep_future_utility(after, next_piece, strategy, weights)
            else:
                best_future = _best_future_utility(after, next_piece, strategy, weights)
            if best_future is None:
                score -= 1000.0
            else:
                lookahead_weight = (1.25 if strategy == "tetris" and next_piece == "I"
                                    else 0.9 if strategy == "stacker" else 0.65 if strategy in ("tetris", "level29") else 0.35)
                score += lookahead_weight * best_future
        scored = Placement(candidate.rotation, candidate.x, candidate.y, score, candidate.route)
        if best is None or scored.utility > best.utility:
            best = scored
    return best
