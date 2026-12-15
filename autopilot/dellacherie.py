from __future__ import annotations

from collections import Counter

from .nes_rules import HEIGHT, WIDTH, Board
from .weights import BoardWeights

FULL = (1 << WIDTH) - 1
_BITS = bytes.maketrans(b"\x00\x01", b"01")


def row_masks(board: Board) -> list[int]:
    """Row bitmasks (column x is bit x), built at C speed from the 0/1 cell lists."""
    return [int(bytes(row[::-1]).translate(_BITS), 2) for row in board.rows]


def board_features(board: Board) -> tuple[int, int, int, int]:
    """Count row transitions, column transitions, holes, and cumulative wells."""
    row_transitions = column_transitions = holes = wells = 0
    previous = seen = 0
    well_runs: list[int] = []
    for mask in row_masks(board):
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


# Levels below 29: tuned with tools/tune.py (cross-entropy method, real NES piece source, 2-3 frames of
# observation delay, 1% misplaced pieces) to maxout before level 29. Held-out: 17% maxouts before level
# 29 (55% with no misplaced pieces), tetris rate about 53%.
STACKER = dict(well=0.721, tetris=23.596, burn=34.927, clear_bonus=0.254, danger_start=6.736,
              danger_span=7.286, wells=0.304, col_trans=11.005, row_trans=2.49, hole=5.285,
              land=6.892, eroded=0.712, hole_depth=3.457, hole_rows=0.113, bump=0.265, idep=2.388,
              ready=2.11, top=0.01, prep=0.867, tuck=0.336)


# Level 29 and above falls one row per frame, so there is no time to recover from a mistake.
# That level plays from its own weights, tuned together with STACKER.
STACKER_L29 = dict(well=0.112, tetris=33.547, burn=6.139, clear_bonus=1.822, danger_start=2.83,
                  danger_span=2.086, wells=2.855, col_trans=10.035, row_trans=3.599, hole=9.216, land=4.412,
                  eroded=1.465, hole_depth=1.685, hole_rows=0.891, bump=0.451, idep=2.448, ready=3.098,
                  top=2.507, prep=0.0, tuck=2.0)
LEVEL29 = 29
PREP_FROM = 26  # levels 26-28 keep the stack low so level 29 starts from a safe position


def surface_features(board: Board) -> tuple[int, int, int, int, float, int]:
    """Literature features (BCTS / StackRabbit style) with column 9 reserved as the well.

    Returns hole depth (filled cells above holes), rows containing holes, bumpiness of
    columns 0-8, I-dependencies (columns 0-8 only a vertical I can fill), readiness of
    the four rows a vertical I in column 9 would clear, and the stack height.
    """
    rows = board.rows
    heights = []
    hole_depth = 0
    hole_row_mask = 0
    for column in zip(*rows):
        top = column.index(1) if 1 in column else HEIGHT
        heights.append(HEIGHT - top)
        if top < HEIGHT and 0 in column[top:]:
            first_hole = column.index(0, top)
            hole_depth += first_hole - top  # every cell between the top and the first hole is filled
            for y in range(first_hole, HEIGHT):
                if not column[y]:
                    hole_row_mask |= 1 << y
    bump = sum(abs(a - b) for a, b in zip(heights[:8], heights[1:9]))
    idep = 0
    for x in range(WIDTH - 1):
        left = heights[x - 1] if x else HEIGHT
        right = heights[x + 1] if x < WIDTH - 2 else HEIGHT
        idep += (min(left, right) - heights[x]) >= 3
    floor = HEIGHT - heights[WIDTH - 1]
    ready = 0.0
    if floor >= 4:
        ready = sum(sum(row[:WIDTH - 1]) for row in rows[floor - 4:floor]) / (WIDTH - 1)
    return hole_depth, hole_row_mask.bit_count(), bump, idep, ready, max(heights[:WIDTH - 1])


def evaluate_stacker(before: Board, after: Board, cells, y: int, lines: int,
                     p: dict | None = None, level: int | None = None) -> float:
    """Dellacherie features plus a right-hand well: stay flat, burn only when high.

    From level 29 (one row per frame) the survival-leaning STACKER_L29 weights apply.
    """
    p = p or (STACKER_L29 if level is not None and level >= LEVEL29 else STACKER)
    landing_height = HEIGHT - 1 - (y + max(dy for _, dy in cells) / 2)
    eroded = 0
    if lines:
        piece_rows = Counter(y + dy for _, dy in cells)
        eroded = lines * sum(count for row, count in piece_rows.items()
                             if row >= 0 and sum(before.rows[row]) + count == WIDTH)
    row_t, col_t, holes, wells = board_features(after)
    h9 = next((HEIGHT - r for r in range(HEIGHT) if after.rows[r][WIDTH - 1]), 0)
    top = next((HEIGHT - r for r in range(HEIGHT) if any(after.rows[r][:WIDTH - 1])), 0)
    danger = min(1.0, max(0.0, (top - p["danger_start"]) / p["danger_span"]))
    score = (p["eroded"] * eroded - p["land"] * landing_height - p["row_trans"] * row_t
             - p["col_trans"] * col_t - p["hole"] * holes - p["wells"] * wells)
    score -= p["well"] * h9 * (1.0 - danger)
    hole_depth, hole_rows, bump, idep, ready, stack = surface_features(after)
    score += (p["ready"] * ready * (1.0 - danger) - p["hole_depth"] * hole_depth
              - p["hole_rows"] * hole_rows - p["bump"] * bump - p["idep"] * idep - p["top"] * stack)
    if level is not None and PREP_FROM <= level < LEVEL29:
        score -= p["prep"] * max(0, stack - 4)
    if lines == 4:
        score += p["tetris"]
    elif lines:
        score -= p["burn"] * lines * (1.0 - danger) ** 2
        score += p["clear_bonus"] * lines * danger
    return score
