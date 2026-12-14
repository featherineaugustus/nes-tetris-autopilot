# NES Tetris Autopilot

Windows prototype for playing the user's own **Tetris_USA_1_1** in FCEUX 2.2 using visible pixels and ordinary controller keys. It does not inspect emulator memory, ROM data, Lua hooks, or save-state internals.

## Setup

Use Python 3.11 or newer. Follow [the FCEUX setup guide](docs/setup_fceux.md), install the package, calibrate the visible well, and run the agent:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m autopilot calibrate --config config.yaml
.\.venv\Scripts\python.exe -m autopilot run --config config.yaml --dry-run
.\.venv\Scripts\python.exe -m autopilot run --config config.yaml
```

## Double-click Windows build

With FCEUX and Tetris open, run this once from PowerShell in the repository:

```powershell
.\tools\build_windows.ps1
```

This creates `dist\NesTetrisAutopilot.exe` and places the local `config.yaml` and `assets` beside it. Double-click the EXE to open the dashboard. Click **Start**, then focus FCEUX. The dashboard shows the game’s HUD and tracks singles, doubles, triples, and Tetrises observed during the session, plus the **Tetris rate**: lines cleared by Tetrises divided by total lines (4 × Tetrises ÷ lines). If you attach mid-game, the HUD can show the game’s total lines while the clear counts start at zero. Click **Stop** or press **Esc** to release the keys. Use `build_windows.ps1 -Console` for a console build that accepts `--dry-run`.

You can click **Start** before selecting a level. The bot waits until the calibrated playfield is visible and it sees a piece fall. Leaving gameplay or switching away from FCEUX returns it to waiting.

**Record gameplay on Start** is enabled by default. Video begins when a piece falls and includes the full FCEUX game area so the score is visible. It saves locally when the game ends or you click **Stop** or press **Esc**. Use **Videos** to open the recordings folder. Clips contain video only.

Dry-run prints visual decisions without injecting input. Press **ESC** to stop either mode; all held keys are released. Live mode retries when FCEUX is unavailable, waits for its window to regain focus, and pauses on game-over/full-board screens until a playable piece appears. Key timing adapts to the visible NES level. Keep local configs, ROMs, save states, and desktop recordings out of version control.

## Current capabilities

The default `stacker` strategy aims for a 999,999-point maxout first and a high Tetris rate second. It keeps a right-edge well, stacks flat, and only burns lines as the stack gets high. Use a level 19 A-Type start (hold the NES A button while pressing Start) for the 230-line run to level 29. The planner can wait for gravity, slide under an overhang, or rotate around the NES pivot when the resulting position fits. Set `strategy: level29` (trained Dellacherie weights) or `strategy: tetris` in YAML for the older evaluators.

The package captures the FCEUX client area, segments the board and next preview, estimates the active piece across frames, reads HUD digits with built-in glyphs, simulates board placement and scores candidates, and sends guarded scan-code input. Routes are sent open-loop as hyper-taps at the NES ceiling of 30 Hz (a one-frame press and a one-frame release, `HYPERTAP_FRAMES = 2` in `nes_rules.py`) and checked against the next visible pose. The planner only prefers routes that finish before gravity lands the piece; the route planner can use either Z or X rotation. Classic NES Tetris does not award modern T-spin bonuses, so rotations are selected for legal placement and line scoring. Optional local templates can tune OCR for unusual palettes. Simulator tests run without FCEUX. Computer-vision confidence depends on display scaling, palette, overlays, and ROI accuracy; verify dry-run recognition before live control. High-speed real-game validation requires the target emulator setup; this prototype does not claim reliable level-29 play. Simulated results are in [performance notes](docs/performance.md).

See [vision calibration](docs/vision_calibration.md), the [model, features and training method](docs/model.md), and [performance notes](docs/performance.md). Run tests with `python -m pytest`.
Development plan and remaining work are consolidated in [docs/roadmap.md](docs/roadmap.md).
