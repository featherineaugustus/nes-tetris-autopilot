from __future__ import annotations

import json
import math
from dataclasses import dataclass, fields
from pathlib import Path


@dataclass(frozen=True)
class BoardWeights:
    landing_height: float = 4.5
    eroded_cells: float = 3.4
    row_transitions: float = 3.2
    column_transitions: float = 9.3
    holes: float = 7.9
    wells: float = 3.4
    tetris: float = 30.0
    tuck: float = 2.0
    tetris_setup: float = 20.0
    burn_guard: float = 25.0

    @classmethod
    def load(cls, path: Path) -> BoardWeights:
        values = json.loads(path.read_text(encoding="utf-8"))
        expected = {field.name for field in fields(cls)}
        optional = {"tetris_setup", "burn_guard"}
        if (not isinstance(values, dict) or not expected - optional <= values.keys()
                or values.keys() - expected):
            raise ValueError(f"Invalid board weights in {path}")
        if any(type(v) not in (int, float) or not 0 <= v <= 250 or not math.isfinite(v)
               for v in values.values()):
            raise ValueError(f"Board weights in {path} must be finite numbers from 0 to 250")
        values.setdefault("tetris_setup", 0.0)  # Preserve earlier trained profiles.
        values.setdefault("burn_guard", 0.0)
        return cls(**values)


BASELINE = BoardWeights()
WEIGHTS_FILE = "level29.weights.json"
