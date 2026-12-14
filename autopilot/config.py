from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class ROI:
    left: int
    top: int
    width: int
    height: int


@dataclass
class AppConfig:
    window_title_contains: str = "FCEUX"
    rom_label: str = "Tetris_USA_1_1"
    mode: str = "realtime"
    capture_fps: int = 60
    strategy: str = "stacker"
    record_games: bool = False
    calibration_file: str = "config.yaml"
    keys: dict[str, str] = field(default_factory=lambda: {
        "left": "left", "right": "right", "down": "down", "rotate_a": "z", "rotate_b": "x"
    })
    stop_key: str = "esc"
    board: ROI | None = None
    next_piece: ROI | None = None
    hud: dict[str, ROI] = field(default_factory=dict)
    vision: dict[str, Any] = field(default_factory=dict)
    directory: Path = field(default_factory=Path.cwd, init=False, repr=False)

    @classmethod
    def load(cls, path: str | Path) -> "AppConfig":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        def roi(value: Any) -> ROI | None:
            if not isinstance(value, dict):
                return None
            return ROI(**{k: int(value[k]) for k in ("left", "top", "width", "height")})
        config = cls(**{k: v for k, v in raw.items() if k in {
            "window_title_contains", "rom_label", "mode", "capture_fps", "strategy",
            "calibration_file", "keys", "stop_key", "vision", "record_games"
        }})
        config.directory = Path(path).resolve().parent
        config.board = roi(raw.get("board"))
        config.next_piece = roi(raw.get("next_piece"))
        config.hud = {name: parsed for name, value in (raw.get("hud") or {}).items()
                      if (parsed := roi(value)) is not None}
        return config

    def save(self, path: str | Path) -> None:
        raw = {k: getattr(self, k) for k in (
            "window_title_contains", "rom_label", "mode", "capture_fps", "strategy",
            "calibration_file", "keys", "stop_key", "vision", "record_games"
        )}
        raw["board"] = vars(self.board) if self.board else None
        raw["next_piece"] = vars(self.next_piece) if self.next_piece else None
        raw["hud"] = {name: vars(value) for name, value in self.hud.items()}
        Path(path).write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
        self.directory = Path(path).resolve().parent
