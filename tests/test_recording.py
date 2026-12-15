import numpy as np

from autopilot.recording import crop_to_picture


def test_crop_removes_letterbox_bars_and_keeps_the_nes_aspect():
    frame = np.zeros((1344, 1152, 4), np.uint8)
    frame[168:1176] = 255  # the 8:7 NES picture, centered in a taller window
    cropped = crop_to_picture(frame)
    assert cropped.shape[:2] == (1008, 1152)
    assert cropped.min() == 255


def test_crop_trims_side_bars_of_a_wide_window_and_leaves_exact_pictures_alone():
    wide = np.zeros((700, 1000, 3), np.uint8)
    assert crop_to_picture(wide).shape[:2] == (700, 800)
    exact = np.zeros((672, 768, 3), np.uint8)
    assert crop_to_picture(exact).shape == exact.shape
