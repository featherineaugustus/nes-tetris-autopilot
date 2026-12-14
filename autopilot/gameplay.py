from __future__ import annotations

import numpy as np

from .config import ROI
from .nes_rules import Board

Pose = tuple[str, int, int, int]


def has_playfield(frame: np.ndarray, board: ROI) -> bool:
    """Check for the four matching rails around the NES gameplay well."""
    if board.width < 10 or board.height < 20:
        return False
    h, w = frame.shape[:2]
    left, top = board.left, board.top
    right, bottom = left + board.width, top + board.height
    if left < 0 or top < 0 or right > w or bottom > h:
        return False
    # Allow hand-selected ROIs that include a rail or sit a few pixels inside it.
    dx, dy = max(2, round(board.width / 16)), max(2, round(board.height / 32))
    y1, y2 = top + board.height // 8, bottom - board.height // 8
    x1, x2 = left + board.width // 8, right - board.width // 8
    rails = (
        frame[max(0, top - dy):min(h, top + dy + 1), x1:x2],
        frame[max(0, bottom - dy):min(h, bottom + dy + 1), x1:x2],
        frame[y1:y2, max(0, left - dx):min(w, left + dx + 1)].transpose(1, 0, 2),
        frame[y1:y2, max(0, right - dx):min(w, right + dx + 1)].transpose(1, 0, 2),
    )
    if any(not rail.size for rail in rails):
        return False
    top_colors = np.unique(rails[0][:, rails[0].shape[1] // 2], axis=0)
    for color in top_colors:
        if np.max(color) < 120:
            continue
        if all(np.any(np.mean(np.all(rail == color, axis=2), axis=1) >= .85) for rail in rails):
            return True
    return False


class GameplayGate:
    """Latch on a natural fall and drop the latch whenever the playfield vanishes."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.armed = False
        self.previous: tuple[Pose, Board] | None = None

    def accept(self, playfield: bool, pose: Pose | None, board: Board, *,
               game_over: bool = False, focused: bool = True) -> bool:
        if not playfield or game_over or not focused:
            self.reset()
            return False
        if pose is None:
            return False
        if self.previous is not None:
            before, old_board = self.previous
            if pose[:3] == before[:3] and pose[3] > before[3] and board == old_board:
                self.armed = True
        self.previous = pose, board
        return self.armed


class BoardContinuity:
    """Wait out partial line-clear frames before planning from a new stack."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.trusted: tuple[Pose, Board] | None = None
        self.recovery: tuple[Pose, Board] | None = None

    def accept(self, pose: Pose, board: Board) -> bool:
        if self.trusted is not None:
            old_pose, old_board = self.trusted
            if old_board == board:
                if old_pose[0] != pose[0] or pose[3] < old_pose[3] - 2:
                    return False
            else:
                difference = sum(map(sum, board.rows)) - sum(map(sum, old_board.rows))
                # Locking adds four cells, then each completed row removes ten.
                likely_lock = difference in (4, -6, -16, -26, -36) and (
                    pose[3] <= 4 or pose[3] < old_pose[3] - 2
                )
                if not likely_lock:
                    # If missed frames hid a whole piece, a stable new board
                    # and a natural fall are enough to resynchronize.
                    recovery = self.recovery
                    self.recovery = pose, board
                    if not (recovery and recovery[1] == board and recovery[0][:3] == pose[:3]
                            and pose[3] > recovery[0][3]):
                        return False
        self.trusted = pose, board
        self.recovery = None
        return True
