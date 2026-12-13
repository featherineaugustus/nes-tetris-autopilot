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
        active = self._changed_piece(image, occupied)
        for r, c in occupied:
            if (r, c) not in active:
                board.rows[r][c] = 1
        next_piece = self._read_next(frame)
        readings = {name: self._read_hud(frame, roi) for name, roi in self.hud_rois.items()}
        score, _ = readings.get("score", (None, 0.0))
        level, _ = readings.get("level", (None, 0.0))
        lines, _ = readings.get("lines", (None, 0.0))
        return VisualState(board, active, next_piece, score, level, lines,
                           0.86 if len(active) == 4 else 0.48)

    def _read_hud(self, frame: np.ndarray, roi: ROI) -> tuple[int | None, float]:
        image = frame[roi.top:roi.top + roi.height, roi.left:roi.left + roi.width]
        text, confidence = self.ocr.read(image)
        try:
            return int(text) if text else None, confidence
        except ValueError:
            return None, 0.0

    def _changed_piece(self, image: np.ndarray, occupied: list[tuple[int, int]]) -> list[tuple[int, int]]:
        self.frame_number += 1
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
        self.recent_changes = {cell: t for cell, t in self.recent_changes.items() if self.frame_number - t <= 40}
        self.previous = image.copy()
        # Match each tetromino pose against current occupied cells. Favor candidates
        # containing recently changed cells, then the smallest settled-cell overlap.
        from .nes_rules import rotations
        occupied_set = set(occupied)
        recent = {cell for cell, t in self.recent_changes.items() if self.frame_number - t <= 15}
        candidates = []
        for name in "IOTSZJL":
            for shape in rotations(name):
                for dy in range(-1, 20):
                    for dx in range(-2, 10):
                        pose = {(dy + sy, dx + sx) for sx, sy in shape}
                        if pose <= occupied_set:
                            hits = len(pose & recent)
                            if hits:
                                candidates.append((hits, -len(pose - recent), pose))
        if not candidates:
            return []
        chosen = max(candidates, key=lambda item: (item[0], item[1]))[2]
        return sorted(chosen)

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
        shapes = {
            "I": [(0,1),(1,1),(2,1),(3,1)], "O": [(1,1),(2,1),(1,2),(2,2)],
            "T": [(1,0),(0,1),(1,1),(2,1)], "S": [(1,0),(2,0),(0,1),(1,1)],
            "Z": [(0,0),(1,0),(1,1),(2,1)], "J": [(0,0),(0,1),(1,1),(2,1)],
            "L": [(2,0),(0,1),(1,1),(2,1)]}
        cells = grid
        for name, shape in shapes.items():
            minx, miny = min(x for x,y in shape), min(y for x,y in shape)
            norm = {(x-minx,y-miny) for x,y in shape}
            minx, miny = min(x for x,y in cells), min(y for x,y in cells)
            if {(x-minx,y-miny) for x,y in cells} == norm:
                return name
        return None
