from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from .config import ROI
from .nes_rules import Board, rotations
from .tracker import infer_pose
from .ocr import DigitOCR


@lru_cache(maxsize=1)
def _poses_by_cell() -> dict[tuple[int, int], list[frozenset[tuple[int, int]]]]:
    lookup: dict[tuple[int, int], list[frozenset[tuple[int, int]]]] = {}
    for name in "IOTSZJL":
        for shape in rotations(name):
            for row in range(20 - max(y for _, y in shape)):
                for col in range(10 - max(x for x, _ in shape)):
                    pose = frozenset((row + y, col + x) for x, y in shape)
                    for cell in pose:
                        lookup.setdefault(cell, []).append(pose)
    return lookup


@lru_cache(maxsize=8)
def _sample_axes(height: int, width: int) -> tuple[np.ndarray, np.ndarray]:
    positions = np.linspace(.28, .72, 5)
    rows = ((np.arange(20)[:, None] + positions) * height / 20).astype(int)
    cols = ((np.arange(10)[:, None] + positions) * width / 10).astype(int)
    return rows[:, None, :, None], cols[None, :, None, :]


@dataclass
class VisualState:
    board: Board
    active_cells: list[tuple[int, int]]
    next_piece: str | None
    score: int | None
    level: int | None
    lines: int | None
    confidence: float
    game_over: bool = False


def stable_level(previous: int | None, level: int, previous_lines: int | None, lines: int | None) -> int:
    """Levels only rise during a game, so a lower reading is an OCR slip, not a new level.

    The live game read level 30 as 0, which made the planner assume slow gravity at the fastest
    speed. A restart is recognised by the line counter dropping back to the start.
    """
    restarted = lines is not None and previous_lines is not None and lines <= 5 < previous_lines
    if previous is not None and not restarted and level < previous:
        return previous
    return level


NEXT_SIDE_PAD = 0.1  # fraction of the next-piece box added on each side when reading the preview


class Vision:
    def __init__(self, board_roi: ROI, next_roi: ROI | None = None,
                 hud_rois: dict[str, ROI] | None = None,
                 digit_dir: str = "assets/digit_templates",
                 min_cell_value: int = 72,
                 expected_size: tuple[int, int] | None = None):
        self.board_roi, self.next_roi = board_roi, next_roi
        self.hud_rois = hud_rois or {}
        self.ocr = DigitOCR(digit_dir)
        self.min_cell_value = min_cell_value
        self.expected_size = expected_size
        self.reset()

    def reset(self) -> None:
        self.previous: np.ndarray | None = None
        self.frame_number = 0
        self.last_active: tuple[tuple[int, int], ...] = ()
        self.last_active_frame = 0
        self.changed_cells: set[tuple[int, int]] = set()
        self.last_locked: set[tuple[int, int]] | None = None
        self.last_hud: dict[str, int] = {}
        self.hud_cache: dict[str, tuple[int | None, float]] = {}

    def recognize(self, frame: np.ndarray) -> VisualState:
        roi = self.board_roi
        frame_height, frame_width = frame.shape[:2]
        if (self.expected_size is not None and frame.shape[:2] != self.expected_size):
            return VisualState(Board.empty(), [], None, None, None, None, 0.0)
        if (roi.left < 0 or roi.top < 0 or roi.width <= 0 or roi.height <= 0
                or roi.left + roi.width > frame_width or roi.top + roi.height > frame_height):
            return VisualState(Board.empty(), [], None, None, None, None, 0.0)
        image = frame[roi.top:roi.top + roi.height, roi.left:roi.left + roi.width]
        if image.size == 0 or image.shape[0] < 20 or image.shape[1] < 10:
            return VisualState(Board.empty(), [], None, None, None, None, 0.0)
        sample_y, sample_x = _sample_axes(*image.shape[:2])
        samples = image[sample_y, sample_x]
        hsv = cv2.cvtColor(samples.reshape(-1, 5, 3), cv2.COLOR_BGR2HSV).reshape(20, 10, 25, 3)
        value = np.median(hsv[..., 2], axis=2)
        saturation = np.median(hsv[..., 1], axis=2)
        board = Board.empty()
        occupied = set(map(tuple, np.argwhere(value > self.min_cell_value)))
        self._find_changes(image, occupied)
        white_cells = set(map(tuple, np.argwhere(
            (value > self.min_cell_value) & (value > 160) & (saturation < 100)
        )))
        full_board = len(occupied) >= 180
        active = [] if full_board else self._match_piece(occupied, white_cells)
        color_active = bool(active) and white_cells.issuperset(active)
        if not active and not full_board and self.last_active:
            stale_frames = self.frame_number - self.last_active_frame
            if (stale_frames <= 60 and set(self.last_active) <= occupied
                    and self._last_piece_can_fall(occupied)):
                active = list(self.last_active)
        for r, c in occupied:
            if (r, c) not in active:
                board.rows[r][c] = 1
        if active:
            pose = infer_pose(active)
            if pose is None:
                active = []
            else:
                piece, rotation, x, y = pose
                if not board.can_place(rotations(piece)[rotation], x, y):
                    active = []
        if not active:
            board = Board.empty()
            for r, c in occupied:
                board.rows[r][c] = 1
        if active and self.changed_cells:
            self.last_active_frame = self.frame_number
            self.last_locked = occupied.difference(active)
        self.last_active = tuple(active)
        next_piece = self._read_next(frame)
        line_animation = any(all(row) for row in board.rows)
        if not full_board and not line_animation and (self.frame_number % 6 == 0 or not self.hud_cache):
            for name, roi in self.hud_rois.items():
                self.hud_cache[name] = self._read_hud(frame, name, roi)
        readings = self.hud_cache
        score, _ = readings.get("score", (None, 0.0))
        level, _ = readings.get("level", (None, 0.0))
        lines, _ = readings.get("lines", (None, 0.0))
        if score is not None:
            self.last_hud["score"] = score
        if level is not None:
            level = stable_level(self.last_hud.get("level"), level, self.last_hud.get("lines"), lines)
            self.last_hud["level"] = level
        if lines is not None:
            self.last_hud["lines"] = lines
        score = self.last_hud.get("score", score)
        level = self.last_hud.get("level", level)
        lines = self.last_hud.get("lines", lines)
        confidence = (0.48 if full_board or line_animation else
                      0.92 if color_active and len(active) == 4 else
                      0.78 if len(active) == 4 else 0.48)
        return VisualState(board, active, next_piece, score, level, lines, confidence,
                           game_over=full_board)

    def _match_piece(self, occupied: set[tuple[int, int]],
                     white_cells: set[tuple[int, int]]) -> list[tuple[int, int]]:
        if not self.changed_cells:
            return []
        lookup = _poses_by_cell()
        poses = {pose for cell in self.changed_cells for pose in lookup[cell]}
        previous = set(self.last_active)

        def rank(pose: frozenset[tuple[int, int]]) -> tuple[bool, float, tuple[tuple[int, int], ...]]:
            same_board = self.last_locked is not None and occupied.difference(pose) == self.last_locked
            center_penalty = abs(sum(col for _, col in pose) / 4 - 4.5)
            score = 10 * len(pose & self.changed_cells) + 2 * len(pose & previous)
            return same_board, score + 2 * (pose <= white_cells) - center_penalty, tuple(sorted(pose))

        best = max((pose for pose in poses if pose <= occupied), key=rank, default=None)
        return sorted(best) if best is not None else []

    def _read_hud(self, frame: np.ndarray, name: str, roi: ROI) -> tuple[int | None, float]:
        if (roi.left < 0 or roi.top < 0 or roi.width <= 0 or roi.height <= 0
                or roi.left + roi.width > frame.shape[1]
                or roi.top + roi.height > frame.shape[0]):
            return None, 0.0
        digit_count = {"score": 6, "level": 2, "lines": 3}.get(name)
        if digit_count is None:
            return None, 0.0
        padding = max(2, round(roi.height * .35))
        top = max(0, roi.top - padding)
        bottom = min(frame.shape[0], roi.top + roi.height + padding)
        image = frame[top:bottom, roi.left:roi.left + roi.width]
        text, confidence = self.ocr.read_hud(image, digit_count, roi.top - top + roi.height / 2)
        if confidence < 0.58:
            return None, confidence
        try:
            return int(text) if text else None, confidence
        except ValueError:
            return None, 0.0

    def _find_changes(self, image: np.ndarray, occupied: set[tuple[int, int]]) -> None:
        self.frame_number += 1
        self.changed_cells = set()
        previous = self.previous
        self.previous = image.copy()
        if previous is None or previous.shape != image.shape or not occupied:
            return
        diff = cv2.absdiff(image, previous)
        cell_diff = cv2.resize(diff, (10, 20), interpolation=cv2.INTER_AREA).mean(axis=2)
        self.changed_cells = {(r, c) for r, c in occupied if cell_diff[r, c] > 9}

    def _read_next(self, frame: np.ndarray) -> str | None:
        if not self.next_roi:
            return None
        # Tetromino preview matching via occupied-cell silhouette at 4x4.
        roi = self.next_roi
        if (roi.left < 0 or roi.top < 0 or roi.width <= 0 or roi.height <= 0
                or roi.left + roi.width > frame.shape[1]
                or roi.top + roi.height > frame.shape[0]):
            return None
        # A horizontal I preview is wider than the box the other pieces fit in, so read a little wider.
        pad = round(roi.width * NEXT_SIDE_PAD)
        left = max(0, roi.left - pad)
        image = frame[roi.top:roi.top+roi.height, left:min(frame.shape[1], roi.left + roi.width + pad)]
        if image.size == 0:
            return None
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        # Preview tiles are colored; excluding low-saturation HUD text prevents
        # the word NEXT from expanding the silhouette bounding box. Some level palettes draw
        # the I, T and O previews as white squares with only a thin colored border, so a
        # brightness mask is the fallback when the colored one does not give one piece.
        colored = (hsv[:, :, 2] > 65) & (hsv[:, :, 1] > 35)
        bright = hsv[:, :, 2] > 120
        for mask in (colored, bright):
            name = self._match_preview(mask)
            if name is not None:
                return name
        return None

    @staticmethod
    def _match_preview(mask: np.ndarray) -> str | None:
        if not np.any(mask):
            return None
        ys, xs = np.where(mask)
        if (xs.max()-xs.min()) < 1 or (ys.max()-ys.min()) < 1:
            return None
        bx, by = xs.min(), ys.min()
        bw, bh = xs.max()-bx+1, ys.max()-by+1
        ratio = max(bw, bh) / max(1, min(bw, bh))
        unit = min(bw, bh) if ratio >= 3.5 else min(bw, bh) / 2
        cols, rows = max(1, round(bw / unit)), max(1, round(bh / unit))
        grid: set[tuple[int, int]] = set()
        for r in range(rows):
            for c in range(cols):
                cx, cy = bx + (c + .5) * unit, by + (r + .5) * unit
                x0, x1 = max(0, int(cx - unit*.22)), min(mask.shape[1], int(cx + unit*.22))
                y0, y1 = max(0, int(cy - unit*.22)), min(mask.shape[0], int(cy + unit*.22))
                crop = mask[y0:y1, x0:x1]
                if crop.size and crop.mean() > .25:
                    grid.add((c, r))
        if len(grid) != 4:
            return None
        from .nes_rules import rotations
        cells = grid
        minx, miny = min(x for x,y in cells), min(y for x,y in cells)
        observed = {(x-minx,y-miny) for x,y in cells}
        for name in "IOTSZJL":
            for shape in rotations(name):
                minx, miny = min(x for x,y in shape), min(y for x,y in shape)
                norm = {(x-minx,y-miny) for x,y in shape}
                if observed == norm:
                    return name
        return None

    def _last_piece_can_fall(self, occupied: set[tuple[int, int]]) -> bool:
        """Reuse a static pose only while it can still descend one row.

        Once a piece is grounded, its pixels are indistinguishable from locked
        cells in a single frame. Treating it as active for dozens of frames can
        make the controller steer a piece that has already locked.
        """
        pose = infer_pose(list(self.last_active))
        if pose is None:
            return False
        piece, rotation, x, y = pose
        board = Board.empty()
        active = set(self.last_active)
        for row, col in occupied:
            if (row, col) not in active:
                board.rows[row][col] = 1
        return board.can_place(rotations(piece)[rotation], x, y + 1)
