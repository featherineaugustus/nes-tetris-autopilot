from autopilot.nes_rules import Board, gravity_frames, level_for, line_score, rotations, soft_drop_score
from autopilot.simulator import legal_landings, resulting_board
from autopilot.planner import _best_future_utility, _route, board_utility, plan


def test_gravity_table_and_high_levels():
    assert [gravity_frames(i) for i in range(10)] == [48, 43, 38, 33, 28, 23, 18, 13, 8, 6]
    assert gravity_frames(19) == 2
    assert gravity_frames(29) == 1


def test_rotation_counts_and_cells():
    assert len(rotations("O")) == 1
    assert len(rotations("I")) == 2
    assert len(rotations("S")) == len(rotations("Z")) == 2
    assert len(rotations("T")) == len(rotations("J")) == len(rotations("L")) == 4
    assert all(len(rotations(piece)[0]) == 4 for piece in "IOTSZJL")


def test_full_line_clears_and_board_stays_20_rows():
    board = Board.empty()
    board.rows[-1] = [1] * 6 + [0] * 4
    lines, topout = board.lock(((0, 0), (1, 0), (2, 0), (3, 0)), 6, 19)
    assert lines == 1
    assert not topout
    assert len(board.rows) == 20
    assert not any(board.rows[0])


def test_landings_are_legal_and_planner_returns_candidate():
    board = Board.empty()
    landings = list(legal_landings(board, "T"))
    assert len(landings) > 0
    for _, x, y, cells in landings:
        after, _, topout = resulting_board(board, cells, x, y)
        assert not topout
        assert sum(map(sum, after.rows)) == 4
    assert plan(board, "T") is not None


def test_illegal_lock_rejected():
    board = Board.empty()
    try:
        board.lock(((0, 0),), -1, 0)
    except ValueError:
        pass
    else:
        raise AssertionError("illegal placement should fail")


def test_planner_route_reaches_spawn_column():
    placement = plan(Board.empty(), "T", start=(0, 3, 0))
    assert placement is not None
    assert placement.route


def test_planner_can_use_counterclockwise_rotation():
    assert _route(Board.empty(), "T", (0, 3, 0), (3, 3)) == ("rotate_b",)


def test_tetris_strategy_rewards_four_line_clears_over_single_line_clears():
    tetris_board = Board.empty()
    single_board = Board.empty()
    assert board_utility(tetris_board, 4, "tetris") > board_utility(single_board, 1, "tetris")
    assert board_utility(tetris_board, 5, "tetris") == board_utility(tetris_board, 4, "tetris")


def test_tetris_strategy_preserves_a_right_edge_well():
    right_well = Board.empty()
    wrong_well = Board.empty()
    for row in range(16, 20):
        right_well.rows[row][8] = 1
        wrong_well.rows[row][9] = 1
    assert board_utility(right_well, 0, "tetris") > board_utility(wrong_well, 0, "tetris")


def test_next_piece_lookahead_counts_a_tetris_clear():
    board = Board.empty()
    for row in board.rows[-4:]:
        row[:9] = [1] * 9
    assert _best_future_utility(board, "I", "tetris") > 100


def test_four_line_clear_and_line_score():
    board = Board.empty()
    for row in board.rows[-4:]:
        row[:9] = [1] * 9
    lines, topout = board.lock(((0, 0), (0, 1), (0, 2), (0, 3)), 9, 16)
    assert lines == 4 and not topout
    assert line_score(lines, 18) == 22800
    assert line_score(1, 0) == 40
    assert soft_drop_score(7) == 7


def test_a_type_level_transition_thresholds():
    assert level_for(0, 9) == 0
    assert level_for(0, 10) == 1
    assert level_for(5, 4) == 5
    assert level_for(5, 5) == 6
    assert level_for(9, 1) == 10
