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


def test_stable_level_ignores_ocr_slips_but_not_restarts():
    from autopilot.vision import stable_level

    # Level 30 read as 0 must not slow the planner down to level-0 gravity.
    assert stable_level(29, 0, 238, 240) == 29
    assert stable_level(29, 30, 238, 240) == 30
    assert stable_level(19, 19, None, None) == 19
    assert stable_level(None, 0, None, None) == 0
    # A new game starts again from its own level.
    assert stable_level(29, 19, 254, 0) == 19
