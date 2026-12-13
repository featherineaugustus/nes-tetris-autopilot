from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .nes_rules import Board, rotations
from .simulator import legal_landings, resulting_board


@dataclass(frozen=True)
class Placement:
    rotation: int
    x: int
    y: int
    utility: float
    route: tuple[str, ...] = ()


def _route(board: Board, piece: str, start: tuple[int, int, int],
           target: tuple[int, int]) -> tuple[str, ...] | None:
    """Shortest horizontal/clockwise tap route at the observed height.

    Gravity and NES frame timing are not simulated here; the caller reobserves
    after every tap and replans from the new visible pose.
    """
    start_rotation, start_x, start_y = start
    shapes = rotations(piece)
    initial = (start_rotation % len(shapes), start_x)
    queue = deque([(initial, ())])
    visited = {initial}
    while queue:
        (rotation, x), path = queue.popleft()
        if (rotation, x) == target:
            return path
        options = [("left", (rotation, x - 1)), ("right", (rotation, x + 1)),
                   ("rotate_a", ((rotation + 1) % len(shapes), x))]
        for action, state in options:
            ri, px = state
            if state in visited or not board.can_place(shapes[ri], px, start_y):
                continue
            visited.add(state)
            queue.append((state, path + (action,)))
    return None


def board_utility(board: Board, lines: int, strategy: str = "balanced") -> float:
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
    weights = {"survival": (1.0, 7.0, 0.55), "balanced": (3.0, 3.0, 0.5), "tetris": (5.0, 1.0, 0.35)}
    line_weight, height_weight, bump_weight = weights.get(strategy, weights["balanced"])
    well = heights[9] - sum(heights[5:9]) / 4 if lines == 4 else 0
    return (line_weight * lines - 8 * holes - 0.6 * aggregate - bump_weight * bump
            - height_weight * top + 0.7 * well - (100 if top >= 18 else 0))


def plan(board: Board, piece: str, next_piece: str | None = None,
         strategy: str = "balanced",
         start: tuple[int, int, int] | None = None,
         beam_width: int = 6) -> Placement | None:
    candidates: list[tuple[Placement, Board]] = []
    for rotation, x, y, cells in legal_landings(board, piece):
        route: tuple[str, ...] = ()
        if start is not None:
            found = _route(board, piece, start, (rotation, x))
            if found is None:
                continue
            route = found
        after, lines, topout = resulting_board(board, cells, x, y)
        if topout:
            continue
        score = board_utility(after, lines, strategy)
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
            best_future = max((board_utility(resulting_board(after, cells, x, y)[0], 0, strategy)
                               for _, x, y, cells in legal_landings(after, next_piece)), default=None)
            if best_future is not None:
                score += 0.35 * best_future
        scored = Placement(candidate.rotation, candidate.x, candidate.y, score, candidate.route)
        if best is None or scored.utility > best.utility:
            best = scored
    return best
