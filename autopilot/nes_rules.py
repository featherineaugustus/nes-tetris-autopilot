"""Deterministic, ROM-independent NES-style board rules."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

WIDTH, HEIGHT = 10, 20
SHAPES: dict[str, tuple[tuple[int, int], ...]] = {
    "I": ((0, 1), (1, 1), (2, 1), (3, 1)),
    "O": ((1, 0), (2, 0), (1, 1), (2, 1)),
    "T": ((1, 0), (0, 1), (1, 1), (2, 1)),
    "S": ((1, 0), (2, 0), (0, 1), (1, 1)),
    "Z": ((0, 0), (1, 0), (1, 1), (2, 1)),
    "J": ((0, 0), (0, 1), (1, 1), (2, 1)),
    "L": ((2, 0), (0, 1), (1, 1), (2, 1)),
}


@lru_cache(maxsize=None)
def rotations(piece: str) -> tuple[tuple[tuple[int, int], ...], ...]:
    cells = SHAPES[piece]
    out = []
    for _ in range(4):
        min_x = min(x for x, _ in cells)
        min_y = min(y for _, y in cells)
        norm = tuple(sorted((x - min_x, y - min_y) for x, y in cells))
        if norm not in out:
            out.append(norm)
        cells = tuple((y, -x) for x, y in cells)
    return tuple(out)


# Bounding-box origins relative to the NES pivot, in the order of rotations().
ROTATION_ORIGINS = {
    "I": ((-2, 0), (0, -2)),
    "O": ((-1, 0),),
    "S": ((-1, 0), (0, -1)),
    "Z": ((-1, 0), (0, -1)),
    "T": ((-1, -1), (-1, -1), (-1, 0), (0, -1)),
    "J": ((-1, -1), (-1, -1), (-1, 0), (0, -1)),
    "L": ((-1, -1), (-1, -1), (-1, 0), (0, -1)),
}


def rotate_pose(piece: str, pose: tuple[int, int, int], direction: int) -> tuple[int, int, int]:
    rotation, x, y = pose
    origins = ROTATION_ORIGINS[piece]
    target = (rotation + direction) % len(origins)
    old_x, old_y = origins[rotation]
    new_x, new_y = origins[target]
    return target, x + new_x - old_x, y + new_y - old_y


def correction_pose(piece: str, pose: tuple[int, int, int], action: str) -> tuple[int, int, int]:
    """Apply a shift or rotation, with shift first for a paired input."""
    rotation, x, y = pose
    actions = action.split("+")
    if actions[0] in ("left", "right"):
        x += -1 if actions[0] == "left" else 1
    if actions[-1] in ("rotate_a", "rotate_b"):
        return rotate_pose(piece, (rotation, x, y), 1 if actions[-1] == "rotate_a" else -1)
    return rotation, x, y


# Hypertapping at the game's ceiling: the NES polls input once per frame, so the
# fastest tap is a one-frame press and a one-frame release (30 Hz), sent open-loop.
HYPERTAP_FRAMES = 2


def gravity_frames(level: int) -> int:
    if level < 0:
        raise ValueError("level must be nonnegative")
    if level == 0:
        return 48
    if level <= 9:
        return (43, 38, 33, 28, 23, 18, 13, 8, 6)[level - 1]
    if level <= 12:
        return 5
    if level <= 15:
        return 4
    if level <= 18:
        return 3
    if level <= 28:
        return 2
    return 1


def level_for(starting_level: int, total_lines: int) -> int:
    """Return the A-Type level for a standard start from level 0 through 19."""
    if not 0 <= starting_level <= 19:
        raise ValueError("starting level must be between 0 and 19")
    if total_lines < 0:
        raise ValueError("total_lines must be nonnegative")
    first_step = min(10 * (starting_level + 1), max(100, 10 * starting_level - 50))
    if total_lines < first_step:
        return starting_level
    return starting_level + 1 + (total_lines - first_step) // 10


def line_score(lines: int, level: int) -> int:
    if lines not in (0, 1, 2, 3, 4) or level < 0:
        raise ValueError("lines must be 0–4 and level must be nonnegative")
    return (0, 40, 100, 300, 1200)[lines] * (level + 1)


def soft_drop_score(rows: int) -> int:
    if rows < 0:
        raise ValueError("rows must be nonnegative")
    return rows


@dataclass
class Board:
    rows: list[list[int]]

    @classmethod
    def empty(cls) -> "Board":
        return cls([[0] * WIDTH for _ in range(HEIGHT)])

    def clone(self) -> "Board":
        return Board([r[:] for r in self.rows])

    def can_place(self, cells: tuple[tuple[int, int], ...], x: int, y: int) -> bool:
        return all(0 <= x + dx < WIDTH and y + dy < HEIGHT and
                   (y + dy < 0 or not self.rows[y + dy][x + dx]) for dx, dy in cells)

    def lock(self, cells: tuple[tuple[int, int], ...], x: int, y: int) -> tuple[int, bool]:
        if not self.can_place(cells, x, y):
            raise ValueError("illegal placement")
        topout = any(y + dy < 0 for _, dy in cells)
        for dx, dy in cells:
            if y + dy >= 0:
                self.rows[y + dy][x + dx] = 1
        full = sum(all(row) for row in self.rows)
        self.rows = [[0] * WIDTH for _ in range(full)] + [row for row in self.rows if not all(row)]
        return full, topout


def spawn(piece: str) -> tuple[tuple[tuple[int, int], ...], int, int]:
    rotation = 2 if piece in "TJL" else 0
    offset_x, offset_y = ROTATION_ORIGINS[piece][rotation]
    return rotations(piece)[rotation], 5 + offset_x, offset_y
