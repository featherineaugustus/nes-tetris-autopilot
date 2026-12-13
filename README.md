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

Dry-run prints visual decisions without injecting input. Press **ESC** to stop either mode; all held keys are released. Live mode retries when FCEUX is unavailable, waits for its window to regain focus, and pauses on game-over/full-board screens until a playable piece appears. Key timing adapts to the visible NES level. Keep local configs, ROMs, save states, and desktop recordings out of version control.

## Current capabilities

The package captures the FCEUX client area, segments the board and next preview, estimates the active piece across frames, reads HUD digits with built-in glyphs, simulates board placement and scores candidates, and sends guarded scan-code taps. The default `tetris` strategy values four-line clears highly and maintains a right-edge well; the route planner can use either Z or X rotation. Classic NES Tetris does not award modern T-spin bonuses, so rotations are selected for legal placement and line scoring. Optional local templates can tune OCR for unusual palettes. Simulator tests run without FCEUX. Computer-vision confidence depends on display scaling, palette, overlays, and ROI accuracy; verify dry-run recognition before live control. High-speed real-game validation requires the target emulator setup; this prototype does not claim reliable level-29 play.

See [vision calibration](docs/vision_calibration.md) and [performance notes](docs/performance.md). Run tests with `python -m pytest`.
