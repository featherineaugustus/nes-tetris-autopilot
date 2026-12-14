# Performance and validation

## Simulated results (not live play)

`python tools/benchmark.py --seeds 64 --pieces 3000 --strategy stacker --start-level 18 --goal-lines 230 --goal-score 999999 --stress` measures the default `stacker` strategy. It starts at level 18, plays past level 29 to a 999,999-point maxout, injects late observations and missed taps, and draws pieces with the NES reroll rule (roll 0-7, reroll once on a 7 or a repeat). The result line reports the **Tetris rate** (4 × Tetrises ÷ lines) next to lines, score and how many games reached the goal.

| Seeds (none used for tuning) | Previous weights | Current weights | Tetris rate (current) |
| --- | --- | --- | --- |
| 0-63 | 42 / 64 maxouts (66%) | 49 / 64 maxouts (77%) | 57.1% |
| 9000-9063 (held-out check in `tools.tune`) | 38 / 64 (59%) | 43 / 64 (67%) | 55.7% |

Treat these as simulator numbers: the real NES generator is an LFSR, FCEUX timing and vision errors are not modelled, and weights tuned on a seed set score higher on it than on new seeds (the tuner reported 91% on its 32 training seeds versus 67% on held-out ones), so only the unseen-seed columns count. Maxout reliability and a 70% Tetris rate are **not yet achieved**: roughly one game in four still tops out or dies, and the Tetris rate plateaued near 57%. Soft-drop points are not counted.

### How the stacker is built and tuned

Full description of the features, search and training method: [model.md](model.md). Summary:

`stacker` (`autopilot/dellacherie.py`) combines Dellacherie features (landing height, eroded cells, row and column transitions, holes, wells) with the features used by BCTS and StackRabbit: hole depth, rows with holes, bumpiness outside the well, I-dependencies, and readiness of the four rows above the well. Weights are in `STACKER` and were fit with the cross-entropy method (`python -m tools.tune --rounds 10`, which races candidates and checks the winner on held-out seeds). When tuning, score each game as "reached maxout" and keep a Tetris-rate term: scoring survival alone drives the optimizer to burn every line (100% survival, about 1% Tetris rate). Always confirm a winner on seeds it was not tuned on.

Taps are modelled at 30 Hz, the ceiling the NES allows because it reads input once per frame. Both the planner and the benchmark drop routes that cannot finish before the piece lands; the old planner allowed placements the piece could never reach, so earlier numbers were optimistic. A third-piece expectation search exists behind `DEEP_WEIGHT` in `planner.py`. It is off because it was about 15 times slower with no measurable gain.

Speed: about 6 ms per piece on one core. A 10-round `tools.tune` run takes about 18 minutes on 24 cores (racing candidates made rounds about 3x faster than playing every candidate on every seed). Further speed-ups need a compiled evaluator.

## Train the Level 29 strategy

The `level29` scorer uses Dellacherie’s landing height, eroded piece cells, row transitions, column transitions, holes, and cumulative wells. It also rewards four-line clears and building toward one in the rightmost column. The burn guard discourages small clears and filling that column while the stack is low. It fades as the board gets crowded so the bot can clear lines to survive. Move search and the next piece preview are used both in training and in live play.

Run the cross-entropy trainer from the repository root:

```powershell
.\.venv\Scripts\python.exe -m tools.train --output dist/level29.weights.json
```

The trainer compares candidates on the same seeded level-19 games by default. Pass `--start-level 18` to train for a level-18 start. It ranks them first by how often they reach level 29 and 999,999 points in the same game. Next it compares level-29 finishes and score. It selects finalists on separate games and promotes a candidate only if the held-out results improve. The bot loads `level29.weights.json` from beside the active `config.yaml` when play starts. When the file is absent, it uses the built-in Dellacherie weights. Benchmark scores include line-clear points and omit soft-drop points.

Training and the benchmark use the NES reroll piece source by default (`tools/benchmark.py --source uniform` restores the old one) and approximate late frames and missed inputs. Set `record_games: true` in the active config to write a JSONL replay under `replays/`. It contains observed boards, planned placements and input outcomes. The last observed pose can be earlier than the actual lock frame. Replays are for checking the simulator against live play.

Run offline checks with `python -m pytest` and the synthetic seeded planner benchmark with `python tools/benchmark.py --seeds 20`. The benchmark uses the NES reroll piece sequence by default, supplies the true upcoming piece to its two-piece lookahead, and reports Tetris clears separately. It is a repeatable stress test, not the NES piece generator or a live-play result. On the target PC, measure screen capture time, decision time, input-to-visible-motion latency, and ESC-to-key-release latency separately. Repeat at starting levels 0, 9, 15, 18 and the fastest levels reached through normal play. Record survival, score, line clears, tracking errors and the game level; do not report a single successful run as a guarantee.

The planner filters placements through a geometric route at the observed height and applies a gravity budget of two emulated frames per tap (30 Hz). Routes are sent open-loop as one-frame press/release hyper-taps, with shifts and rotations paired when the NES allows, and verified afterwards. It does not simulate NES DAS, frame ordering, or exact rotation timing. The real-time loop verifies observations and makes corrective taps, but needs emulator-session validation before unattended use. Palette transitions, line-clear animations, arbitrary mid-game attachment, and extreme-speed play remain areas for measured follow-up work. No memory access is used.
