# Performance and validation

## Train the Level 29 strategy

The `level29` scorer uses Dellacherie’s landing height, eroded piece cells, row transitions, column transitions, holes, and cumulative wells. It also rewards four-line clears and building toward one in the rightmost column. The burn guard discourages small clears and filling that column while the stack is low. It fades as the board gets crowded so the bot can clear lines to survive. Move search and the next piece preview are used both in training and in live play.

Run the cross-entropy trainer from the repository root:

```powershell
.\.venv\Scripts\python.exe -m tools.train --output dist/level29.weights.json
```

The trainer compares candidates on the same seeded level-19 games by default. Pass `--start-level 18` to train for a level-18 start. It ranks them first by how often they reach level 29 and 999,999 points in the same game. Next it compares level-29 finishes and score. It selects finalists on separate games and promotes a candidate only if the held-out results improve. The bot loads `level29.weights.json` from beside the active `config.yaml` when play starts. When the file is absent, it uses the built-in Dellacherie weights. Benchmark scores include line-clear points and omit soft-drop points.

Training uses a uniform piece source and approximates late frames and missed inputs. Set `record_games: true` in the active config to write a JSONL replay under `replays/`. It contains observed boards, planned placements and input outcomes. The last observed pose can be earlier than the actual lock frame. Replays are for checking the simulator against live play.

Run offline checks with `python -m pytest` and the synthetic seeded planner benchmark with `python tools/benchmark.py --seeds 20`. The benchmark uses a uniform piece sequence, supplies the true upcoming piece to its two-piece lookahead, and reports Tetris clears separately. It is a repeatable stress test, not the NES piece generator or a live-play result. On the target PC, measure screen capture time, decision time, input-to-visible-motion latency, and ESC-to-key-release latency separately. Repeat at starting levels 0, 9, 15, 18 and the fastest levels reached through normal play. Record survival, score, line clears, tracking errors and the game level; do not report a single successful run as a guarantee.

The planner filters placements through a geometric route at the observed height and applies a rough gravity budget of two emulated frames per correction. Consecutive horizontal steps are sent as one-frame press/release hyper-taps and verified after each burst; rotations remain single-step. It does not simulate NES DAS, frame ordering, or exact rotation timing. The real-time loop verifies observations and makes corrective taps, but needs emulator-session validation before unattended use. Palette transitions, line-clear animations, arbitrary mid-game attachment, and extreme-speed play remain areas for measured follow-up work. No memory access is used.
