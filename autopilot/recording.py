from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from threading import Event, Lock, Thread

import cv2
import numpy as np

from . import audio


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

    def __init__(self, folder: Path, fps: int = 30, with_audio: bool = False):
        self.folder = folder
        self.fps = fps
        self.with_audio = with_audio
        self.audio_note: str | None = None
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
            sound = audio.LoopbackRecorder() if self.with_audio else None
            if sound is not None and not sound.start():
                self.audio_note, sound = sound.error, None
            # Keep the video on the wall clock (so the sound stays in sync): when the loop runs slow or the
            # game is paused, repeat the last frame instead of letting the clip shorten.
            began = time.monotonic()
            written = 0
            held = None
            while True:
                now = time.monotonic()
                with self._lock:
                    latest = self._latest
                if latest is not None and latest[1].shape[:2] == (height, width):
                    held = latest[1][:size[1], :size[0]]
                if held is not None:
                    due = int((now - began) * self.fps) + 1 - written
                    for _ in range(max(0, min(due, 2 * self.fps))):
                        writer.write(held)
                        written += 1
                if self._done.is_set():
                    break
                self._done.wait(max(0.0, 1 / self.fps - (time.monotonic() - now)))
            last_written = written or None
            writer.release()
            writer = None
            wav = partial.with_suffix(".wav")
            has_sound = sound is not None and sound.stop(wav)
            if last_written is not None:
                if has_sound and final.suffix == ".mp4":
                    with_sound = partial.with_name(final.stem + ".sound.mp4")
                    if audio.mux(partial, wav, with_sound):
                        with_sound.replace(partial)
                    else:
                        self.audio_note = "could not add sound (ffmpeg missing?)"
                partial.replace(final)
                self.path = final
            wav.unlink(missing_ok=True)
        except (OSError, cv2.error) as error:
            self.error = str(error)
        finally:
            if writer is not None:
                writer.release()
            if partial is not None and self.path is None:
                partial.unlink(missing_ok=True)
