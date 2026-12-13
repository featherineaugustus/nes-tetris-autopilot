from __future__ import annotations

import hashlib
import time


class SafetyMonitor:
    def __init__(self, max_stale_seconds: float = 0.5, confidence_threshold: float = 0.72):
        self.max_stale_seconds = max_stale_seconds
        self.confidence_threshold = confidence_threshold
        self.last_capture = 0.0
        self.last_frame_change = 0.0
        self.last_frame_digest: bytes | None = None
        self.mismatch_count = 0

    def accept(self, captured_at: float, confidence: float, image=None) -> bool:
        now = time.monotonic()
        if now - captured_at > self.max_stale_seconds or confidence < self.confidence_threshold:
            return False
        if image is not None:
            digest = hashlib.blake2b(image[::8, ::8].tobytes(), digest_size=8).digest()
            if digest != self.last_frame_digest:
                self.last_frame_digest = digest
                self.last_frame_change = captured_at
            elif captured_at - self.last_frame_change > 2.0:
                return False
        self.last_capture = captured_at
        return True

    def mismatch(self) -> bool:
        self.mismatch_count += 1
        return self.mismatch_count < 3
