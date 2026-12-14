from __future__ import annotations

from collections import Counter

from .nes_rules import HEIGHT, WIDTH, Board
from .weights import BoardWeights

FULL = (1 << WIDTH) - 1


def board_features(board: Board) -> tuple[int, int, int, int]:
    """Count row transitions, column transitions, holes, and cumulative wells."""
    row_transitions = column_transitions = holes = wells = 0
    previous = seen = 0
    well_runs: list[int] = []
    for row in board.rows:
        mask = sum(cell << x for x, cell in enumerate(row))
        with_walls = (mask << 1) | 1 | (1 << (WIDTH + 1))
        row_transitions += ((with_walls ^ (with_walls >> 1)) & ((FULL << 1) | 1)).bit_count()
        column_transitions += (mask ^ previous).bit_count()
        holes += (seen & ~mask).bit_count()
        seen |= mask
        previous = mask

        well = ((mask << 1) | 1) & ((mask >> 1) | (1 << (WIDTH - 1))) & ~mask
        if well:
            well_runs = [well, *(run & well for run in well_runs if run & well)]
            wells += sum(run.bit_count() for run in well_runs)
        else:
            well_runs.clear()
    column_transitions += (previous ^ FULL).bit_count()
    return row_transitions, column_transitions, holes, wells


def evaluate_placement(before: Board, after: Board, cells: tuple[tuple[int, int], ...],
                       y: int, lines: int, weights: BoardWeights) -> float:
    """Score the move and the board after its completed rows are removed."""
    landing_height = HEIGHT - 1 - (y + max(dy for _, dy in cells) / 2)
    eroded = 0
    if lines:
        piece_rows = Counter(y + dy for _, dy in cells)
        eroded = lines * sum(count for row, count in piece_rows.items()
                             if row >= 0 and sum(before.rows[row]) + count == WIDTH)
    row_transitions, column_transitions, holes, wells = board_features(after)
    setup = 0.0
    burn = 0.0
    reserve = 0.0
    top = next((i for i, row in enumerate(after.rows) if any(row)), HEIGHT)
    floor = next((i for i, row in enumerate(after.rows) if row[-1]), HEIGHT)
    old_floor = next((i for i, row in enumerate(before.rows) if row[-1]), HEIGHT)
    if weights.tetris_setup:
        if floor >= 4:
            # Only reward rows a vertical I would clear, and taper the bonus
            # as the stack rises so clearing singles remains an escape route.
            rows = after.rows[floor - 4:floor]
            room = min(1.0, max(0.0, (top - 7) / 5))
            setup = room * (sum((sum(row) / (WIDTH - 1)) ** 2 for row in rows)
                            - 0.3 * (HEIGHT - floor))
        if 1 <= lines <= 3 and top >= 11:
            # Protect a well with at least two nearly finished rows, provided
            # the pile is low enough to wait for an I.
            if old_floor >= 4 and sum(sum(row) >= 8 for row in before.rows[old_floor - 4:old_floor]) >= 2:
                burn = weights.tetris_setup * 0.35 * lines
    if weights.burn_guard:
        old_top = next((i for i, row in enumerate(before.rows) if any(row)), HEIGHT)
        # Use the board before the clear to avoid penalizing a rescue burn
        # just because it makes an unsafe stack low again.
        room = min(1.0, max(0.0, (min(top, old_top) - 8) / 4))
        well_rows = before.rows[max(0, old_floor - 4):old_floor]
        progress = sum(sum(row) >= 7 for row in well_rows)
        if 1 <= lines <= 3:
            burn += room * weights.burn_guard * lines * (0.5 + 0.125 * progress)
        if lines < 4:
            reserve = room * weights.burn_guard * .35 * max(0, min(HEIGHT, old_floor + lines) - floor)
    return (weights.eroded_cells * eroded + weights.tetris * (lines == 4)
            + weights.tetris_setup * setup - burn - reserve
            - weights.landing_height * landing_height
            - weights.row_transitions * row_transitions
            - weights.column_transitions * column_transitions
            - weights.holes * holes - weights.wells * wells)
