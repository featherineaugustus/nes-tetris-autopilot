import time

import numpy as np

from autopilot.safety import SafetyMonitor


def test_monitor_rejects_low_confidence_and_stale_frames(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monitor = SafetyMonitor(confidence_threshold=.7)
    image = np.zeros((16, 16, 3), dtype=np.uint8)
    assert not monitor.accept(100.0, .5, image)
    assert monitor.accept(100.0, .9, image)
    now[0] = 102.1
    assert not monitor.accept(102.1, .9, image)
