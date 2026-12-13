"""Deterministic, ROM-independent NES-style board rules."""
from __future__ import annotations

from dataclasses import dataclass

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
    """A-Type level progression for the selectable 0–9 starting levels."""
    if not 0 <= starting_level <= 9:
        raise ValueError("starting level must be between 0 and 9")
    if total_lines < 0:
        raise ValueError("total_lines must be nonnegative")
    first_step = 10 - starting_level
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
    cells = rotations(piece)[0]
    # NES pieces spawn partly above the visible well; board coordinates use y=0 at top.
    return cells, 3 if piece != "O" else 3, -1 if piece != "O" else 0
