from __future__ import annotations

import ctypes
import time
from threading import Event, RLock

import win32gui
from pynput import keyboard

from .nes_rules import HYPERTAP_FRAMES


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("dwExtraInfo", ctypes.c_size_t)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_size_t)]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", ctypes.c_ulong), ("wParamL", ctypes.c_ushort),
                ("wParamH", ctypes.c_ushort)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("payload",)
    _fields_ = [("type", ctypes.c_ulong), ("payload", _INPUTUNION)]


def precise_sleep(seconds: float) -> None:
    """Sleep accurately: Windows timers are coarse, so spin for the final stretch."""
    end = time.perf_counter() + seconds
    while (left := end - time.perf_counter()) > 0:
        if left > .003:
            time.sleep(left - .002)


class SafeController:
    """Inject configured scan-code presses only while FCEUX is foreground."""
    SCAN = {"left": 0x4B, "right": 0x4D, "down": 0x50, "up": 0x48,
            "x": 0x2D, "z": 0x2C, "a": 0x1E, "s": 0x1F,
            "space": 0x39, "enter": 0x1C}
    EXTENDED_KEYS = {"left", "right", "down", "up"}
    KEYEVENTF_EXTENDEDKEY, KEYEVENTF_SCANCODE, KEYEVENTF_KEYUP = 0x0001, 0x0008, 0x0002
    INPUT_KEYBOARD = 1

    def __init__(self, bindings: dict[str, str], stop_key: str = "esc"):
        self.bindings = bindings
        self.stop_key = stop_key.casefold()
        self.stop = Event()
        self.guard = RLock()
        self.held: set[str] = set()
        self.listener: keyboard.Listener | None = None

    def start(self) -> None:
        self.listener = keyboard.Listener(on_press=self._on_press)
        self.listener.daemon = True
        self.listener.start()

    def _on_press(self, key) -> None:
        custom = (isinstance(key, keyboard.KeyCode) and key.char is not None
                  and key.char.casefold() == self.stop_key)
        if key == keyboard.Key.esc or custom:
            self.stop.set()
            self.release_all()

    def _send(self, key: str, up: bool) -> None:
        normalized = key.casefold()
        scan = self.SCAN.get(normalized)
        if scan is None:
            raise ValueError(f"Unsupported key {key!r}; use a documented key name")
        flags = self._flags(normalized, up)
        inp = _INPUT(self.INPUT_KEYBOARD, _INPUTUNION(ki=_KEYBDINPUT(0, scan, flags, 0, 0)))
        if ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp)) != 1:
            raise OSError("SendInput failed")

    @classmethod
    def _flags(cls, key: str, up: bool) -> int:
        flags = cls.KEYEVENTF_SCANCODE
        if key.casefold() in cls.EXTENDED_KEYS:
            flags |= cls.KEYEVENTF_EXTENDEDKEY
        if up:
            flags |= cls.KEYEVENTF_KEYUP
        return flags

    def press(self, action: str, hwnd: int, duration: float = 0.045) -> bool:
        keys = tuple(dict.fromkeys(self.bindings[name] for name in action.split("+")))
        pressed = []
        try:
            with self.guard:
                if self.stop.is_set() or win32gui.GetForegroundWindow() != hwnd:
                    return False
                for key in keys:
                    self._send(key, False)
                    self.held.add(key)
                    pressed.append(key)
            self.stop.wait(duration)
            return not self.stop.is_set()
        finally:
            with self.guard:
                for key in pressed:
                    self._release(key)

    def tap_burst(self, action: str, count: int, hwnd: int,
                  frame_seconds: float = 1 / 60) -> bool:
        """Send fresh press edges rapidly, with a release frame between taps."""
        if action not in ("left", "right"):
            raise ValueError("tap_burst only supports horizontal directions")
        if count < 1:
            return True
        key = self.bindings[action]
        for index in range(count):
            with self.guard:
                if self.stop.is_set() or win32gui.GetForegroundWindow() != hwnd:
                    return False
                self._send(key, False)
                self.held.add(key)
            time.sleep(frame_seconds)
            with self.guard:
                self._release(key)
            if index + 1 < count:
                time.sleep(frame_seconds)
        return not self.stop.is_set()

    def play_sequence(self, actions: tuple[str, ...], hwnd: int,
                      frame_seconds: float = 1 / 60) -> bool:
        """Send a whole route open-loop at the NES ceiling (30 Hz): a one-frame press, then a one-frame release.

        Paired actions (for example ``left+rotate_a``) press together so a shift and
        a rotation share a frame, as the NES allows.
        """
        for index, action in enumerate(actions):
            keys = tuple(dict.fromkeys(self.bindings[name] for name in action.split("+")))
            with self.guard:
                if self.stop.is_set() or win32gui.GetForegroundWindow() != hwnd:
                    return False
                for key in keys:
                    self._send(key, False)
                    self.held.add(key)
            precise_sleep(frame_seconds)
            with self.guard:
                for key in keys:
                    self._release(key)
            if index + 1 < len(actions):
                precise_sleep(frame_seconds * (HYPERTAP_FRAMES - 1))
        return not self.stop.is_set()

    def _release(self, key: str) -> None:
        if key in self.held:
            self._send(key, True)
            self.held.discard(key)

    def release_all(self) -> None:
        with self.guard:
            for key in tuple(self.held):
                try:
                    self._release(key)
                except OSError:
                    self.held.discard(key)

    def close(self) -> None:
        self.stop.set()
        self.release_all()
        if self.listener:
            self.listener.stop()
