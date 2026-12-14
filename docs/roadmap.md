# NES Tetris Autopilot — Development Plan

## 1. Goal

Build a local Windows application that automatically plays classic Nintendo NES Tetris in **FCEUX 2.2.x**, using the user's existing **`Tetris_USA_1_1`** ROM. The user opens the emulator, starts an A-Type game at any available starting level, and launches the agent. It reads only the visible game screen, selects placements, and sends normal controller keyboard inputs until **ESC** is pressed, the game ends, or safe operation becomes impossible.

Prioritize survival, high scores, Tetrises, and fast reliable control. Do not require a particular starting level or an empty board. Do not download or distribute ROMs. This is a local, offline, tool-assisted player, not a competitive leaderboard submission tool.

## 2. Technology

- Python 3.11+; `numpy`, `opencv-python`, `mss`, `pywin32`, `pynput`, `pytest`.
- Use Windows `SendInput` (scan-code keydown/keyup) for controller inputs; validate that FCEUX accepts them. Keep a configurable key mapping; never assume defaults.
- Use OpenCV digit-template matching for HUD OCR; optional Tesseract fallback for debugging, not the real-time control loop.
- Use a custom NES Tetris simulator and beam-search planner, optionally Numba or compiled code if profiling warrants it. No LLM, cloud API, or reinforcement learning is necessary for the first version.
- Default to native NTSC emulation speed. An optional frame-advance mode may be added for debugging or tool-assisted high-level play, clearly distinguished from real-time performance.

## 3. User workflow

1. Open FCEUX 2.2.x, load the user's ROM, and configure controller 1 keys. Disable conflicting emulator hotkeys, especially any ESC mapping.
2. Start A-Type at the desired level (or pause an existing game). Keep the emulator visible and unobstructed.
3. Run `python -m autopilot run --config config.yaml`. On first launch, select/calibrate the board, next-piece and HUD regions and verify the key bindings.
4. The agent recognizes the current board, level and pieces; it begins when the emulator is focused and a valid gameplay state is visible. Resume the emulator manually if necessary.
5. Play automatically, adapting to level transitions. Show a small optional separate status window or console: level, lines, score, confidence, target placement, FPS and latency.
6. Press **ESC** anywhere to stop. Immediately release every injected key and terminate the control loop. Never automatically restart after game over.

Example configuration (all values are placeholders until calibrated):

```yaml
window_title_contains: "FCEUX"
rom_label: "Tetris_USA_1_1"
mode: realtime
capture_fps: 120
stop_key: esc
strategy: balanced
keys:
  left: left
  right: right
  down: down
  rotate_a: x
  rotate_b: z
# Board, preview and HUD ROIs saved by calibration.
```

## 4. Architecture

```text
FCEUX window -> screen capture -> vision / HUD OCR -> state tracker
                                                        |
                                              NES rules simulator
                                                        |
                                               placement planner
                                                        |
                                        frame-aware input controller
                                                        |
                                                   FCEUX window

Global ESC listener -> stop event -> release keys / terminate
```

### A. Screen capture and calibration

- Locate the actual FCEUX client window via Win32; capture the visible game viewport, not arbitrary desktop content.
- Account for DPI scaling, window resizing, integer/noninteger scaling, letterboxing and borders. Map image coordinates to a 10-column × 20-visible-row grid.
- Calibrate from user-selected board corners or reliable anchors; save relative ROI coordinates. Sample interior tile pixels rather than borders.
- Capture only the latest frame (drop old frames). Timestamp all captures using a monotonic clock; detect duplicates/staleness. Request 120 capture FPS but measure actual unique emulator frames (roughly 60 per second at NTSC speed).
- Suspend control if the target loses focus, is minimized/covered, moves outside the calibrated region, or cannot be confidently recognized. Require explicit re-arm after unsafe focus loss; never send game keys to another app.

### B. Computer vision and OCR

- Read locked cells using empty-vs-filled tile classification, with palette-independent brightness/texture features and calibrated color templates. Support level-dependent palette changes.
- Recognize all seven tetrominoes (I, O, T, S, Z, J, L), their NES orientations, positions and the NEXT preview using shape templates.
- Separate the moving piece from the settled stack using temporal changes, legal shape hypotheses, tracked prior state and predicted movement. Handle touching blocks, partial spawn visibility and stationary pieces. Do not blindly subtract the previous frame.
- Read SCORE, LEVEL and LINES using digit templates and confidence scores. Validate against expected score/line changes; retain the last reliable value through animations. HUD OCR is lower frequency than board tracking.
- Detect title/menu, pause, active play, entry delay, line-clear animation, game over and unknown states. Avoid treating animations as permanent board changes.
- During a mid-game attachment, reconstruct the state across several frames before acting. If ambiguous, abstain rather than guessing.

### C. NES-specific simulation

- Implement Nintendo Rotation System, exact piece spawn positions/orientations, collisions and hidden spawn space as applicable. No SRS wall kicks, hold, ghost piece, hard drop or modern lock delay.
- Implement NTSC gravity, down-button behavior, immediate lock when a downward step fails, DAS (delayed auto shift), entry/line-clear delays and frame ordering. Validate these against actual emulator observations.
- Nominal gravity in frames per row: level 0 = 48; 1–9 = 43, 38, 33, 28, 23, 18, 13, 8, 6; 10–12 = 5; 13–15 = 4; 16–18 = 3; 19–28 = 2; 29+ = 1. Default DAS: initial repeat after 16 frames, subsequent repeats every 6 frames. Model carried DAS charge where observable/inferable.
- Implement A-Type level transitions based on starting level and total lines, and scoring (40/100/300/1200 for 1/2/3/4 lines, multiplied by level + 1, with separate soft-drop points). Use observed HUD level as authority if the simulator differs.
- Treat the NEXT piece as known; do not assume a modern 7-bag randomizer. Future pieces beyond NEXT are unknown.
- Unit-test every rotation, collision, line clear, gravity band, level transition and input sequence.

### D. Placement and search

1. Generate **reachable** placements with frame-aware BFS or a compact beam search over position, orientation, gravity timing, button history and DAS. Avoid assuming that every theoretical column/orientation is reachable before lock.
2. Simulate locking and line clears for each candidate. Evaluate resulting board quality.
3. Perform two-piece lookahead using the visible NEXT piece, respecting entry timing and reachability. Optionally add probabilistic deeper lookahead after the MVP.
4. Select the best placement and return a timed button sequence. Preserve a fast fallback candidate in case the planning budget expires.

Initial scoring function (weights are tunable, not a trained optimum):

```text
utility = + 10 * cleared_lines
          + 20 * is_tetris
          -  8 * holes
          -  3 * covered_holes
          -  0.5 * aggregate_height
          -  1.5 * bumpiness
          -  2 * max_height
          -  4 * dangerous_spawn_obstruction
          +  well_and_surface_quality_bonus
          -  timing_risk_penalty
```

Prefer a clean right-side well and flat, hole-free stacking when safe. Support `survival`, `balanced` and `tetris` strategies. Increase risk penalties at high levels; clear singles/doubles rather than force Tetrises when top-out risk is high. Tune using simulated games across many seeds, not a single lucky game.

### E. Real-time controller

- Use calibrated controller bindings for left/right/down/A/B, normal NES key presses only. Generate deliberate keydown/keyup transitions, including rapid taps, holds and release frames.
- Track expected piece pose after each action and compare against the newest frame. Replan if actions fail or gravity advances unexpectedly.
- Pipeline capture, tracking and search; use latest-frame semantics and a monotonic timing source. Precompute placements where possible and warm up compiled code before starting.
- Soft-drop only after safe placement/alignment; avoid speeding up gravity while still maneuvering. Do not attempt a hard drop.
- At levels 19–28, use short-latency reachable-placement search; at 29+, favor near-spawn placements and explicitly monitor timing failures. Native-speed Windows screen capture and input injection may be too slow to reliably play extreme levels. Do not claim guaranteed level-29 survival.
- Optional frame-advance mode: use configurable FCEUX pause/frame-advance hotkeys, one emulated frame per verified step. Keep the same visual-only perception path. Confirm behavior in the user's exact 2.2.x build; never silently change emulation speed.

### F. Stop and recovery

- Run a global ESC listener independently of capture/search workers. Latch a stop event; block subsequent keydown calls under a shared input guard and release all held keys. Check the event before and during every action. Add a watchdog and `try/finally` cleanup; support Ctrl+C.
- Stop sending input on invalid window, low confidence, stale capture, focus loss, repeated mismatches or game over. No uncontrolled retries or automatic game restarts.
- Log errors and return control to the user. ESC stops the bot, not necessarily the running game; optional emulator pause on exit only if explicitly configured and the correct window is focused.

## 5. Repository structure

```text
nes-tetris-autopilot/
??? AGENTS.md
??? README.md
??? pyproject.toml
??? config.example.yaml
??? autopilot/
?   ??? capture.py
?   ??? calibration.py
?   ??? vision.py
?   ??? ocr.py
?   ??? tracker.py
?   ??? nes_rules.py
?   ??? simulator.py
?   ??? planner.py
?   ??? controller.py
?   ??? safety.py
?   ??? runner.py
?   ??? launcher.py
??? assets/digit_templates/
??? tests/
??? tools/
?   ??? build_windows.ps1
?   ??? benchmark.py
?   ??? replay.py
??? docs/
    ??? roadmap.md
    ??? setup_fceux.md
    ??? vision_calibration.md
    ??? performance.md
```

## 6. Implementation phases and acceptance criteria

| Phase | Deliverable | Acceptance test |
|---|---|---|
| 1 | Capture, calibration, input and ESC | Correct viewport and key mapping; focus loss and ESC release every key; no inputs to unrelated windows. |
| 2 | Vision and OCR | Annotated captures across several levels; target ≥99% locked-cell accuracy, ≥98% active/next recognition on a held-out labeled set; report exact-board accuracy too. |
| 3 | Rules simulator and planner | Deterministic tests for NES rules; seeded simulation benchmark; no illegal placements. |
| 4 | Closed-loop MVP | Play actual emulator at level 0, then 9; support arbitrary valid mid-game attachment and HUD changes. |
| 5 | High-speed optimization | Benchmark levels 15, 18, 19 and later level 29+ via normal progression or user-provided saved states. Report survival, scores, tracking errors and timing rather than promising success. |
| 6 | Polish and documentation | One-command startup after calibration, dry-run mode, replay tests, setup guide and documented limitations. |

Performance goals: target capture-to-decision p95 below 10 ms excluding unavoidable frame acquisition delay; measure end-to-end input latency independently; target ESC-to-key-release p95 below 100 ms on the user's machine. Run at least 20 benchmark seeds in simulation per strategy and multiple real emulator sessions per tested level. Test resize, pause, line clears, palette changes, focus loss, ESC during key hold, exceptions and game over.

## 7. Useful commands

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m autopilot calibrate
.\.venv\Scripts\python.exe -m autopilot run --dry-run
.\.venv\Scripts\python.exe -m autopilot run --config config.yaml
.\.venv\Scripts\python.exe -m pytest
```

Implement these CLI commands as part of the project. Dry-run must draw/log decisions without injecting keys. Keep ROMs, save states, personal desktop recordings and local calibration files out of Git.

## 8. Instructions to the coding agent

Implement the entire project in phases, starting with a working low-level prototype rather than an elaborate UI. Read this plan, create the files, add tests and run all tests available in your environment. Keep modules small, typed and documented. Do not substitute a generic modern Tetris simulator or read emulator RAM, use Lua memory hooks, inspect ROM internals, or obtain hidden game information. The game state must come from visible screen pixels; keyboard controls are the only gameplay actuation. Use recorded/synthetic fixtures for automated tests when FCEUX is unavailable. Do not claim real emulator validation unless it was actually performed. Document the local calibration steps and any manual validation remaining. Continue through all phases where feasible without asking unnecessary questions.

## Remaining work

## High-Speed Gameplay

- [ ] Measure and tune horizontal hyper-tap burst size at levels 19-29; same-direction taps are now batched and verified from pixels, while rotations remain single-step.
- [ ] Replace the planner's rough two-frames-per-correction budget with frame-by-frame NES gravity, DAS, rotation, and lock timing; keep a safe reachable fallback when time is short.
- [ ] Avoid soft-drop input when natural gravity is already one row per frame; measure whether down input adds value at levels 19-29.
- [ ] Validate key pulse duration and arrow/rotation mappings against FCEUX 2.2 on real gameplay at levels 18, 19, and 29.

## Vision and Planning

- [ ] Extend active-piece tracking to fast falls, line-clear animations, and flashing game-over frames using screen capture only. A stale pose is now reused only if it can still descend.
- [ ] Verify the board, next-piece, score, line, and level ROIs across common FCEUX window sizes and display scaling settings.
- [ ] Measure `stacker` reliability in FCEUX over many games: one maxout (999,999 at 379 lines) in four live games so far; simulated maxouts are 66% on unseen seeds with a 27% Tetris rate (see docs/performance.md). Consider a compiled evaluator to allow deeper search.
- [ ] Tune the Tetris-first strategy with replayable screen captures. Measure Tetris clears, stack height, holes, input misses, and top-outs; keep the right-side I well only when the board state supports it.
- [ ] Add integration tests for missed taps, repeated piece types, fast gravity, and uncertain OCR without reading emulator memory.

## Release Checks

- [ ] Run sustained live trials at starting levels 0, 9, 18, 19, and 29; record scores and survival time.
- [ ] Update setup and troubleshooting docs with tested FCEUX controller mappings, calibration examples, and known high-level limitations.

## References

- FCEUX help: https://fceux.com/web/help/Gettingstarted.html
- FCEUX frame advance and input: https://fceux.com/web/help/NES.html
- NES Tetris rules and timing: https://tetris.wiki/Tetris_(NES)

