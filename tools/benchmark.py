"""Seeded synthetic planner benchmark; the default piece source is the NES Tetris generator."""
from __future__ import annotations

import argparse
import random
import time
from concurrent.futures import ProcessPoolExecutor
from typing import NamedTuple

from autopilot.nes_rules import (HYPERTAP_FRAMES, Board, correction_pose, gravity_frames, level_for,
                                 line_score, rotations, spawn)
from autopilot.planner import plan
from autopilot.simulator import landing_y, legal_landings
from autopilot.weights import BASELINE, BoardWeights


SPAWN_TABLE = "TJZOSLI"
# Orientation ids stored in spawnID (tDown, jDown, zHoriz, oFixed, sHoriz, lDown, iHoriz).
SPAWN_ID = {"T": 0x02, "J": 0x07, "Z": 0x08, "O": 0x0A, "S": 0x0B, "L": 0x0E, "I": 0x12}


def _lfsr_step(state: int) -> int:
    """One generateNextPseudorandomNumber: the new top bit is bit 1 of each byte, xor-ed."""
    return (state >> 1) | ((((state >> 9) ^ (state >> 1)) & 1) << 15)


def nes_sequence(rng: random.Random, count: int) -> list[str]:
    """The US NES Tetris generator (pickRandomTetrimino in the disassembly).

    A 16-bit register steps every frame. A spawn rolls (high byte + spawnCount) & 7 and, on a
    7 or a repeat of the last piece, rolls again as ((high byte & 7) + spawnID) mod 7, which
    favours one piece twice over the rest. Frames between spawns vary with play, so they are drawn
    at random.
    """
    state = rng.getrandbits(16)
    spawn_count = rng.randrange(256)
    spawn_id = 0
    pieces = []
    for _ in range(count):
        for _ in range(rng.randrange(30, 110)):
            state = _lfsr_step(state)
        spawn_count = (spawn_count + 1) & 0xFF
        index = ((state >> 8) + spawn_count) & 7
        if index == 7 or SPAWN_ID[SPAWN_TABLE[index]] == spawn_id:
            state = _lfsr_step(state)
            index = ((state >> 8) & 7) + spawn_id
            while index >= 7:
                index -= 7
        piece = SPAWN_TABLE[index]
        spawn_id = SPAWN_ID[piece]
        pieces.append(piece)
    return pieces


def piece_sequence(rng: random.Random, count: int, source: str = "nes") -> list[str]:
    """Piece source: "nes" (the real generator), "reroll" (an older approximation) or "uniform"."""
    if source == "uniform":
        return [rng.choice("IOTSZJL") for _ in range(count)]
    if source == "nes":
        return nes_sequence(rng, count)
    order = "TJZOSLI"  # NES spawn-table order
    pieces: list[int] = []
    previous = -1
    for _ in range(count):
        roll = rng.randrange(8)
        if roll == 7 or roll == previous:
            roll = rng.randrange(7)
        pieces.append(roll)
        previous = roll
    return [order[i] for i in pieces]


class GameResult(NamedTuple):
    pieces: int
    lines: int
    height: int
    tetrises: int
    score: int
    maxed_before: int = -1  # level at which the score hit 999,999, or -1


def play(seed: int, strategy: str, piece_limit: int, start_level: int | None = None,
         goal_lines: int | None = None, *, weights: BoardWeights = BASELINE,
         stress: bool = False, goal_score: int = 0, source: str = "nes",
         glitch: float = 0.0, stop_level: int | None = None) -> GameResult:
    rng = random.Random(seed)
    errors = random.Random(seed ^ 0xCAB)
    board = Board.empty()
    pieces = piece_sequence(rng, piece_limit + 1, source)
    cleared = 0
    tetrises = 0
    score = 0
    played = 0
    maxed_level = -1
    for index, piece in enumerate(pieces[:-1]):
        if stop_level is not None and start_level is not None and level_for(start_level, cleared) >= stop_level:
            break
        # Draw once per piece so every candidate faces the same disturbances.
        # Seeing a piece, planning and the emulator's once-per-frame input poll cost about
        # 2-3 frames, whatever the level; the faster the gravity, the more rows that is.
        late_frames = errors.choices((0, 1, 2, 3, 5, 8), (25, 25, 20, 15, 10, 5))[0] if stress else 0
        miss = errors.random() < 0.06 if stress else False
        missed_action = errors.random() if stress else 0.0
        upcoming = pieces[index + 1]
        # Live replays show about 4% of pieces planned on a board that does not match the
        # game; model that as one piece landing at a random legal spot.
        glitch_roll = errors.random() if glitch else 1.0
        glitch_pick = errors.random() if glitch else 0.0
        start = None
        level = None
        if start_level is not None:
            shape, x, y = spawn(piece)
            if not board.can_place(shape, x, y):
                break
            start = (rotations(piece).index(shape), x, max(0, y))
            if not board.can_place(shape, start[1], start[2]):
                break
            late_rows = late_frames // gravity_frames(max(0, level_for(start_level, cleared)))
            if late_rows:
                bottom = landing_y(board, shape, start[1], start[2])
                assert bottom is not None
                start = (start[0], start[1], min(bottom, start[2] + late_rows))
            level = level_for(start_level, cleared)
        placement = plan(board, piece, upcoming, strategy, start=start, level=level, weights=weights)
        if placement is None:
            break
        rotation, x, y = placement.rotation, placement.x, placement.y
        if start is not None and level is not None:
            # Enforce the 20 Hz open-loop tap budget: inputs beyond it never happen.
            frames = max(1, y - start[2]) * gravity_frames(max(0, level))
            budget = max(0, (frames - 1) // HYPERTAP_FRAMES)
            taps = []
            for action in placement.route:
                if action == "wait":
                    break
                taps.append(action)
            if len(taps) > budget:
                pose = start
                for action in taps[:budget]:
                    pose = correction_pose(piece, pose, action)
                bottom = landing_y(board, rotations(piece)[pose[0]], pose[1], pose[2])
                if bottom is None:
                    break
                rotation, x, y = pose[0], pose[1], bottom
        inputs = sum(action != "wait" for action in placement.route)
        if miss and inputs and start is not None:
            r, px, py = start
            missed = int(missed_action * inputs)
            for action in placement.route:
                if action == "wait":
                    py += 1
                elif missed == 0:
                    break
                else:
                    r, px, py = correction_pose(piece, (r, px, py), action)
                    missed -= 1
            # Input failed and one gravity step passed before the next read.
            rotation, x, y = r, px, py
            if board.can_place(rotations(piece)[r], px, py + 1):
                recovery = plan(board, piece, upcoming, strategy, start=(r, px, py + 1),
                                level=level, weights=weights)
                if recovery is not None:
                    rotation, x, y = recovery.rotation, recovery.x, recovery.y
                else:
                    bottom = landing_y(board, rotations(piece)[r], px, py + 1)
                    assert bottom is not None
                    y = bottom
        if glitch_roll < glitch:
            options = [(r, px, py) for r, px, py, _ in legal_landings(board, piece)]
            if options:
                rotation, x, y = options[int(glitch_pick * len(options))]
        lines, topout = board.lock(rotations(piece)[rotation], x, y)
        if topout:
            break
        cleared += lines
        # The NES scores a clear at the level before the clear can raise it.
        scoring_level = level_for(start_level, cleared - lines) if start_level is not None else 0
        score = min(999_999, score + line_score(lines, scoring_level))
        tetrises += lines == 4
        played += 1
        if score >= 999_999 and maxed_level < 0:
            maxed_level = scoring_level
        if goal_lines is not None and cleared >= goal_lines and score >= goal_score:
            break
    height = 20 - next((i for i, row in enumerate(board.rows) if any(row)), 20)
    return GameResult(played, cleared, height, tetrises, score, maxed_level)


def _play_seed(job) -> GameResult:
    seed, strategy, args = job
    return play(seed, strategy, args.pieces, args.start_level, args.goal_lines,
                stress=args.stress, goal_score=args.goal_score, source=args.source,
                glitch=args.glitch, stop_level=args.stop_level)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--pieces", type=int, default=500)
    parser.add_argument("--strategy", action="append", choices=("survival", "balanced", "tetris", "level29", "stacker"))
    parser.add_argument("--start-level", type=int, choices=range(20))
    parser.add_argument("--goal-lines", type=int)
    parser.add_argument("--goal-score", type=int, choices=(0, 999999), default=0)
    parser.add_argument("--source", choices=("nes", "reroll", "uniform"), default="nes")
    parser.add_argument("--glitch", type=float, default=0.0,
                        help="chance per piece of landing at a random legal spot (live replays: ~0.04)")
    parser.add_argument("--stop-level", type=int, help="stop each game when it reaches this level")
    parser.add_argument("--stress", action="store_true", help="inject simulated observation delays and missed taps")
    args = parser.parse_args()
    if args.stress and args.start_level is None:
        parser.error("--stress requires --start-level")
    started = time.perf_counter()
    for strategy in args.strategy or ("survival", "balanced", "tetris", "level29"):
        with ProcessPoolExecutor() as pool:
            outcomes = list(pool.map(_play_seed, [(seed, strategy, args) for seed in range(args.seeds)],
                                     chunksize=1))
        count = max(1, len(outcomes))
        goal = (f" goal={sum(x.lines >= args.goal_lines and x.score >= args.goal_score for x in outcomes)}/{count}"
                if args.goal_lines is not None else "")
        print(f"{strategy}: pieces={sum(x[0] for x in outcomes)/count:.1f} "
              f"lines={sum(x[1] for x in outcomes)/count:.1f} "
              f"tetrises={sum(x[3] for x in outcomes)/count:.1f} "
              f"tetris_rate={4 * sum(x[3] for x in outcomes) / max(1, sum(x[1] for x in outcomes)):.1%} "
              f"height={sum(x[2] for x in outcomes)/count:.1f} "
              f"score={sum(x.score for x in outcomes)/count:,.0f} "
              f"maxout_by_29={sum(0 <= x.maxed_before < 29 for x in outcomes)}/{count}{goal}", flush=True)
    print(f"elapsed={time.perf_counter()-started:.3f}s seeds={args.seeds} source={args.source}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
