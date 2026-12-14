from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


class DigitOCR:
    """Small digit OCR with built-in 3x5 glyphs and optional local overrides."""
    GLYPHS = {
        "0": ("111", "101", "101", "101", "111"),
        "1": ("010", "110", "010", "010", "111"),
        "2": ("111", "001", "111", "100", "111"),
        "3": ("111", "001", "111", "001", "111"),
        "4": ("101", "101", "111", "001", "001"),
        "5": ("111", "100", "111", "001", "111"),
        "6": ("111", "100", "111", "101", "111"),
        "7": ("111", "001", "010", "010", "010"),
        "8": ("111", "101", "111", "101", "111"),
        "9": ("111", "101", "111", "001", "111"),
    }

    def __init__(self, directory: str | Path):
        self.templates: dict[str, np.ndarray] = {}
        for digit in "0123456789":
            path = Path(directory) / f"{digit}.png"
            if path.exists():
                image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
                if image is not None:
                    self.templates[digit] = self._normalize(image)

    @staticmethod
    def _small(image: np.ndarray) -> np.ndarray:
        if image.ndim == 3:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        _, binary = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        ys, xs = np.where(binary > 0)
        if not len(xs):
            return np.zeros((5, 3), dtype=np.uint8)
        glyph = binary[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        return (cv2.resize(glyph, (3, 5), interpolation=cv2.INTER_AREA) > 100).astype(np.uint8)

    @classmethod
    def _builtins(cls) -> dict[str, np.ndarray]:
        return {digit: np.array([[int(bit) for bit in row] for row in glyph], dtype=np.uint8)
                for digit, glyph in cls.GLYPHS.items()}

    @staticmethod
    def _normalize(image: np.ndarray) -> np.ndarray:
        _, binary = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        ys, xs = np.where(binary > 0)
        if len(xs):
            binary = binary[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        return cv2.resize(binary, (16, 24), interpolation=cv2.INTER_AREA)

    @staticmethod
    def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
        edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
        return list(zip(edges[::2], edges[1::2]))

    def read_hud(self, image: np.ndarray, digit_count: int, expected_center: float) -> tuple[str | None, float]:
        """Find the digit row inside a vertically padded HUD crop."""
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        if gray.max() < 120:
            return None, 0.0
        mask = gray >= max(120, int(gray.max()) * .66)
        pitch = image.shape[1] / digit_count
        rows = [(a, b) for a, b in self._runs(mask.any(axis=1))
                if .54 * pitch <= b - a <= 1.2 * pitch]
        if not rows:
            return None, 0.0
        top, bottom = min(rows, key=lambda run: abs(sum(run) / 2 - expected_center))
        if abs((top + bottom) / 2 - expected_center) > .45 * pitch:
            return None, 0.0
        return self.read(mask[top:bottom].astype(np.uint8) * 255, digit_count)

    @staticmethod
    def _stroke_digit(crop: np.ndarray, guess: str) -> str:
        if guess in ("0", "4", "5", "8", "9"):
            shape = cv2.resize(crop, (24, 24), interpolation=cv2.INTER_AREA) > 127
            # The diagonal left side of a 4 shrinks away in a coarse template.
            # Its crossbar and lower-right stem are still visible at this scale.
            if (shape[11:19].mean(axis=1).max() >= .75
                    and not shape[-5:, :13].any()
                    and shape[-5:, 13:].mean() >= .2):
                return "4"
        if guess in ("0", "5"):
            middle = shape[10:14]
            if (middle[:, :7].mean() >= .4 and middle[:, -7:].mean() >= .4
                    and middle[:, 8:16].mean() < .25):
                return "0"
            contours, hierarchy = cv2.findContours(crop, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
            if hierarchy is not None and any(
                parent >= 0 and cv2.contourArea(contour) >= crop.size * .13
                for contour, (_, _, _, parent) in zip(contours, hierarchy[0])
            ):
                return "0"
            return "5"
        if guess in ("2", "7"):
            bottom = crop[-max(1, round(crop.shape[0] * .16)):]
            width = np.count_nonzero(bottom, axis=1).max() / crop.shape[1]
            return "2" if width >= .72 else "7"
        return guess

    def read(self, image: np.ndarray, digit_count: int | None = None) -> tuple[str | None, float]:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        segments = self._runs(binary.any(axis=0)) if digit_count else []
        if digit_count and len(segments) == digit_count:
            boxes = [(start, 0, end - start, binary.shape[0]) for start, end in segments]
        elif digit_count and binary.shape[1] / digit_count >= 12:
            slot = binary.shape[1] / digit_count
            boxes = [(round(i * slot), 0, round((i + 1) * slot) - round(i * slot), binary.shape[0])
                     for i in range(digit_count)]
        else:
            contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            boxes = sorted((cv2.boundingRect(c) for c in contours if cv2.contourArea(c) >= 2),
                           key=lambda b: b[0])
        digits, confidences = [], []
        builtins = self._builtins()
        for x, y, w, h in boxes:
            crop = binary[y:y + h, x:x + w]
            if digit_count:
                ys, xs = np.where(crop > 0)
                if not len(xs):
                    return None, 0.0
                crop = crop[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
            if len(self.templates) == 10:
                glyph = self._normalize(crop)
                scores = {d: 1.0 - float(np.mean(cv2.absdiff(glyph, t))) / 255.0
                          for d, t in self.templates.items()}
            else:
                glyph = self._small(crop)
                scores = {d: 1.0 - float(np.mean(np.abs(glyph.astype(np.float32) - template)))
                          for d, template in builtins.items()}
            digit = max(scores, key=scores.get)
            digits.append(self._stroke_digit(crop, digit) if len(self.templates) < 10 else digit)
            confidences.append(scores[digit])
        if not digits or (digit_count and len(digits) != digit_count):
            return None, 0.0
        confidence = min(confidences)
        return ("".join(digits), confidence) if confidence >= .48 else (None, confidence)
