"""Check a mesh for straight-pull injection molding: draft, undercuts and a closed surface.

The model is a two-plate mold opened along one axis. Each face goes to the half its normal leans toward and
must slide out along that direction. The check names problems a molder's own review would raise; it never
replaces that review and never contacts a molder. Every rule returns check.py's shape
{rule, status, formula, values, fix}. The verdict is needs_changes if any rule fails, at_risk if none fails
and any warns, ready otherwise; a skip never changes it.
"""

from __future__ import annotations

import numpy as np

from ..errors import ConfigError
from . import geometry, orient, risk
from .mesh import Mesh

_r, _round, to_json = risk._r, risk._round, risk.to_json   # risk's rule shape, rounding and stable JSON

PULLS = ("x", "y", "z", "auto")
AXES = {"x": np.array([1.0, 0, 0]), "y": np.array([0, 1.0, 0]), "z": np.array([0, 0, 1.0])}
AUTO_ORDER = ("z", "x", "y")                 # Gantrel default, uncited: the last tie-break in rule 5
DRAFT_WARN_DEG = 1.0                         # Protolabs injection molding basics: 1 to 2 degrees to start
DRAFT_FAIL_DEG = 0.5                         # Gantrel default, uncited; Stratasys's floor for ribs is 0.25 to 0.5
DRAFT_DEPTH_MM = 0.5                         # Gantrel default, uncited: a face shallower along the pull is no wall
DRAFT_AREA_MM2 = 1.0                         # Gantrel default, uncited: low-draft area that counts as a problem
UNDERCUT_SAMPLES = 4096                      # Gantrel default, uncited: seeded, area-weighted sample points
MIN_HIT_MM = 1e-4                            # Gantrel default, uncited: a ray ignores hits closer than this
MAX_TRIANGLES = orient.THIN_MAX_TRIANGLES    # owned by orient.py: past this the ray test is too slow
OPEN = "the mesh is open, so inside and outside are unknown"
TOO_BIG = "too many triangles for the ray test; simplify the mesh"


def closed(m: Mesh) -> dict:
    wt = m.watertight()
    return _r("closed", "pass" if wt["watertight"] else "fail", "open edges + nonmanifold edges = 0",
              {"open_edges": wt["open_edges"], "nonmanifold_edges": wt["nonmanifold_edges"]},
              "" if wt["watertight"] else
              "Repair the mesh in the CAD program or a mesh repair tool: with holes in it inside and outside are "
              "unknown")


def _draft_deg(m: Mesh, axis: str) -> np.ndarray:
    return np.degrees(np.arcsin(np.clip(np.abs(m.normals @ AXES[axis]), 0.0, 1.0)))


def draft(m: Mesh, axis: str) -> dict:
    deg = _draft_deg(m, axis)
    along = m.tris @ AXES[axis]
    wall = np.ptp(along, axis=1) >= DRAFT_DEPTH_MM     # a face this deep along the pull is a wall
    fail_mm2 = float(m.areas[wall & (deg < DRAFT_FAIL_DEG)].sum())
    warn_mm2 = float(m.areas[wall & (deg < DRAFT_WARN_DEG)].sum())
    st = "fail" if fail_mm2 > DRAFT_AREA_MM2 else "warn" if warn_mm2 > DRAFT_AREA_MM2 else "pass"
    return _r("draft", st,
              f"area of faces at least {DRAFT_DEPTH_MM:g} mm deep along the pull with draft under "
              f"{DRAFT_FAIL_DEG:g} degrees (fail) or {DRAFT_WARN_DEG:g} (warn) <= {DRAFT_AREA_MM2:g} mm2",
              {"min_draft_deg": float(deg[wall].min()) if wall.any() else None, "area_under_fail_mm2": fail_mm2,
               "area_under_warn_mm2": warn_mm2, "pull": axis},
              "" if st == "pass" else
              "Tilt the walls that run along the pull at least 1 degree (3 to 5 on textured faces) so the part "
              "slides off the mold")


def undercut(m: Mesh, axis: str, is_closed: bool) -> dict:
    formula = ("no sample ray, cast from a face along the pull on the side its normal leans to, hits the part; "
               "area_mm2 = hits / samples x the area sampled, an estimate")
    if not is_closed:
        return _r("undercut", "skip", formula, {"reason": OPEN})
    if len(m.tris) > MAX_TRIANGLES:
        return _r("undercut", "skip", formula, {"reason": TOO_BIG})
    pull = AXES[axis]
    ok = np.flatnonzero(_draft_deg(m, axis) >= DRAFT_FAIL_DEG)
    a = m.areas[ok]
    total = float(a.sum())
    if total <= 0:
        return _r("undercut", "pass", formula, {"area_mm2": 0.0, "samples": 0, "hits": 0, "at": []})
    rng = np.random.default_rng(orient.SEED)    # the same sampling as orient.thinnest_wall
    pick = ok[rng.choice(len(a), size=UNDERCUT_SAMPLES, p=a / total)]
    r1, r2 = rng.random(UNDERCUT_SAMPLES), rng.random(UNDERCUT_SAMPLES)
    flip = r1 + r2 > 1
    r1[flip], r2[flip] = 1 - r1[flip], 1 - r2[flip]
    tri = m.tris[pick]
    pts = tri[:, 0] + r1[:, None] * (tri[:, 1] - tri[:, 0]) + r2[:, None] * (tri[:, 2] - tri[:, 0])
    dirs = np.sign(m.normals[pick] @ pull)[:, None] * pull[None, :]
    hit = np.isfinite(geometry.ray_distances(pts, dirs, m.tris, min_t=MIN_HIT_MM))
    hits = int(hit.sum())
    at = np.unique(np.round(pts[hit], 1), axis=0)[:5].tolist() if hits else []
    return _r("undercut", "fail" if hits else "pass", formula,
              {"area_mm2": round(hits / UNDERCUT_SAMPLES * total, 1), "samples": UNDERCUT_SAMPLES, "hits": hits,
               "at": at},
              "Open each spot in `at` to the parting line, or plan a side action or lifter in the mold, which the "
              "molder prices" if hits else "")


def verdict(rules: list[dict]) -> str:
    status = {r["status"] for r in rules}
    return "needs_changes" if "fail" in status else "at_risk" if "warn" in status else "ready"


def _rules(m: Mesh, axis: str, shut: dict) -> list[dict]:
    return [shut, draft(m, axis), undercut(m, axis, shut["status"] == "pass")]


def report(m: Mesh, pull: str = "z") -> dict:
    """Every rule, in order, and the verdict. The same mesh and pull give the same bytes from to_json."""
    if pull not in PULLS:
        raise ConfigError(f"unknown pull direction {pull!r}", f"Use one of {', '.join(PULLS)}")
    shut = closed(m)
    tried = {}
    if pull == "auto":
        runs = {axis: _rules(m, axis, shut) for axis in AUTO_ORDER}
        for axis, rules in runs.items():
            by = {r["rule"]: r for r in rules}
            tried[axis] = {"fails": sum(r["status"] == "fail" for r in rules),
                           "undercut_mm2": by["undercut"]["values"].get("area_mm2"),
                           "low_draft_mm2": by["draft"]["values"]["area_under_warn_mm2"]}
        axis = min(AUTO_ORDER, key=lambda k: (tried[k]["fails"], tried[k]["undercut_mm2"] or 0.0,
                                              tried[k]["low_draft_mm2"], AUTO_ORDER.index(k)))
        rules = runs[axis]
    else:
        axis, rules = pull, _rules(m, pull, shut)
    out = {"verdict": verdict(rules), "pull": axis, "rules": rules, "triangles": len(m.tris),
           "notes": ["A straight-pull, two-plate mold only: no parting-line search, gate, flow, texture or "
                     "slides. The molder's own review still decides."]}
    if tried:
        out["tried"] = tried
    return _round(out)
