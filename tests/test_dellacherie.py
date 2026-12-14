from autopilot.dellacherie import board_features, evaluate_placement
from autopilot.nes_rules import Board, rotations
from autopilot.planner import plan
from autopilot.simulator import resulting_board
from autopilot.weights import BoardWeights


def test_dellacherie_counts_boundaries_holes_and_well_depth():
    board = Board.empty()
    assert board_features(board) == (40, 10, 0, 0)
    board.rows[18][4] = 1
    assert board_features(board) == (42, 12, 1, 0)
    board = Board.empty()
    for row in board.rows[-2:]:
        row[1] = 1
    assert board_features(board)[3] == 3


def test_dellacherie_rewards_eroded_piece_cells():
    board = Board.empty()
    for row in board.rows[-4:]:
        row[:9] = [1] * 9
    cells = ((0, 0), (0, 1), (0, 2), (0, 3))
    after, lines, topout = resulting_board(board, cells, 9, 16)
    assert lines == 4 and not topout
    without = evaluate_placement(board, after, cells, 16, lines, BoardWeights(eroded_cells=0))
    with_reward = evaluate_placement(board, after, cells, 16, lines, BoardWeights(eroded_cells=1))
    assert with_reward - without == 16


def test_level29_can_complete_a_four_line_setup():
    weights = BoardWeights()
    board = Board.empty()
    for row in board.rows[-4:]:
        row[:9] = [1] * 9
    for row in board.rows[-4:-2]:
        row[:2] = [0, 0]

    for piece, next_piece, expected_lines in (("O", "I", 0), ("I", "T", 4)):
        placement = plan(board, piece, next_piece, "level29", start=(0, 3, 0),
                         level=19, weights=weights)
        assert placement is not None
        shape = rotations(piece)[placement.rotation]
        assert board.lock(shape, placement.x, placement.y) == (expected_lines, False)


def test_burn_guard_discounts_a_safe_single_but_allows_a_rescue_clear():
    before = Board.empty()
    for row in before.rows[-2:]:
        row[:9] = [1] * 9
    cells = rotations("I")[1]
    # Column nine is blocked midway through the setup. With a low stack,
    # prefer to preserve the existing well instead of spending a row on a burn.
    before.rows[18][9] = 1
    after, lines, _ = resulting_board(before, cells, 9, 14)
    assert lines == 1
    guarded = BoardWeights(burn_guard=40)
    normal = BoardWeights(burn_guard=0)
    assert evaluate_placement(before, after, cells, 14, lines, guarded) < evaluate_placement(
        before, after, cells, 14, lines, normal
    )
    before.rows[3][0] = 1
    after, lines, _ = resulting_board(before, cells, 9, 14)
    assert evaluate_placement(before, after, cells, 14, lines, guarded) == evaluate_placement(
        before, after, cells, 14, lines, normal
    )


def test_stacker_prefers_tetris_and_discourages_early_burns():
    from autopilot.dellacherie import evaluate_stacker
    from autopilot.nes_rules import Board
    before = Board.empty()
    for row in before.rows[16:]:
        row[:9] = [1] * 9
    cells = ((0, 0), (0, 1), (0, 2), (0, 3))
    after, lines, _ = (lambda b: (b, *b.lock(cells, 9, 16)))(before.clone())
    assert lines == 4
    tetris = evaluate_stacker(before, after, cells, 16, 4)
    burn_board = Board.empty()
    burn_board.rows[19][:9] = [1] * 9
    burned, one, _ = (lambda b: (b, *b.lock(((0, 0),), 9, 19)))(burn_board.clone())
    assert tetris > evaluate_stacker(burn_board, burned, ((0, 0),), 19, one)


def test_surface_features_match_hand_counts():
    from autopilot.dellacherie import surface_features

    hole = Board.empty()
    for y in (16, 17, 19):
        hole.rows[y][2] = 1  # a column with a hole at row 18
    hole_depth, hole_rows, bump, idep, ready, stack = surface_features(hole)
    assert (hole_depth, hole_rows, bump, idep, stack) == (2, 1, 8, 0, 4)

    pit = Board.empty()
    for y in (17, 18, 19):
        pit.rows[y][3] = pit.rows[y][5] = 1  # column 4 is a 3-deep, I-only pit
    hole_depth, hole_rows, bump, idep, ready, stack = surface_features(pit)
    assert (hole_depth, hole_rows, idep, stack) == (0, 0, 1, 3)
    assert ready == 6 / 9  # six filled cells across the four rows above the well floor

