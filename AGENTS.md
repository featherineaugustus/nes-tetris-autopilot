# Repository Guidelines

## Project Structure & Module Organization

`autopilot/` contains the Python application: Windows capture, calibration, vision/OCR, NES rules, planning, safety, controller input, and CLI. `tests/` holds offline unit tests. `assets/digit_templates/` is for locally created OCR glyph templates. `tools/` contains visual replay utilities, and `docs/` covers FCEUX setup, calibration, and performance. Keep ROMs, save states, captures, and local `config.yaml` files out of Git.

## Build, Test, and Development Commands

Create a Windows environment and install editable dependencies with `python -m venv .venv` and `..venv\Scripts\python.exe -m pip install -e ".[dev]"`. Run `python -m autopilot calibrate --config config.yaml` to select the playfield, `python -m autopilot run --config config.yaml --dry-run` to inspect decisions without input, and omit `--dry-run` for live input. Run `python -m pytest` for offline tests.

## Coding Style & Naming Conventions

Use Python 3.11+, four-space indentation, type hints for public functions, `snake_case` for modules and functions, and `CapWords` for classes. Keep emulator access in screen capture and keyboard control modules. Game observations must come from pixels; do not add memory readers, ROM parsers, Lua hooks, or hidden-state interfaces.

## Testing Guidelines

Use pytest with files named `test_*.py`. Keep simulator, tracking, and vision helper tests deterministic and independent of FCEUX. Put captured-image replays behind explicit local fixtures; never commit user desktop captures. Document manual emulator checks separately from automated results.

## Commit & Pull Request Guidelines

No commit history is present yet, so use concise imperative subjects (for example, `Add board calibration flow`). Describe behavior changes, commands run, and any manual FCEUX validation in pull requests. Include screenshots only for UI or calibration changes, with private desktop details removed.
