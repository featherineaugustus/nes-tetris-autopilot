from autopilot.tracker import infer_pose


def test_tracker_recognizes_piece_and_pose():
    pose = infer_pose([(5, 4), (6, 3), (6, 4), (6, 5)])
    assert pose is not None
    assert pose[0] == "T"
    assert (pose[2], pose[3]) == (3, 5)


def test_tracker_rejects_non_tetromino():
    assert infer_pose([(0, 0), (0, 1), (1, 1)]) is None
