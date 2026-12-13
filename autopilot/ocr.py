from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


class DigitOCR:
    """Template OCR; templates are PNGs named 0.png through 9.png."""
    def __init__(self, directory: str | Path):
        self.templates: dict[str, np.ndarray] = {}
        for digit in "0123456789":
            path = Path(directory) / f"{digit}.png"
            if path.exists():
                image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
                if image is not None:
                    self.templates[digit] = self._normalize(image)

    @staticmethod
    def _normalize(image: np.ndarray) -> np.ndarray:
        _, binary = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        ys, xs = np.where(binary > 0)
        if len(xs):
            binary = binary[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        return cv2.resize(binary, (16, 24), interpolation=cv2.INTER_AREA)

    def read(self, image: np.ndarray) -> tuple[str | None, float]:
        if len(self.templates) < 10:
            return None, 0.0
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        boxes = sorted((cv2.boundingRect(c) for c in contours if cv2.contourArea(c) >= 2), key=lambda b: b[0])
        digits, confidences = [], []
        for x, y, w, h in boxes:
            glyph = self._normalize(binary[y:y + h, x:x + w])
            scores = {d: 1.0 - float(np.mean(cv2.absdiff(glyph, t))) / 255.0 for d, t in self.templates.items()}
            digit = max(scores, key=scores.get)
            digits.append(digit)
            confidences.append(scores[digit])
        return ("".join(digits), min(confidences)) if digits else (None, 0.0)
