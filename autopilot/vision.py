from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .config import ROI
from .nes_rules import Board
from .ocr import DigitOCR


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


class Vision:
    def __init__(self, board_roi: ROI, next_roi: ROI | None = None,
                 hud_rois: dict[str, ROI] | None = None,
                 digit_dir: str = "assets/digit_templates"):
        self.board_roi, self.next_roi = board_roi, next_roi
        self.hud_rois = hud_rois or {}
        self.ocr = DigitOCR(digit_dir)
        self.previous: np.ndarray | None = None
        self.recent_changes: dict[tuple[int, int], int] = {}
        self.frame_number = 0
        self.last_active: tuple[tuple[int, int], ...] = ()
        self.last_active_frame = 0
        self.changed_cells: set[tuple[int, int]] = set()
        self.last_hud: dict[str, int] = {}
        self.hud_cache: dict[str, tuple[int | None, float]] = {}

    def recognize(self, frame: np.ndarray) -> VisualState:
        roi = self.board_roi
        image = frame[roi.top:roi.top + roi.height, roi.left:roi.left + roi.width]
        ih, iw = image.shape[:2]
        cells = []
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        for row in range(20):
            for col in range(10):
                x0, x1 = int(col * iw / 10), int((col + 1) * iw / 10)
                y0, y1 = int(row * ih / 20), int((row + 1) * ih / 20)
                sample = hsv[y0 + (y1-y0)//4:y1 - (y1-y0)//4, x0 + (x1-x0)//4:x1 - (x1-x0)//4]
                v, s = float(np.median(sample[:, :, 2])), float(np.median(sample[:, :, 1]))
                cells.append((v > 72, v, s))
        board = Board.empty()
        occupied = [(i // 10, i % 10) for i, (on, _, _) in enumerate(cells) if on]
        temporal = self._changed_piece(image, occupied)
        white_cells = [(i // 10, i % 10) for i, (on, v, s) in enumerate(cells)
                       if on and v > 160 and s < 100]
        full_board = len(occupied) >= 180
        color_active = [] if full_board else self._find_piece(white_cells)
        active = [] if full_board else color_active or temporal
        if not active and not full_board and self.last_active:
            stale_frames = self.frame_number - self.last_active_frame
            if stale_frames <= 60 and set(self.last_active) <= set(occupied):
                active = list(self.last_active)
        if active and self.changed_cells:
            self.last_active_frame = self.frame_number
        self.last_active = tuple(active)
        for r, c in occupied:
            if (r, c) not in active:
                board.rows[r][c] = 1
        next_piece = self._read_next(frame)
        if self.frame_number % 6 == 0 or not self.hud_cache:
            for name, roi in self.hud_rois.items():
                self.hud_cache[name] = self._read_hud(frame, name, roi)
        readings = self.hud_cache
        score, _ = readings.get("score", (None, 0.0))
        level, _ = readings.get("level", (None, 0.0))
        lines, _ = readings.get("lines", (None, 0.0))
        if score is not None:
            self.last_hud["score"] = score
        if level is not None:
            self.last_hud["level"] = level
        if lines is not None:
            self.last_hud["lines"] = lines
        score = self.last_hud.get("score", score)
        level = self.last_hud.get("level", level)
        lines = self.last_hud.get("lines", lines)
        confidence = 0.48 if full_board else 0.92 if color_active else 0.78 if len(active) == 4 else 0.48
        return VisualState(board, active, next_piece, score, level, lines, confidence,
                           game_over=full_board)

    def _find_piece(self, cells: list[tuple[int, int]]) -> list[tuple[int, int]]:
        """Find an exact four-cell tetromino among the active piece's white tiles."""
        from .nes_rules import rotations
        available = set(cells)
        if len(available) < 4:
            return []
        candidates = []
        for name in "IOTSZJL":
            for shape in rotations(name):
                for y in range(-2, 20):
                    for x in range(-2, 10):
                        pose = {(y + sy, x + sx) for sx, sy in shape}
                        if pose <= available:
                            recent_hits = len(pose & self.changed_cells)
                            previous_hits = len(pose & set(self.last_active))
                            if not recent_hits:
                                continue
                            center_penalty = abs(sum(c for _, c in pose) / 4 - 4.5)
                            candidates.append((recent_hits * 10 + previous_hits * 2,
                                               -center_penalty, tuple(sorted(pose))))
        if not candidates:
            return []
        return list(max(candidates)[-1])

    def _read_hud(self, frame: np.ndarray, name: str, roi: ROI) -> tuple[int | None, float]:
        image = frame[roi.top:roi.top + roi.height, roi.left:roi.left + roi.width]
        digit_count = {"score": 6, "level": 2, "lines": 3}.get(name)
        text, confidence = self.ocr.read(image, digit_count)
        if confidence < 0.58:
            return None, confidence
        try:
            return int(text) if text else None, confidence
        except ValueError:
            return None, 0.0

    def _changed_piece(self, image: np.ndarray, occupied: list[tuple[int, int]]) -> list[tuple[int, int]]:
        self.frame_number += 1
        self.changed_cells = set()
        if self.previous is None or self.previous.shape != image.shape:
            self.previous = image.copy()
            return []
        # Newly changing occupied cells are a conservative active-piece hypothesis.
        diff = cv2.absdiff(image, self.previous)
        h, w = image.shape[:2]
        changed = set()
        for r, c in occupied:
            cell_diff = diff[int(r*h/20):int((r+1)*h/20), int(c*w/10):int((c+1)*w/10)]
            if float(np.mean(cell_diff)) > 9:
                changed.add((r, c))
        for cell in changed:
            self.recent_changes[cell] = self.frame_number
        self.changed_cells = changed
        self.recent_changes = {cell: t for cell, t in self.recent_changes.items() if self.frame_number - t <= 40}
        self.previous = image.copy()
        # Match each tetromino pose against current occupied cells. Favor candidates
        # containing recently changed cells, then the smallest settled-cell overlap.
        from .nes_rules import rotations
        occupied_set = set(occupied)
        candidates = []
        for name in "IOTSZJL":
            for shape in rotations(name):
                for dy in range(-1, 20):
                    for dx in range(-2, 10):
                        pose = {(dy + sy, dx + sx) for sx, sy in shape}
                        if pose <= occupied_set:
                            hits = len(pose & changed)
                            if hits:
                                overlap = len(pose & set(self.last_active))
                                center_penalty = abs(sum(c for _, c in pose) / 4 - 4.5)
                                candidates.append((hits * 10 + overlap * 2 - center_penalty,
                                                   tuple(sorted(pose))))
        if not candidates:
            return []
        chosen = max(candidates, key=lambda item: item[0])[1]
        return list(chosen)

    def _read_next(self, frame: np.ndarray) -> str | None:
        if not self.next_roi:
            return None
        # Tetromino preview matching via occupied-cell silhouette at 4x4.
        roi = self.next_roi
        image = frame[roi.top:roi.top+roi.height, roi.left:roi.left+roi.width]
        if image.size == 0:
            return None
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        mask = hsv[:, :, 2] > 72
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
