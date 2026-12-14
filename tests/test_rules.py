from autopilot.nes_rules import HYPERTAP_FRAMES, Board, gravity_frames, level_for, line_score, rotations, soft_drop_score
from autopilot.simulator import legal_landings, resulting_board
from autopilot.planner import _best_future_utility, _route, board_utility, plan, route_to_landing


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


def test_fast_gravity_planner_prefers_a_quicker_route():
    board = Board.empty()
    fast = plan(board, "T", strategy="tetris", start=(0, 3, 14), level=29)
    assert fast is not None
    # 4 rows at 1 frame each leave room for a single 30 Hz tap.
    assert sum(action != "wait" for action in fast.route) * HYPERTAP_FRAMES + 1 <= 4


def test_planner_rotates_around_the_nes_pivot():
    assert _route(Board.empty(), "T", (0, 3, 0), (3, 4)) == ("rotate_b",)


def test_planner_can_tuck_under_an_overhang():
    board = Board.empty()
    board.rows[17][0] = 1
    board.rows[19][4:] = [1] * 6
    assert route_to_landing(board, "O", (0, 1, 16), (0, 0, 18), 0) == (
        "wait", "wait", "left"
    )


def test_planner_can_finish_a_placement_with_a_spin():
    board = Board.empty()
    board.rows[-4:] = [list(map(int, row)) for row in (
        "0100100001", "0000101010", "1001000101", "0000011000",
    )]
    target = (0, 1, 16)
    assert target not in {(r, x, y) for r, x, y, _ in legal_landings(board, "T")}
    route = route_to_landing(board, "T", (0, 3, 13), target, 0)
    assert route is not None and "wait" in route and route[-1] == "rotate_a"


def test_search_reaches_t_s_and_z_spins_at_level_19():
    cases = (
        ("T", ("1001010010", "1001100001", "0100010111", "0000000000"), (0, 5, 16)),
        ("S", ("1110010011", "0000011001", "0110000110", "0000110001"), (0, 2, 16)),
        ("Z", ("0011000001", "0000001010", "1000000111", "1000101010"), (0, 3, 17)),
    )
    for piece, rows, target in cases:
        board = Board.empty()
        board.rows[-4:] = [list(map(int, row)) for row in rows]
        assert target not in {(r, x, y) for r, x, y, _ in legal_landings(board, piece)}
        route = route_to_landing(board, piece, (0, 3, 13), target, 19)
        assert route is not None and "wait" in route and route[-1].endswith(("rotate_a", "rotate_b"))
        if piece in "TS":
            assert any("+" in action for action in route)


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
    future_utility = _best_future_utility(board, "I", "tetris")
    assert future_utility is not None
    assert future_utility > board_utility(board, 0, "tetris")


def test_planner_completes_a_tetris_setup_and_takes_the_clear():
    board = Board.empty()
    for row in board.rows[-4:]:
        row[:9] = [1] * 9
    for row in board.rows[-4:-2]:
        row[:2] = [0, 0]

    setup = plan(board, "O", "I", start=(0, 4, 0), level=0)
    assert setup is not None
    assert board.lock(rotations("O")[setup.rotation], setup.x, setup.y) == (0, False)

    clear = plan(board, "I", "T", start=(0, 3, 0), level=0)
    assert clear is not None
    assert board.lock(rotations("I")[clear.rotation], clear.x, clear.y) == (4, False)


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
    assert level_for(5, 59) == 5
    assert level_for(5, 60) == 6
    assert level_for(9, 100) == 10
    assert level_for(18, 129) == 18
    assert level_for(18, 130) == 19
    assert level_for(18, 229) == 28
    assert level_for(18, 230) == level_for(19, 230) == 29
