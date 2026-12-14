"""Screen component keepouts against the generated open tray, in SolidCraft millimeters."""

from __future__ import annotations

import json
import math
import os
import stat
from pathlib import Path

from gantrel_parts.pcb import _child, _children, _flt, _fp_ref_and_value

from .project import MAX_TEXT_BYTES

CONTACT_MM = 1e-6
MAX_BOSS_GAPS = 100_000


def _unique(pairs):
    data = {}
    for name, value in pairs:
        if name in data:
            raise ValueError(f"duplicate envelope key: {name}")
        data[name] = value
    return data


def _vector(ref, values, length):
    if not isinstance(values, list) or len(values) != length or any(
        type(v) not in (int, float) or not -10000 <= v <= 10000 for v in values
    ):
        raise ValueError(f"{ref}: expected {length} finite mm values within +/-10000")
    return values


def _placements(pcb):
    placements = {}
    for fp in _children(pcb, "footprint") + _children(pcb, "module"):
        ref, _ = _fp_ref_and_value(fp)
        if any(len(_children(fp, key)) != 1 for key in ("at", "layer")):
            raise ValueError(f"{ref}: expected one position and one layer")
        at, layer = _child(fp, "at"), _child(fp, "layer")
        if not ref.strip() or ref in placements or "?" in ref:
            raise ValueError(f"missing, unannotated or duplicate PCB reference: {ref!r}")
        if not at or len(at) not in (3, 4) or layer not in (["layer", "F.Cu"], ["layer", "B.Cu"]):
            raise ValueError(f"{ref}: expected at and F.Cu or B.Cu")
        x, y, angle = [_flt(v) for v in at[1:]] + ([0.0] if len(at) == 3 else [])
        _vector(ref, [x, y, angle], 3)
        placements[ref] = (x, y, angle, layer[1])
    return placements


def _box(ref, item, placement, origin, board_z):
    if not isinstance(item, dict) or set(item) != {"size_mm", "offset_mm", "source"}:
        raise ValueError(f"{ref}: supply size_mm, offset_mm and source")
    if not isinstance(item["source"], str) or not item["source"].strip():
        raise ValueError(f"{ref}: missing dimension source")
    w, d, h = _vector(ref, item["size_mm"], 3)
    if min(w, d, h) <= 0:
        raise ValueError(f"{ref}: dimensions must be positive")
    dx, dy = _vector(ref, item["offset_mm"], 2)
    x, y, angle, side = placement
    bottom = side == "B.Cu"
    if bottom:
        dy = -dy
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    cx = origin[0] + x + c * dx - s * dy
    cy = origin[1] - y + s * dx + c * dy
    rx = (abs(c) * w + abs(s) * d) / 2
    ry = (abs(s) * w + abs(c) * d) / 2
    z = board_z[0] - h if bottom else board_z[1]
    return [cx - rx, cy - ry, z], [cx + rx, cy + ry, z + h]


def _boss_gap(lo, hi, boss):
    # Signed distance from cylinder axis to rectangle, less the outside radius.
    dx, dy = (max(lo[i] - boss[k], boss[k] - hi[i]) for i, k in enumerate(("x_mm", "y_mm")))
    return math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - boss["boss_od_mm"] / 2


def check_fit(
    pcb: list, datum: tuple[float, float], summary: dict, boss_names: list[str], path: Path, gap: float, wall: float, standoff: float
) -> dict:
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("envelope input must be a regular file")
        raw = stream.read(MAX_TEXT_BYTES + 1)
    if len(raw) > MAX_TEXT_BYTES:
        raise ValueError("envelope input exceeds 1 MiB")
    specs = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(specs, dict):
        raise ValueError("envelopes must be an object keyed by PCB reference")
    placements = _placements(pcb)
    thickness = _child(_child(pcb, "general") or [], "thickness")
    if not thickness or len(thickness) != 2 or summary["board_mm"][2] <= 0:
        raise ValueError("explicit board thickness required for fit")
    inset = wall + gap
    origin = (inset - datum[0], inset + datum[1])
    wall = round(wall, 3)
    bx, by, _ = summary["board_mm"]
    t = float(thickness[1])
    width, depth, rim = summary["outer_mm"]
    z = wall + round(standoff, 3)
    missing = sorted(placements.keys() - specs.keys())
    unknown = sorted(specs.keys() - placements.keys())
    bottom_count = sum(p[3] == "B.Cu" for p in placements.values())
    if bottom_count * len(boss_names) > MAX_BOSS_GAPS:
        raise ValueError(f"fit report would exceed {MAX_BOSS_GAPS} underside boss gaps")
    parts = []
    for ref, placement in placements.items():
        if ref not in specs:
            continue
        lo, hi = _box(ref, specs[ref], placement, origin, (z, z + t))
        margins = {"left": lo[0] - wall, "right": width - wall - hi[0],
                   "front": lo[1] - wall, "back": depth - wall - hi[1],
                   "floor": lo[2] - wall, "rim": rim - hi[2]}
        if placement[3] == "B.Cu":
            for name, boss in zip(boss_names, summary["bosses"], strict=True):
                margins[name.lower()] = _boss_gap(lo, hi, boss)
        # Include roundoff at contact, even after a translation from a large board datum.
        margins = {name: round(value, 10) for name, value in margins.items()}
        parts.append({"ref": ref, "side": placement[3], "source": specs[ref]["source"],
                      "min_mm": lo, "max_mm": hi, "gaps_mm": margins,
                      "conflicts": [key for key, value in margins.items() if value <= CONTACT_MM]})
    return {
        "schema": "gantrel.fit.v1",
        "ok": not (missing or unknown or any(p["conflicts"] for p in parts)),
        "board": {"min_mm": [inset, inset, z], "max_mm": [inset + bx, inset + by, z + t]},
        "wall_mm": wall, "missing": missing, "unknown": unknown, "parts": parts,
    }
