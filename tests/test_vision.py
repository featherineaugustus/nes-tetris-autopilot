import numpy as np

from autopilot.config import ROI
from autopilot.vision import Vision


def test_vision_reads_bright_locked_cells_from_synthetic_board():
    image = np.zeros((200, 100, 3), dtype=np.uint8)
    image[180:190, 10:20] = (255, 255, 255)
    image[190:200, 10:20] = (255, 255, 255)
    vision = Vision(ROI(0, 0, 100, 200))
    state = vision.recognize(image)
    assert state.board.rows[18][1] == 1
    assert state.board.rows[19][1] == 1
    assert sum(map(sum, state.board.rows)) == 2


def test_next_preview_shape_recognition():
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    # A saturated, blocky T silhouette in the preview ROI.
    frame[10:20, 30:40] = (255, 0, 0)
    frame[20:30, 20:30] = (255, 0, 0)
    frame[20:30, 30:40] = (255, 0, 0)
    frame[20:30, 40:50] = (255, 0, 0)
    vision = Vision(ROI(60, 40, 40, 40), ROI(20, 10, 30, 20))
    assert vision.recognize(frame).next_piece == "T"
