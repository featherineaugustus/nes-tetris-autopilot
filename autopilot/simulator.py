from __future__ import annotations

from .nes_rules import Board, rotations


def landing_y(board: Board, cells: tuple[tuple[int, int], ...], x: int, y: int) -> int | None:
    if not board.can_place(cells, x, y):
        return None
    while board.can_place(cells, x, y + 1):
        y += 1
    return y


def legal_landings(board: Board, piece: str):
    """Enumerate valid geometric landings. The controller still verifies reachability."""
    for rotation_index, cells in enumerate(rotations(piece)):
        max_x = max(dx for dx, _ in cells)
        for x in range(-min(dx for dx, _ in cells), 10 - max_x):
            y = landing_y(board, cells, x, -2)
            if y is not None:
                yield rotation_index, x, y, cells


def resulting_board(board: Board, cells, x: int, y: int) -> tuple[Board, int, bool]:
    new = board.clone()
    lines, topout = new.lock(cells, x, y)
    return new, lines, topout
