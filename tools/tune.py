"""Fast cross-entropy tuning of the stacker weights.

Compared with playing every candidate on every seed, this races candidates: each
plays a few games first and only the best fraction plays the rest. All games of a
stage go to the worker pool as one flat batch so no core waits on a slow game.
The winner is compared with the current defaults on held-out seeds.

    python -m tools.tune --rounds 8 --output dist/stacker.best.json
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from autopilot import dellacherie
from tools.benchmark import play

GOAL_LINES = 230
MAXOUT = 999_999
FIXED = ("danger_start", "danger_span")


def game(job: tuple[dict, int, int]) -> tuple[int, int, bool, int]:
    params, seed, start_level = job
    dellacherie.STACKER.update(params)
    result = play(seed, "stacker", 3000, start_level, GOAL_LINES, stress=True, goal_score=MAXOUT)
    return result.lines, result.tetrises, result.lines >= GOAL_LINES and result.score >= MAXOUT, result.score


def summarize(games: list[tuple[int, int, bool, int]]) -> dict[str, float]:
    count = max(1, len(games))
    lines = sum(g[0] for g in games)
    maxouts = sum(g[2] for g in games) / count
    rate = 4 * sum(g[1] for g in games) / max(1, lines)
    progress = sum(min(g[3], MAXOUT) for g in games) / count / MAXOUT
    # Maxouts first; the rate term stops "burn every line" from winning.
    return {"fitness": maxouts + 0.5 * rate + 0.1 * progress, "maxouts": maxouts, "rate": rate}


def run_batch(pool, jobs_by_candidate: list[list[tuple[dict, int, int]]]) -> list[list]:
    flat = [job for jobs in jobs_by_candidate for job in jobs]
    games = list(pool.map(game, flat, chunksize=1))
    out, index = [], 0
    for jobs in jobs_by_candidate:
        out.append(games[index:index + len(jobs)])
        index += len(jobs)
    return out


def sample(mean: dict[str, float], spread: dict[str, float], rng: random.Random) -> dict[str, float]:
    candidate = {}
    for key, centre in mean.items():
        value = rng.gauss(centre, spread[key])
        if key == "danger_start":
            value = min(14.0, max(2.0, value))
        elif key == "danger_span":
            value = max(1.0, value)
        else:
            value = max(0.0, value)
        candidate[key] = value
    return candidate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--population", type=int, default=24)
    parser.add_argument("--screen-games", type=int, default=8, help="games every candidate plays")
    parser.add_argument("--full-games", type=int, default=32, help="games the survivors play in total")
    parser.add_argument("--keep", type=float, default=0.3, help="fraction that survives screening")
    parser.add_argument("--holdout-games", type=int, default=64)
    parser.add_argument("--start-level", type=int, choices=(18, 19), default=18)
    parser.add_argument("--spread", type=float, default=0.2, help="initial std-dev as a fraction of each weight")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--output", type=Path, default=Path("dist/stacker.best.json"))
    args = parser.parse_args()

    rng = random.Random(args.seed)
    incumbent = dict(dellacherie.STACKER)
    mean = dict(incumbent)
    spread = {k: max(0.3, abs(v) * args.spread) for k, v in mean.items()}
    seeds = list(range(5000, 5000 + args.full_games))
    holdout = list(range(9000, 9000 + args.holdout_games))
    level = args.start_level
    started = time.perf_counter()

    def jobs(params, seed_list):
        return [(params, seed, level) for seed in seed_list]

    with ProcessPoolExecutor() as pool:
        best_params, best = incumbent, summarize(run_batch(pool, [jobs(incumbent, seeds)])[0])
        print(f"incumbent: {best}", flush=True)
        for number in range(args.rounds):
            population = [sample(mean, spread, rng) for _ in range(args.population)]
            screened = run_batch(pool, [jobs(p, seeds[:args.screen_games]) for p in population])
            order = sorted(range(len(population)), key=lambda i: -summarize(screened[i])["fitness"])
            survivors = order[:max(2, int(len(order) * args.keep))]
            rest = run_batch(pool, [jobs(population[i], seeds[args.screen_games:]) for i in survivors])
            scored = []
            for i, extra in zip(survivors, rest):
                stats = summarize(screened[i] + extra)
                scored.append((stats["fitness"], stats, population[i]))
            scored.sort(key=lambda item: -item[0])
            if scored[0][0] > best["fitness"]:
                best_params, best = scored[0][2], scored[0][1]
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(best_params, indent=2), encoding="utf-8")
            elite = [item[2] for item in scored[:max(2, len(scored) // 2)]]
            for key in mean:
                values = [e[key] for e in elite]
                mean[key] = statistics.mean(values)
                spread[key] = max(0.05 * abs(mean[key]) + 0.05, statistics.pstdev(values) * 1.1)
            print(f"round {number}: best {best['fitness']:.3f} maxouts {best['maxouts']:.0%} "
                  f"rate {best['rate']:.1%} | round top {scored[0][1]['maxouts']:.0%} "
                  f"({time.perf_counter() - started:.0f}s)", flush=True)

        if best_params is incumbent:
            print("No candidate beat the current defaults on the training seeds.")
            return 0
        both = run_batch(pool, [jobs(incumbent, holdout), jobs(best_params, holdout)])
        old, new = summarize(both[0]), summarize(both[1])
        print(f"holdout ({len(holdout)} unseen games)\n  defaults: maxouts {old['maxouts']:.0%} rate {old['rate']:.1%}"
              f"\n  tuned:    maxouts {new['maxouts']:.0%} rate {new['rate']:.1%}")
        print("Tuned weights beat the defaults on held-out seeds." if new["fitness"] > old["fitness"]
              else "Tuned weights did NOT beat the defaults on held-out seeds; keep the defaults.")
        print(f"weights written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
