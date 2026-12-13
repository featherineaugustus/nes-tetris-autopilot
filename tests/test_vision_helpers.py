from autopilot.tracker import infer_pose
from autopilot.nes_rules import rotations


def test_tracker_recognizes_piece_and_pose():
    pose = infer_pose([(5, 4), (6, 3), (6, 4), (6, 5)])
    assert pose is not None
    assert pose[0] == "T"
    assert (pose[2], pose[3]) == (3, 5)


def test_tracker_rejects_non_tetromino():
    assert infer_pose([(0, 0), (0, 1), (1, 1)]) is None


def test_tracker_distinguishes_i_t_and_l():
    for piece in ("I", "T", "L"):
        shape = rotations(piece)[0]
        cells = [(8 + y, 2 + x) for x, y in shape]
        pose = infer_pose(cells)
        assert pose is not None and pose[0] == piece
