# FCEUX setup (Windows)

1. Install Python 3.11+ and FCEUX 2.2.x. Use your own `Tetris_USA_1_1` ROM; this project does not include or download ROMs.
2. In FCEUX, load the ROM and configure Controller 1 keys to match `config.example.yaml` (left/right/down arrows, X and Z to rotate). Turn off emulator shortcuts that conflict with gameplay keys or ESC. Keep the game visible, unminimized, and unobstructed.
3. Start an A-Type game at any valid level. The prototype calibrates the well from a live client-area capture, so start the game before calibration.
4. Create and install the environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```

5. Select the 10 by 20 visible playfield, next preview, and (optionally) score, level, and lines digit boxes in the calibration windows. Cancel optional selections you do not want:

   ```powershell
   .\.venv\Scripts\python.exe -m autopilot calibrate --config config.yaml
   ```

6. Confirm the selected rectangle and key bindings in `config.yaml`. Run dry mode first, check that its board estimate and preview match FCEUX, then start live mode:

   ```powershell
   .\.venv\Scripts\python.exe -m autopilot run --config config.yaml --dry-run
   .\.venv\Scripts\python.exe -m autopilot run --config config.yaml
   ```

Press ESC to stop and release injected keys. If FCEUX is not open, the runner waits and retries; it begins capture when a matching visible window appears. Focus loss suspends input until FCEUX is focused again. If FCEUX is paused, resume it manually. Do not use memory-watch tools, Lua RAM APIs, or ROM introspection with the agent.

The current calibration flow selects the board. Add optional `next_piece` and HUD ROIs in YAML only after confirming coordinates against captured frames. Input scan codes currently support arrows, X/Z, A/S, Space, and Enter; update the controller map if your configured keys differ.
