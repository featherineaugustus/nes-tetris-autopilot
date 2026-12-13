from autopilot.runner import action_reached, input_timing, next_action


def test_runner_moves_before_soft_dropping():
    assert next_action(("right", "rotate_a"), 4, 18) == "right"
    assert next_action((), 4, 18) == "down"
    assert next_action((), 18, 18) is None


def test_input_timing_gets_faster_with_gravity():
    slow_hold, slow_interval = input_timing(0)
    fast_hold, fast_interval = input_timing(29)
    assert slow_hold == .045
    assert fast_hold == 1 / 60
    assert fast_interval < slow_interval


def test_runner_confirms_both_rotation_directions():
    assert action_reached("rotate_a", "T", (0, 3, 5), (1, 3, 5))
    assert action_reached("rotate_b", "T", (0, 3, 5), (3, 3, 5))
