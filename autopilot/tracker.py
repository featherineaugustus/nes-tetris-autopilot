from __future__ import annotations

from .nes_rules import rotations


def infer_pose(cells: list[tuple[int, int]]) -> tuple[str, int, int, int] | None:
    if len(cells) != 4:
        return None
    minr, minc = min(r for r, _ in cells), min(c for _, c in cells)
    observed = {(c-minc, r-minr) for r, c in cells}
    for name in "IOTSZJL":
        for rotation, shape in enumerate(rotations(name)):
            sx, sy = min(x for x, _ in shape), min(y for _, y in shape)
            if {(x-sx, y-sy) for x, y in shape} == observed:
                return name, rotation, minc - sx, minr - sy
    return None


def infer_piece(cells: list[tuple[int, int]]) -> str | None:
    pose = infer_pose(cells)
    return pose[0] if pose else None
