from __future__ import annotations

from dataclasses import dataclass

from .nes_rules import HEIGHT, WIDTH, Board, rotations


@dataclass(frozen=True)
class PlayerStats:
    status: str
    level: int | None = None
    score: int | None = None
    lines: int | None = None
    clears: tuple[int, int, int, int] = (0, 0, 0, 0)
    piece: str | None = None
    next_piece: str | None = None
    confidence: float | None = None
    recording: str = ""

    @property
    def tetris_rate(self) -> float | None:
        """Share of cleared lines that came from tetrises (4 x tetrises / lines)."""
        return tetris_rate(self.clears)


def tetris_rate(clears: tuple[int, int, int, int] | list[int]) -> float | None:
    total = sum((index + 1) * count for index, count in enumerate(clears))
    return 4 * clears[3] / total if total else None


class ClearCounter:
    """Count clears only when two observations agree on the new locked board."""

    def __init__(self) -> None:
        self.clears = [0, 0, 0, 0]
        self._board: Board | None = None
        self._pending: Board | None = None
        self._piece: str | None = None

    def reset(self) -> None:
        self.__init__()

    def observe(self, board: Board, piece: str) -> int:
        before = self._board
        if board == before:
            self._pending = None
            self._piece = piece
            return 0
        if board != self._pending:
            self._pending = board
            return 0
        self._board = board
        self._pending = None
        previous_piece, self._piece = self._piece, piece
        if before is None or previous_piece is None:
            return 0
        difference = sum(map(sum, before.rows)) + 4 - sum(map(sum, board.rows))
        lines, remainder = divmod(difference, WIDTH)
        if remainder or not 1 <= lines <= 4:
            return 0
        # Require a legal lock of the preceding piece to explain the exact
        # observed board. Include locks beneath overhangs.
        for shape in rotations(previous_piece):
            for y in range(HEIGHT - max(dy for _, dy in shape)):
                for x in range(WIDTH - max(dx for dx, _ in shape)):
                    if not before.can_place(shape, x, y) or before.can_place(shape, x, y + 1):
                        continue
                    after = before.clone()
                    if after.lock(shape, x, y) == (lines, False) and after == board:
                        self.clears[lines - 1] += 1
                        return lines
        return 0
