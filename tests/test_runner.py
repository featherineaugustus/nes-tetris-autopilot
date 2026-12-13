from autopilot.runner import next_action


def test_runner_moves_before_soft_dropping():
    assert next_action(("right", "rotate_a"), 4, 18) == "right"
    assert next_action((), 4, 18) == "down"
    assert next_action((), 18, 18) is None
