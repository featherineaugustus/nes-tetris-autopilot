# Performance and validation

## Live results in FCEUX 2.2.3 (level 19 start, A-Type, one bot running)

| Run | Weights | Lines | Score | Tetris rate | Ended |
| --- | --- | --- | --- | --- | --- |
| 1 | tuned on a 4% glitch model | 236 | 760,580 | 31% | topped out at level 29 |
| 2 | tuned on a 1.5% glitch model | 254 | 628,880 | 11% | topped out at level 30 |
| 3 | current (2-3 frame delay model) | 240 | 849,840 | 42% | topped out at level 30: the HUD read level 30 as 0, so the planner assumed slow gravity |
| 4 | current, with the level fix | 379 | **999,999** | 28% | maxout reached |

Four games are not a reliability estimate: one maxout in four, with the three failures all explained
(see below) but only one of them fixed. Earlier runs with an older model reached 131k, 159k and 359k and died at level 19;
they ran while benchmarks were using the CPU, and the board-misread rate fell from 2-4% to about 1% once
the machine was quiet. **Do not run benchmarks, tuning or builds while the bot plays.** Starting a second
bot while the first still runs makes both send keys and ruins the game.

### Later live games: maxout-before-29 weights and the next-piece fix

| Loop | Games | Maxouts | Other results (lines / score) |
| --- | --- | --- | --- |
| A: tuned weights, next piece unread for I, T and O | 7 | 1 (300 lines) | 58 / 276,400; 134 / 435,200; 17 / 59,200; 115 / 479,600; 123 / 452,800; 4 / 24,000 |
| B: same weights, next-piece reader fixed | 7 | 1 (282 lines) | 192 / 863,600; 83 / 420,400; 23 / 122,800; 237 / 980,000 (died at level 29); 101 / 324,800; 160 / 683,040 |

Replays showed the bot planned with **no next piece in 43% of its moves** in loop A: at level 19 the game draws
the I, T and O previews as white squares with only a thin red border, the reader only counted colored pixels,
and a flat I is wider than the calibrated preview box. The reader now falls back to a brightness mask and reads
10% wider on each side (`NEXT_SIDE_PAD`); the next piece was unknown for 0-1% of moves in loop B. The simulator
always assumes the next piece is known, so this was a live-only loss. Both maxouts came after level 29 (level 29
starts at 230 lines), not before it, and 14 games remain a small sample. A few games still end early (17-101 lines).

### Level 18 start: a maxout before level 29

| Game | Lines | Score | Notes |
| --- | --- | --- | --- |
| 1 | 116 | 480,700 | topped out |
| 2 | 234 | 999,999 | capped at 999,080 on 233 lines, in level 29: just after the goal |
| 3 | 228 | **999,999** | capped by a clear made at level 28 (224 lines, 972,540 before it); 62% Tetris rate |
| 4 (with sound) | 226 | **999,999** | capped by a clear made at level 28 (222 lines, 986,780 before it); 65% Tetris rate |

Level 18 falls a row every 3 frames for the first 130 lines, which forgives late key presses; the simulator
gives the same maxout-before-29 rate as level 19 (about 14% with 1% misplaced pieces, about 44% with none) but
games last longer (197 lines against 157 with misplaced pieces). Level 29 starts at 230 lines from level 18 or 19,
so "before level 29" means the capping clear is made with 229 lines or fewer. Across 27 live games over all
versions of the model, 7 reached 999,999 and two did so before level 29. Tetris is not a solved game: the
pieces come from the NES's pseudo-random generator, so even good play can go long stretches without an I, and the
best published bot (meatfighter's, which reads memory) reports about 47% maxouts before level 29. This bot's
simulator ceiling with perfect execution is about the same, so a guaranteed maxout is not realistic.


### Simulator performance of the deployed model (192 seeded games for the first four rows, 96 for the last two)

| Start | Misplaced pieces | Maxout before level 29 | Tetris rate | Maxout at any point |
| --- | --- | --- | --- | --- |
| 18 | 1% | 14% (26 of 192) | 54% | 54% (52 of 96) |
| 18 | none | 45% (86 of 192) | 61% | 80% (77 of 96) |
| 19 | 1% | 14% (27 of 192) | 55% | not run |
| 19 | none | 44% (85 of 192) | 61% | not run |

Reproduce with `python -m tools.benchmark --strategy stacker --start-level 18 --stress --glitch 0.01 --stop-level 29 --seeds 192`
(add `--goal-lines 0 --goal-score 999999 --pieces 4000` for the any-point rows). The live bot matches the 1% column more
closely than the no-misplacement column; it is within a few points of the best published bot (about 47% before level 29, with exact inputs).

### Recording with sound

FCEUX must have sound enabled (Config, Sound; `"sound" 1` in `fceux.cfg`); with it off the game is silent and nothing can
be recorded. `python -m autopilot run --record-audio` captures the system output (WASAPI loopback, needs `pip install pyaudiowpatch`
and an `ffmpeg`) and adds it to the clip; the clip is cropped to the game, and the video is held on the wall clock so the
sound stays in step. Windows delivers no audio while the output is silent, so chunks are placed by arrival time. Keep the PC quiet while recording.

Live findings that shaped the model:

- Keys land: 98-99% of sent inputs are confirmed on screen, also at level 29 (143 of 153), median 31-47 ms.
- At 1 frame per row, a stack taller than about 9 rows leaves 1-3 frames, so a piece (especially an I
  needed for a deep well) cannot reach its target. The tuned level-29 weights (`STACKER_L29`) burn earlier.
- Level readings: levels only rise in a game, so `vision.stable_level` ignores a lower reading (the HUD read
  level 30 as 0). Restarts are detected from the line counter.
- Observation delay is 2-3 frames (capture ~17-21 ms, planning, once-per-frame emulator input poll), which is
  1 row at level 19 but 2-3 rows at level 29. The simulator models the delay in frames.

## Simulated results (not live play)

`python tools/benchmark.py --seeds 96 --pieces 4000 --strategy stacker --start-level 19 --goal-score 999999 --stress --glitch 0.01` measures the default `stacker` strategy. It starts at level 19, plays past level 29 to a 999,999-point maxout, injects 0-8 frames of observation delay, 6% missed taps and (with `--glitch p`) a chance `p` per piece of landing at a random legal spot, and draws pieces with the real NES generator (`--source nes`: 16-bit LFSR stepped every frame, reroll on a 7 or a repeat; `--source reroll`/`uniform` are available for comparison). The result line reports the **Tetris rate** (4 × Tetrises ÷ lines).

Held-out seeds in `tools.tune` (96 games none of which were used for tuning, 1% glitch):

| Weights | Maxouts | Maxouts with no glitch | Tetris rate |
| --- | --- | --- | --- |
| Previous | 56% | 79% | 13.4% |
| Current | 66% | 86% | 27.4% |

Treat these as simulator numbers. Weights tuned on a seed set score higher on it than on new seeds (the tuner reported 75% on its training seeds against 66% held out), so only held-out numbers count. Maxout is **not guaranteed**: roughly one simulated game in three still tops out or dies, mostly from a misplaced piece or a drought of I pieces at level 29+. Soft-drop points are not counted.

### How the stacker is built and tuned

Full description of the features, search and training method: [model.md](model.md). Summary:

`stacker` (`autopilot/dellacherie.py`) combines Dellacherie features (landing height, eroded cells, row and column transitions, holes, wells) with the features used by BCTS and StackRabbit: hole depth, rows with holes, bumpiness outside the well, I-dependencies, and readiness of the four rows above the well. Weights are in `STACKER` and were fit with the cross-entropy method (`python -m tools.tune --rounds 10`, which races candidates and checks the winner on held-out seeds). When tuning, score each game as "reached maxout" and keep a Tetris-rate term: scoring survival alone drives the optimizer to burn every line (100% survival, about 1% Tetris rate). Always confirm a winner on seeds it was not tuned on.

Taps are modelled at 30 Hz, the ceiling the NES allows because it reads input once per frame. Both the planner and the benchmark drop routes that cannot finish before the piece lands; the old planner allowed placements the piece could never reach, so earlier numbers were optimistic. A third-piece expectation search was tried and removed: it was about 15 times slower with no measurable gain.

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
