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

PHASE = "early"
STOP_LEVEL = 29  # the goal is a maxout before level 29, so games end there
MAXOUT = 999_999
FIXED = ("danger_start", "danger_span")


def split(flat: dict[str, float]) -> tuple[dict[str, float], dict[str, float]]:
    """Flat candidate keys are "n.<weight>" (levels below 29) and "l.<weight>" (level 29+)."""
    normal = {k[2:]: v for k, v in flat.items() if k.startswith("n.")}
    late = {k[2:]: v for k, v in flat.items() if k.startswith("l.")}
    return normal, late


def current_weights() -> dict[str, float]:
    return {**{f"n.{k}": v for k, v in dellacherie.STACKER.items()},
            **{f"l.{k}": v for k, v in dellacherie.STACKER_L29.items()}}


def game(job: tuple[dict, int, int, float, str]) -> tuple[int, int, bool, int]:
    params, seed, start_level, glitch, phase = job
    global PHASE
    PHASE = phase
    normal, late = split(params)
    dellacherie.STACKER.update(normal)
    dellacherie.STACKER_L29.update(late)
    # Early phase: tune the weights for levels below 29 to maxout before level 29.
    # Late phase: keep those weights and tune the level-29+ weights to survive and finish the score.
    early = PHASE == "early"
    result = play(seed, "stacker", 3000, start_level, 0, stress=True, goal_score=MAXOUT,
                  glitch=glitch, stop_level=STOP_LEVEL if early else None)
    maxed = 0 <= result.maxed_before < STOP_LEVEL if early else result.score >= MAXOUT
    return result.lines, result.tetrises, maxed, result.score


def summarize(games: list[tuple[int, int, bool, int]]) -> dict[str, float]:
    count = max(1, len(games))
    lines = sum(g[0] for g in games)
    maxouts = sum(g[2] for g in games) / count
    rate = 4 * sum(g[1] for g in games) / max(1, lines)
    progress = sum(min(g[3], MAXOUT) for g in games) / count / MAXOUT
    # Score progress is the main signal because maxouts are rare under realistic glitches; the
    # maxout and Tetris-rate terms stop "survive by burning every line" from winning.
    return {"fitness": progress + 1.0 * maxouts + 0.05 * rate, "maxouts": maxouts, "rate": rate,
            "progress": progress}


def run_batch(pool, jobs_by_candidate: list[list[tuple[dict, int, int]]]) -> list[list]:
    flat = [job for jobs in jobs_by_candidate for job in jobs]
    games = list(pool.map(game, flat, chunksize=1))
    out, index = [], 0
    for jobs in jobs_by_candidate:
        out.append(games[index:index + len(jobs)])
        index += len(jobs)
    return out


def sample(mean: dict[str, float], spread: dict[str, float], rng: random.Random,
           frozen: str = "l.") -> dict[str, float]:
    candidate = {}
    for key, centre in mean.items():
        if key.startswith(frozen):
            candidate[key] = centre
            continue
        value = rng.gauss(centre, spread[key])
        if key.endswith("danger_start"):
            value = min(14.0, max(2.0, value))
        elif key.endswith("danger_span"):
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
    parser.add_argument("--start-level", type=int, choices=(18, 19), default=19)
    parser.add_argument("--glitch", type=float, default=0.01,
                        help="chance per piece of a misplaced landing (live replays show 1-4%%)")
    parser.add_argument("--spread", type=float, default=0.4, help="initial std-dev as a fraction of each weight")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--phase", choices=("early", "late"), default="early",
                        help="early: weights below level 29 (maxout before 29); late: level-29+ survival weights")
    parser.add_argument("--base", type=Path, help="JSON from an early run; its n.* weights are used as the base")
    parser.add_argument("--output", type=Path, default=Path("dist/stacker.best.json"))
    args = parser.parse_args()

    rng = random.Random(args.seed)
    incumbent = current_weights()
    if args.base:
        incumbent.update({k: v for k, v in json.loads(args.base.read_text(encoding="utf-8")).items()
                          if k.startswith("n.")})
    frozen = "l." if args.phase == "early" else "n."
    mean = dict(incumbent)
    spread = {k: max(0.5, abs(v) * args.spread) for k, v in mean.items()}
    seeds = list(range(5000, 5000 + args.full_games))
    holdout = list(range(9000, 9000 + args.holdout_games))
    level = args.start_level
    started = time.perf_counter()

    def jobs(params, seed_list, glitch=args.glitch):
        return [(params, seed, level, glitch, args.phase) for seed in seed_list]

    with ProcessPoolExecutor() as pool:
        best_params, best = incumbent, summarize(run_batch(pool, [jobs(incumbent, seeds)])[0])
        print(f"incumbent: {best}", flush=True)
        for number in range(args.rounds):
            population = [sample(mean, spread, rng, frozen) for _ in range(args.population)]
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
                  f"score {best['progress']:.0%} "
                  f"rate {best['rate']:.1%} | round top {scored[0][1]['maxouts']:.0%} "
                  f"({time.perf_counter() - started:.0f}s)", flush=True)

        if best_params is incumbent:
            print("No candidate beat the current defaults on the training seeds.")
            return 0
        both = run_batch(pool, [jobs(incumbent, holdout), jobs(best_params, holdout),
                                jobs(incumbent, holdout, 0.0), jobs(best_params, holdout, 0.0)])
        old, new, old_clean, new_clean = (summarize(games) for games in both)
        print(f"holdout ({len(holdout)} unseen games, glitch {args.glitch})\n"
              f"  defaults: maxouts {old['maxouts']:.0%} score {old['progress']:.0%} of max rate {old['rate']:.1%}\n"
              f"  tuned:    maxouts {new['maxouts']:.0%} score {new['progress']:.0%} of max rate {new['rate']:.1%}\n"
              f"without glitches: defaults maxouts {old_clean['maxouts']:.0%}, tuned {new_clean['maxouts']:.0%}")
        print("Tuned weights beat the defaults on held-out seeds." if new["fitness"] > old["fitness"]
              else "Tuned weights did NOT beat the defaults on held-out seeds; keep the defaults.")
        print(f"weights written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
