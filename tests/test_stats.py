import pytest

from autopilot.nes_rules import Board
from autopilot.stats import ClearCounter


@pytest.mark.parametrize("lines", (1, 2, 3, 4))
def test_counts_each_clear_once_from_a_confirmed_board(lines):
    before = Board.empty()
    for row in before.rows[-lines:]:
        row[:9] = [1] * 9
    after = before.clone()
    assert after.lock(((0, 0), (0, 1), (0, 2), (0, 3)), 9, 16) == (lines, False)

    stats = ClearCounter()
    assert stats.observe(before, "I") == stats.observe(before, "I") == 0
    assert stats.observe(after, "O") == 0
    assert stats.observe(after, "O") == lines
    assert stats.observe(after, "O") == 0
    assert stats.clears == [int(index + 1 == lines) for index in range(4)]


def test_ignores_a_board_that_cannot_result_from_the_seen_piece():
    before = Board.empty()
    for row in before.rows[-4:]:
        row[:9] = [1] * 9
    stats = ClearCounter()
    stats.observe(before, "O")
    stats.observe(before, "O")
    assert stats.observe(Board.empty(), "T") == 0
    assert stats.observe(Board.empty(), "T") == 0
    assert stats.clears == [0, 0, 0, 0]
