import wave

import numpy as np

from autopilot.audio import LoopbackRecorder


def test_chunks_are_placed_by_arrival_time_and_gaps_stay_silent(tmp_path):
    recorder = LoopbackRecorder()
    recorder._rate, recorder._channels, recorder._started = 1000, 2, 100.0
    loud = (np.full((100, 2), 1000, np.int16)).tobytes()
    # 0.1 s of sound arrives at t=0.1 s and again at t=0.9 s; nothing in between (silence is not delivered).
    recorder._chunks = [(100.1, loud), (100.9, loud)]
    recorder._close = lambda: None  # no real device in this test
    import time
    real = time.monotonic
    time.monotonic = lambda: 101.0
    try:
        assert recorder.stop(tmp_path / "x.wav")
    finally:
        time.monotonic = real
    with wave.open(str(tmp_path / "x.wav")) as wav:
        assert wav.getframerate() == 1000 and wav.getnchannels() == 2
        samples = np.frombuffer(wav.readframes(wav.getnframes()), np.int16).reshape(-1, 2)
    assert len(samples) == 1000
    assert samples[0:100].min() == 1000  # a chunk is placed so that it ends at its arrival time
    assert samples[100:800].max() == 0  # the gap with no delivered audio is silence
    assert samples[800:900].min() == 1000
    assert samples[900:].max() == 0


def test_nothing_captured_writes_no_file(tmp_path):
    recorder = LoopbackRecorder()
    recorder._close = lambda: None
    assert recorder.stop(tmp_path / "none.wav") is False
    assert not (tmp_path / "none.wav").exists()
