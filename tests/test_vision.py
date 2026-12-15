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


def test_vision_abstains_when_calibration_size_does_not_match():
    frame = np.zeros((200, 100, 3), dtype=np.uint8)
    vision = Vision(ROI(0, 0, 100, 200), expected_size=(100, 100))
    state = vision.recognize(frame)
    assert state.confidence == 0.0
    assert state.active_cells == []


def test_next_preview_shape_recognition():
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    # A saturated, blocky T silhouette in the preview ROI.
    frame[10:20, 30:40] = (255, 0, 0)
    frame[20:30, 20:30] = (255, 0, 0)
    frame[20:30, 30:40] = (255, 0, 0)
    frame[20:30, 40:50] = (255, 0, 0)
    vision = Vision(ROI(60, 40, 40, 40), ROI(20, 10, 30, 20))
    assert vision.recognize(frame).next_piece == "T"


def test_next_preview_recognizes_rotated_t():
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    frame[10:20, 20:50] = (0, 120, 255)
    frame[20:30, 30:40] = (0, 120, 255)
    vision = Vision(ROI(60, 40, 40, 40), ROI(20, 10, 30, 20))
    assert vision.recognize(frame).next_piece == "T"


def test_white_active_t_piece_separated_from_colored_stack():
    roi = ROI(0, 0, 100, 200)
    frame = np.zeros((200, 100, 3), dtype=np.uint8)
    frame[190:200, 0:10] = (0, 0, 220)
    t_cells = [(5, 4), (6, 3), (6, 4), (6, 5)]
    for row, col in t_cells:
        frame[row*10:(row+1)*10, col*10:(col+1)*10] = (255, 255, 255)
    vision = Vision(roi)
    vision.recognize(frame)
    changed = frame.copy()
    changed[5*10+1:5*10+9, 4*10+1:4*10+9] = (200, 200, 200)
    state = vision.recognize(changed)
    assert state.active_cells == t_cells
    assert sum(map(sum, state.board.rows)) == 1


def test_active_piece_tracks_movement_and_holds_between_changed_frames():
    roi = ROI(0, 0, 100, 200)
    frame = np.zeros((200, 100, 3), dtype=np.uint8)
    cells = [(5, 4), (6, 3), (6, 4), (6, 5)]
    for row, col in cells:
        frame[row*10:(row+1)*10, col*10:(col+1)*10] = (255, 255, 255)
    vision = Vision(roi)
    vision.recognize(frame)
    changed = frame.copy()
    changed[50:60, 40:50] = (200, 200, 200)
    first = vision.recognize(changed)
    still = vision.recognize(changed)
    assert first.active_cells == cells
    assert still.active_cells == cells
    moved = np.zeros_like(frame)
    for row, col in cells:
        moved[(row+1)*10:(row+2)*10, col*10:(col+1)*10] = (255, 255, 255)
    next_state = vision.recognize(moved)
    assert next_state.active_cells == [(row+1, col) for row, col in cells]


def test_locked_piece_is_not_reused_as_a_stale_active_piece():
    roi = ROI(0, 0, 100, 200)
    frame = np.zeros((200, 100, 3), dtype=np.uint8)
    cells = [(18, 4), (19, 3), (19, 4), (19, 5)]
    for row, col in cells:
        frame[row*10:(row+1)*10, col*10:(col+1)*10] = (255, 255, 255)
    vision = Vision(roi)
    vision.recognize(frame)
    changed = frame.copy()
    changed[181:189, 41:49] = (200, 200, 200)
    vision.recognize(changed)
    settled = vision.recognize(changed)
    assert settled.active_cells == []
    assert sum(map(sum, settled.board.rows)) == 4


def test_full_game_over_stripes_are_not_misread_as_a_piece():
    frame = np.full((200, 100, 3), 255, dtype=np.uint8)
    state = Vision(ROI(0, 0, 100, 200)).recognize(frame)
    assert state.game_over
    assert state.active_cells == []
    assert state.confidence < 0.72


def _preview_frame(cells: list[tuple[int, int]], *, white: bool, left: int = 40, top: int = 30,
                   size: int = 25) -> np.ndarray:
    frame = np.zeros((140, 260, 3), np.uint8)
    for col, row in cells:
        x, y = left + col * (size + 3), top + row * (size + 3)
        frame[y:y + size, x:x + size] = (10, 40, 220)  # red border (BGR)
        inner = (250, 250, 250) if white else (10, 40, 220)
        frame[y + 4:y + size - 4, x + 4:x + size - 4] = inner
    return frame


def test_next_piece_reads_white_tile_previews_wider_than_the_calibrated_box():
    # Some level palettes draw I, T and O as white squares with a thin colored border, and a
    # horizontal I is wider than the box calibrated on the other pieces.
    roi = ROI(50, 20, 100, 70)
    vision = Vision(ROI(0, 0, 100, 200), roi)
    i_piece = _preview_frame([(0, 0), (1, 0), (2, 0), (3, 0)], white=True, left=40, top=40)
    t_piece = _preview_frame([(0, 0), (1, 0), (2, 0), (1, 1)], white=True, left=60, top=30)
    o_piece = _preview_frame([(0, 0), (1, 0), (0, 1), (1, 1)], white=True, left=80, top=30)
    z_piece = _preview_frame([(0, 0), (1, 0), (1, 1), (2, 1)], white=False, left=60, top=30)
    assert vision._read_next(i_piece) == "I"
    assert vision._read_next(t_piece) == "T"
    assert vision._read_next(o_piece) == "O"
    assert vision._read_next(z_piece) == "Z"
