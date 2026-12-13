from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np


@dataclass
class CapturedFrame:
    image: np.ndarray
    timestamp: float
    window: object


class FceuxCapture:
    """Capture the visible FCEUX client area. Never reads emulator memory."""
    def __init__(self, title_contains: str):
        if __import__("sys").platform != "win32":
            raise RuntimeError("FCEUX window capture is supported on Windows only")
        import win32gui
        import mss
        self.gui = win32gui
        self.screen = mss.mss()
        self.title_contains = title_contains.casefold()

    def close(self) -> None:
        self.screen.close()

    def find_window(self) -> int:
        matches: list[int] = []
        def visit(hwnd: int, _: object) -> None:
            if self.gui.IsWindowVisible(hwnd) and self.title_contains in self.gui.GetWindowText(hwnd).casefold():
                matches.append(hwnd)
        self.gui.EnumWindows(visit, None)
        if not matches:
            raise RuntimeError(f"No visible window containing {self.title_contains!r} was found")
        return matches[0]

    def capture(self) -> CapturedFrame:
        hwnd = self.find_window()
        left, top, right, bottom = self.gui.GetClientRect(hwnd)
        x, y = self.gui.ClientToScreen(hwnd, (left, top))
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0 or self.gui.IsIconic(hwnd):
            raise RuntimeError("FCEUX is minimized or has no visible client area")
        raw = np.asarray(self.screen.grab({"left": x, "top": y, "width": width, "height": height}))
        return CapturedFrame(raw[:, :, :3].copy(), time.monotonic(), hwnd)

    def is_focused(self, hwnd: int) -> bool:
        return self.gui.GetForegroundWindow() == hwnd and not self.gui.IsIconic(hwnd)
