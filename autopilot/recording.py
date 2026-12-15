from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from threading import Event, Lock, Thread

import cv2
import numpy as np


PICTURE_ASPECT = 256 / 224  # FCEUX shows the NES picture with 8 overscan lines cut top and bottom


def crop_to_picture(frame: np.ndarray) -> np.ndarray:
    """Crop FCEUX letterbox bars so the clip shows only the game, not the desktop or taskbar."""
    height, width = frame.shape[:2]
    picture_height = round(width / PICTURE_ASPECT)
    if picture_height < height:
        top = (height - picture_height) // 2
        return frame[top:top + picture_height]
    picture_width = round(height * PICTURE_ASPECT)
    if picture_width < width:
        left = (width - picture_width) // 2
        return frame[:, left:left + picture_width]
    return frame


class GameRecording:
    """Encode the latest captured game frame without blocking the input loop."""

    def __init__(self, folder: Path, fps: int = 30):
        self.folder = folder
        self.fps = fps
        self.path: Path | None = None
        self.error: str | None = None
        self._lock = Lock()
        self._done = Event()
        self._latest: tuple[float, np.ndarray] | None = None
        self._worker: Thread | None = None

    def offer(self, frame: np.ndarray) -> None:
        if self._done.is_set():
            return
        frame = crop_to_picture(frame)
        with self._lock:
            self._latest = time.monotonic(), frame
        if self._worker is None:
            self._worker = Thread(target=self._encode, name="video-encoder")
            self._worker.start()

    def pause(self) -> None:
        with self._lock:
            self._latest = None

    def finish(self) -> None:
        self._done.set()
        if self._worker is not None:
            self._worker.join()

    def _encode(self) -> None:
        writer = None
        partial = None
        try:
            with self._lock:
                first = self._latest
            if first is None:
                return
            _, frame = first
            height, width = frame.shape[:2]
            # Video codecs commonly require even dimensions.
            size = width & ~1, height & ~1
            self.folder.mkdir(parents=True, exist_ok=True)
            name = datetime.now().strftime("Tetris-%Y%m%d-%H%M%S-%f")
            final = self.folder / f"{name}.mp4"
            partial = self.folder / f"{name}.partial.mp4"
            writer = cv2.VideoWriter(str(partial), cv2.VideoWriter_fourcc(*"mp4v"), self.fps, size)
            if not writer.isOpened():
                writer.release()
                partial.unlink(missing_ok=True)
                final = self.folder / f"{name}.avi"
                partial = self.folder / f"{name}.partial.avi"
                writer = cv2.VideoWriter(str(partial), cv2.VideoWriter_fourcc(*"MJPG"), self.fps, size)
                if not writer.isOpened():
                    raise OSError("Windows could not open an MP4 or AVI video writer")
            last_written = None
            while True:
                started = time.monotonic()
                with self._lock:
                    latest = self._latest
                if latest is not None:
                    stamp, frame = latest
                    if frame.shape[:2] == (height, width):
                        if stamp != last_written or (not self._done.is_set() and started - stamp < .25):
                            writer.write(frame[:size[1], :size[0]])
                            last_written = stamp
                if self._done.is_set():
                    break
                self._done.wait(max(0.0, 1 / self.fps - (time.monotonic() - started)))
            writer.release()
            writer = None
            if last_written is not None:
                partial.replace(final)
                self.path = final
        except (OSError, cv2.error) as error:
            self.error = str(error)
        finally:
            if writer is not None:
                writer.release()
            if partial is not None and self.path is None:
                partial.unlink(missing_ok=True)
