from autopilot.runner import action_reached, input_timing, next_action, next_actions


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
    assert action_reached("rotate_b", "T", (0, 3, 5), (3, 4, 5))
    assert not action_reached("rotate_b", "T", (0, 3, 5), (3, 3, 5))
    assert action_reached(("left+rotate_a",), "T", (0, 3, 5), (1, 2, 6))
    assert not action_reached(("left+rotate_a",), "T", (0, 3, 5), (1, 3, 6))


def test_runner_batches_hypertaps_and_verifies_the_final_pose():
    burst = next_actions(("right", "right", "right", "rotate_a"), 5, 18)
    assert burst == ("right", "right", "right")
    assert action_reached(burst, "T", (0, 3, 5), (0, 6, 8))
    assert not action_reached(burst, "T", (0, 3, 5), (0, 5, 8))
    assert next_actions(("wait", "rotate_a"), 17, 18) == ()


def test_open_loop_sequence_stops_at_wait_and_fits_gravity():
    from autopilot.runner import next_sequence, sequence_reached
    route = ("left", "rotate_a", "left+rotate_a", "wait", "right")
    assert next_sequence(route, 2, 18, 0) == route[:3]
    assert len(next_sequence(("left",) * 9, 4, 5, 19)) == 1  # 2 frames per row leaves one input
    assert len(next_sequence(("left",) * 9, 0, 18, 29)) == 8  # 18 frames at 30 Hz
    assert sequence_reached(("left", "rotate_a"), "T", (0, 3, 5), (1, 2, 7))
    assert not sequence_reached(("left", "rotate_a"), "T", (0, 3, 5), (1, 3, 7))
