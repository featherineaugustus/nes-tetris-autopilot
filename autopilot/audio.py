"""Optional capture of the emulator's sound, for clips that should have audio.

This records what Windows plays (WASAPI loopback); it never reads emulator memory and the bot never
uses it to decide anything. Windows delivers no audio while the output is silent, so each chunk is
placed on the timeline by its arrival time and the gaps are filled with silence. Needs the optional
``pyaudiowpatch`` package; without it recording just has no sound.
"""
from __future__ import annotations

import shutil
import subprocess
import time
import wave
from pathlib import Path
from threading import Lock

import numpy as np


def available() -> bool:
    try:
        import pyaudiowpatch  # noqa: F401
    except ImportError:
        return False
    return True


def ffmpeg_path() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return None


class LoopbackRecorder:
    """Record the default output device until ``stop`` and write it to a WAV file."""

    def __init__(self) -> None:
        self.error: str | None = None
        self._chunks: list[tuple[float, bytes]] = []
        self._lock = Lock()
        self._stream = None
        self._pa = None
        self._started = 0.0
        self._rate = 48000
        self._channels = 2

    def start(self) -> bool:
        try:
            import pyaudiowpatch as pyaudio
            self._pa = pyaudio.PyAudio()
            device = self._pa.get_default_wasapi_loopback()
            self._rate = int(device["defaultSampleRate"])
            self._channels = int(device["maxInputChannels"])

            def callback(data, frame_count, time_info, status):  # noqa: ANN001
                with self._lock:
                    self._chunks.append((time.monotonic(), data))
                return None, pyaudio.paContinue

            self._started = time.monotonic()
            self._stream = self._pa.open(format=pyaudio.paInt16, channels=self._channels, rate=self._rate,
                                         input=True, input_device_index=device["index"],
                                         frames_per_buffer=1024, stream_callback=callback)
            return True
        except Exception as error:  # no device, no package, or exclusive-mode audio
            self.error = f"audio capture unavailable: {error}"
            self._close()
            return False

    def _close(self) -> None:
        try:
            if self._stream is not None:
                self._stream.stop_stream()
                self._stream.close()
        finally:
            self._stream = None
            if self._pa is not None:
                self._pa.terminate()
                self._pa = None

    def stop(self, path: Path) -> bool:
        """Write the timeline to ``path`` as a WAV file; return False when nothing was captured."""
        ended = time.monotonic()
        self._close()
        with self._lock:
            chunks = list(self._chunks)
        if not chunks:
            return False
        total = max(1, round((ended - self._started) * self._rate))
        track = np.zeros((total, self._channels), np.int16)
        for arrived, data in chunks:
            samples = np.frombuffer(data, np.int16).reshape(-1, self._channels)
            begin = round((arrived - self._started) * self._rate) - len(samples)
            begin = max(0, min(begin, total - 1))
            end = min(total, begin + len(samples))
            track[begin:end] = samples[:end - begin]
        with wave.open(str(path), "wb") as out:
            out.setnchannels(self._channels)
            out.setsampwidth(2)
            out.setframerate(self._rate)
            out.writeframes(track.tobytes())
        return True


def mux(video: Path, wav: Path, output: Path) -> bool:
    """Add the sound to the video without re-encoding the picture."""
    ffmpeg = ffmpeg_path()
    if ffmpeg is None:
        return False
    result = subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(video), "-i", str(wav),
         "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
         "-shortest", "-movflags", "+faststart", str(output)],
        capture_output=True, timeout=600)
    return result.returncode == 0 and output.exists()
