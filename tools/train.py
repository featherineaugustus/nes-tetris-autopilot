"""Fit Dellacherie weights with the cross-entropy method."""
from __future__ import annotations

import argparse
import json
import math
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from itertools import repeat
from pathlib import Path
from statistics import mean, pstdev

from autopilot.weights import BASELINE, WEIGHTS_FILE, BoardWeights
from tools.benchmark import GameResult, play

GOAL = 230
MAX_OUT = 999_999


def play_trial(weights: BoardWeights, seed: int, start_level: int = 19) -> GameResult:
    return play(seed, "level29", 900, start_level, GOAL, weights=weights, stress=True, goal_score=MAX_OUT)


def summarize(games: list[GameResult]) -> tuple[int, int, int, int, int]:
    return (sum(game.lines >= GOAL and game.score == MAX_OUT for game in games),
            sum(game.lines >= GOAL for game in games),
            sum(game.score for game in games),
            sum(min(game.lines, GOAL) for game in games),
            sum(game.tetrises for game in games))


def evaluate(weights: BoardWeights, seeds: tuple[int, ...], start_level: int = 18
             ) -> tuple[int, int, int, int, int]:
    return summarize([play_trial(weights, seed, start_level) for seed in seeds])


def compare(pool: ProcessPoolExecutor, profiles: list[BoardWeights], seeds: tuple[int, ...],
            start_level: int):
    """Distribute individual games so that even a head-to-head uses all workers."""
    games = list(pool.map(play_trial, [w for w in profiles for _ in seeds], seeds * len(profiles),
                          repeat(start_level)))
    return [summarize(games[i:i + len(seeds)]) for i in range(0, len(games), len(seeds))]


def describe(result: tuple[int, int, int, int, int], games: int) -> str:
    both, reached, score, _, tetrises = result
    return (f"{both}/{games} reached both goals, {reached}/{games} reached level 29, "
            f"{score / games:,.0f} points and {tetrises / games:.2f} Tetrises per game")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--population", type=int, default=8)
    parser.add_argument("--train-games", type=int, default=6)
    parser.add_argument("--validation-games", type=int, default=12)
    parser.add_argument("--selection-games", type=int, default=8)
    parser.add_argument("--finalists", type=int, default=4)
    parser.add_argument("--start-level", type=int, choices=(18, 19), default=19)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=Path(WEIGHTS_FILE))
    args = parser.parse_args()
    if min(args.rounds, args.train_games, args.selection_games, args.validation_games,
           args.finalists, args.workers) < 1 or args.population < 4:
        parser.error("Use positive rounds, game counts and workers, and a population of at least four.")

    rng = random.Random(args.seed)
    selection_end = args.train_games + args.selection_games
    seeds = rng.sample(range(2**31), selection_end + args.validation_games)
    train_seeds = tuple(seeds[:args.train_games])
    selection_seeds = tuple(seeds[args.train_games:selection_end])
    validation_seeds = tuple(seeds[selection_end:])
    initial = BoardWeights.load(args.output) if args.output.exists() else BASELINE
    keys = tuple(asdict(initial))
    means = [math.log(max(0.001, value)) for value in asdict(initial).values()]
    # Explore a wider range for the optional four-line bonus. The six classic
    # features are already on useful scales, while the best bonus is goal dependent.
    deviations = [1.6 if key == "tetris" else 0.4 for key in keys]
    winner = initial
    training_results = {}

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for index in range(args.rounds):
            population = [winner]
            if index == 0:
                probes = [
                    replace(initial, tetris=min(245.0, initial.tetris * 1.45)),
                    replace(initial, tetris_setup=initial.tetris_setup * 1.3, burn_guard=4.0),
                    replace(initial, eroded_cells=initial.eroded_cells * .75, burn_guard=8.0),
                ]
                population += probes[:args.population - 1]
            for _ in range(args.population - len(population)):
                sample = [math.exp(min(math.log(245), rng.gauss(center, spread)))
                          for center, spread in zip(means, deviations)]
                population.append(BoardWeights(**dict(zip(keys, sample))))
            new_profiles = list(dict.fromkeys(w for w in population if w not in training_results))
            training_results.update(zip(new_profiles, compare(pool, new_profiles, train_seeds,
                                                               args.start_level)))
            results = [training_results[w] for w in population]
            standings = sorted(zip(results, population), key=lambda entry: entry[0], reverse=True)
            result, winner = standings[0]
            elite = [tuple(math.log(max(0.001, value)) for value in asdict(weights).values())
                     for _, weights in standings[:max(2, args.population // 4)]]
            columns = list(zip(*elite))
            means = [mean(column) for column in columns]
            deviations = [max(0.12, pstdev(column)) for column in columns]
            print(f"Round {index + 1}: {describe(result, args.train_games)}", flush=True)

        ranked = sorted(training_results, key=training_results.get, reverse=True)
        finalists = [initial, *[w for w in ranked if w != initial][:args.finalists]]
        selection = compare(pool, finalists, selection_seeds, args.start_level)
        best_score, winner = max(zip(selection, finalists), key=lambda item: item[0])
        print(f"Selection baseline: {describe(selection[0], args.selection_games)}", flush=True)
        print(f"Selection winner: {describe(best_score, args.selection_games)}", flush=True)
        if winner == initial:
            print("Kept the current weights. No finalist beat them on the selection games.")
            return 0
        before, after = compare(pool, [initial, winner], validation_seeds, args.start_level)
    print(f"Held-out baseline: {describe(before, args.validation_games)}")
    print(f"Held-out candidate: {describe(after, args.validation_games)}")
    if after <= before:
        print("Kept the current weights. The candidate did not improve the held-out result.")
        return 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(json.dumps(asdict(winner), indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    print(f"Saved learned weights to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
