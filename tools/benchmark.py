"""Seeded synthetic planner benchmark; uses a uniform piece source, not ROM RNG."""
from __future__ import annotations

import argparse
import random
import time

from autopilot.nes_rules import Board, rotations
from autopilot.planner import plan


def play(seed: int, strategy: str, piece_limit: int) -> tuple[int, int, int]:
    rng = random.Random(seed)
    board = Board.empty()
    pieces = list("IOTSZJL")
    cleared = 0
    played = 0
    for _ in range(piece_limit):
        piece, upcoming = rng.choice(pieces), rng.choice(pieces)
        placement = plan(board, piece, upcoming, strategy)
        if placement is None:
            break
        rows = rotations(piece)[placement.rotation]
        lines, topout = board.lock(rows, placement.x, placement.y)
        if topout:
            break
        cleared += lines
        played += 1
    return played, cleared, max(20 - next((i for i, row in enumerate(board.rows) if any(row)), 20), 0)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--pieces", type=int, default=500)
    args = parser.parse_args()
    started = time.perf_counter()
    for strategy in ("survival", "balanced", "tetris"):
        outcomes = [play(seed, strategy, args.pieces) for seed in range(args.seeds)]
        count = max(1, len(outcomes))
        print(f"{strategy}: pieces={sum(x[0] for x in outcomes)/count:.1f} "
              f"lines={sum(x[1] for x in outcomes)/count:.1f} "
              f"height={sum(x[2] for x in outcomes)/count:.1f}")
    print(f"elapsed={time.perf_counter()-started:.3f}s seeds={args.seeds} source=uniform7")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
