"""Check a mesh for straight-pull injection molding: draft, undercuts, walls and a closed surface.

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
PERM = {"x": [1, 2, 0], "y": [2, 0, 1], "z": [0, 1, 2]}   # coordinates reordered so the pull is the last one
AUTO_ORDER = ("z", "x", "y")                 # Gantrel default, uncited: pull auto's last tie-break
DRAFT_WARN_DEG = 1.0                         # Protolabs injection molding basics: 1 to 2 degrees to start
DRAFT_FAIL_DEG = 0.5                         # Gantrel default, uncited; Stratasys's floor for ribs is 0.25 to 0.5
DRAFT_DEPTH_MM = 0.5                         # Gantrel default, uncited: a shallower region is no wall
FLAT = float(np.sin(np.radians(0.05)))       # Gantrel default, uncited: |n . pull| under this runs flat along it
DRAFT_AREA_MM2 = 1.0                         # Gantrel default, uncited: low-draft area that counts as a problem
UNDERCUT_SAMPLES = 4096                      # Gantrel default, uncited: seeded, area-weighted sample points
MIN_HIT_MM = 1e-4                            # Gantrel default, uncited: a ray ignores hits closer than this
MAX_TRIANGLES = orient.THIN_MAX_TRIANGLES    # owned by orient.py: past this the ray test is too slow
WALL_SAMPLES = 2048                          # Gantrel default, uncited: points p whose thickness is measured
WALL_POINTS = 20_000                         # Gantrel default, uncited: surface points q that bound each ball
BALL_EPS = 1e-9                              # Gantrel default, uncited: q must lie this far behind p's face
WALL_MIN_MM = 1.016                          # Protolabs uniform wall thickness: walls 0.040 in and up
WALL_MAX_MM = 3.556                          # Protolabs uniform wall thickness: walls up to 0.140 in
THICK_RATIO = 2.5                            # Protolabs: a wall no less than 40 percent of the walls next to it
THICK_SHARE = 0.02                           # Gantrel default, uncited: share of wall samples that may be thick
RIB_DRAFT_DEG = 15.0                         # Gantrel default, uncited: a rib's face runs along the pull
RIB_RATIO = 0.6                              # Stratasys: ribs 50 to 60 percent of the wall; Moldflow: 60 percent
OPEN = "the mesh is open, so inside and outside are unknown"
TOO_BIG = "too many triangles for the ray test; simplify the mesh"
NO_WALL = "no wall samples to measure against"


def _flipped_edges(m: Mesh) -> int:
    """Edges walked the same way by both their faces: where some faces point inward and their neighbours out."""
    f = m.faces
    d = np.stack([f.ravel(), np.roll(f, -1, axis=1).ravel()], axis=1)
    _, counts = np.unique(d, axis=0, return_counts=True)
    return int((counts > 1).sum())


def _overlapping_shells(m: Mesh) -> int:
    """Closed shells, not cavities, whose first vertex lies inside another shell: a ray up from it crosses the
    other shells' faces an odd number of times. A cavity (negative volume) sits inside its outer shell on
    purpose, and a shell inside a cavity crosses both, an even count."""
    f = m.faces
    shell = risk._components(int(f.max()) + 1, f.ravel(), np.roll(f, 1, axis=1).ravel())[f[:, 0]]
    roots, inv = np.unique(shell, return_inverse=True)
    if len(roots) < 2:
        return 0
    t = m.tris
    vol = np.bincount(inv, weights=np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])) / 6.0)
    start = t.reshape(-1, 3)[np.unique(f.ravel(), return_index=True)[1][roots]]   # a shell's root is its least id
    n = 0
    for k in np.flatnonzero(vol > 0):
        z = geometry.vertical_hits(start[k:k + 1, :2], t[inv != k])[0]
        n += int((z > start[k, 2] + geometry.SAME_Z_MM).sum()) % 2
    return n


def closed(m: Mesh) -> dict:
    wt = m.watertight()
    flipped = _flipped_edges(m)
    shut = wt["watertight"] and flipped == 0 and m.volume > 0
    overlap = _overlapping_shells(m) if shut else 0
    ok = shut and not overlap
    return _r("closed", "pass" if ok else "fail",
              "open edges + nonmanifold edges + edges between faces wound opposite ways + shells inside another "
              "shell = 0, volume > 0",
              {"open_edges": wt["open_edges"], "nonmanifold_edges": wt["nonmanifold_edges"],
               "flipped_edges": flipped, "overlapping_shells": overlap, "volume_mm3": float(m.volume)},
              "" if ok else
              "Union the bodies in the CAD program so the part is one closed surface" if shut else
              "Repair the mesh in the CAD program or a mesh repair tool so it is closed and every face points out: "
              "otherwise inside and outside are unknown")


def _draft_deg(m: Mesh, axis: str) -> np.ndarray:
    return np.degrees(np.arcsin(np.clip(np.abs(m.normals @ AXES[axis]), 0.0, 1.0)))


def _regions(m: Mesh, axis: str, sel: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For the faces in `sel`, joined at shared corners: each face's region id and each region's depth along
    the pull, indexed by that id."""
    f = m.faces[sel]
    n = int(m.faces.max()) + 1
    root = risk._components(n, f.ravel(), np.roll(f, 1, axis=1).ravel())[f[:, 0]]
    corner = (m.tris[sel] @ AXES[axis]).ravel()        # each corner's place along the pull
    lo, hi = np.full(n, np.inf), np.full(n, -np.inf)
    np.minimum.at(lo, np.repeat(root, 3), corner)
    np.maximum.at(hi, np.repeat(root, 3), corner)
    return root, hi - lo


def _band(m: Mesh, axis: str, low: np.ndarray) -> np.ndarray:
    """Per face: a face of `low` that leans one way along the pull, in a region of `low` faces that also holds
    faces leaning the other way. That is where the mold halves meet on a curved surface (a sphere or a rounded
    case parted at its widest point), which needs no draft there."""
    out = np.zeros(len(low), bool)
    if not low.any():
        return out
    s = m.normals[low] @ AXES[axis]
    root, _ = _regions(m, axis, low)
    up, down = np.zeros(int(m.faces.max()) + 1, bool), np.zeros(int(m.faces.max()) + 1, bool)
    up[root[s > FLAT]] = True
    down[root[s < -FLAT]] = True
    out[np.flatnonzero(low)] = up[root] & down[root] & (np.abs(s) > FLAT)
    return out


def _walls(m: Mesh, axis: str, low: np.ndarray) -> np.ndarray:
    """Per face: in `low`, not in a parting band, and in a region of such faces at least DRAFT_DEPTH_MM deep
    along the pull. A region, not a face, so a finely meshed wall counts."""
    keep = low & ~_band(m, axis, low)
    out = np.zeros(len(low), bool)
    if keep.any():
        root, depth = _regions(m, axis, keep)
        out[np.flatnonzero(keep)] = depth[root] >= DRAFT_DEPTH_MM
    return out


def draft(m: Mesh, axis: str) -> dict:
    deg = _draft_deg(m, axis)
    real = m.areas > 0                                 # a sliver with no area has no normal to judge
    warn_faces = _walls(m, axis, real & (deg < DRAFT_WARN_DEG))
    fail_faces = _walls(m, axis, real & (deg < DRAFT_FAIL_DEG))
    steep = real & (deg < 45) & ~_band(m, axis, real & (deg < DRAFT_WARN_DEG))
    fail_mm2 = float(m.areas[fail_faces].sum())
    warn_mm2 = float(m.areas[warn_faces].sum())
    st = "fail" if fail_mm2 > DRAFT_AREA_MM2 else "warn" if warn_mm2 > DRAFT_AREA_MM2 else "pass"
    return _r("draft", st,
              f"area of faces in regions at least {DRAFT_DEPTH_MM:g} mm deep along the pull, parting bands left "
              f"out, with draft under {DRAFT_FAIL_DEG:g} degrees (fail) or {DRAFT_WARN_DEG:g} (warn) "
              f"<= {DRAFT_AREA_MM2:g} mm2",
              {"min_draft_deg": float(deg[steep].min()) if steep.any() else None, "area_under_fail_mm2": fail_mm2,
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
    pick, pts = _sample(m, ok, UNDERCUT_SAMPLES, np.random.default_rng(orient.SEED))
    up = (m.normals[pick] @ pull) > 0
    # The rays run along an axis: turn it to z and use the bucketed vertical test, not a ray per triangle.
    perm = PERM[axis]
    cols = geometry.vertical_hits(pts[:, perm[:2]], m.tris[:, :, perm])
    z = pts[:, perm[2]]
    hit = np.array([(c > z[i] + MIN_HIT_MM).any() if up[i] else (c < z[i] - MIN_HIT_MM).any()
                    for i, c in enumerate(cols)], bool)
    hits = int(hit.sum())
    at = _spread(np.unique(np.round(pts[hit], 1), axis=0)) if hits else []
    return _r("undercut", "fail" if hits else "pass", formula,
              {"area_mm2": max(round(hits / UNDERCUT_SAMPLES * total, 1), 0.1) if hits else 0.0,
               "samples": UNDERCUT_SAMPLES, "hits": hits,
               "at": at},
              "Open each spot in `at` to the parting line, or plan a side action or lifter in the mold, which the "
              "molder prices" if hits else "")


def _sample(m: Mesh, ids: np.ndarray, n: int, rng) -> tuple[np.ndarray, np.ndarray]:
    """n area-weighted points on the faces `ids`, and each one's face: the same sampling as orient.thinnest_wall."""
    a = m.areas[ids]
    pick = ids[rng.choice(len(a), size=n, p=a / a.sum())]
    r1, r2 = rng.random(n), rng.random(n)
    flip = r1 + r2 > 1
    r1[flip], r2[flip] = 1 - r1[flip], 1 - r2[flip]
    tri = m.tris[pick]
    return pick, tri[:, 0] + r1[:, None] * (tri[:, 1] - tri[:, 0]) + r2[:, None] * (tri[:, 2] - tri[:, 0])


def _thickness(m: Mesh, p: np.ndarray, n: np.ndarray, q: np.ndarray, inward: np.ndarray) -> np.ndarray:
    """Per point p with outward normal n: the diameter of the largest ball inside the part touching p, bounded by
    the surface points q (r = min |q - p|^2 / (2 n . (p - q)) over q behind p's face), capped by the inward ray."""
    mid = (m.bbox[0] + m.bbox[1]) / 2                  # centered, so the expanded squares stay accurate
    p, q = p - mid, q - mid
    qq = np.einsum("ij,ij->i", q, q)
    r = np.empty(len(p))
    step = max(1, geometry.CHUNK // len(q))            # no temporary past CHUNK elements
    for s in range(0, len(p), step):
        pc, nc = p[s:s + step], n[s:s + step]
        dn = np.einsum("ij,ij->i", nc, pc)[:, None] - nc @ q.T                       # n . (p - q)
        d2 = np.maximum(np.einsum("ij,ij->i", pc, pc)[:, None] + qq[None, :] - 2 * (pc @ q.T), 0.0)
        behind = dn > BALL_EPS
        r[s:s + step] = np.where(behind, d2 / (2 * np.where(behind, dn, 1.0)), np.inf).min(axis=1)
    return np.minimum(2 * r, inward)


def walls(m: Mesh, axis: str, is_closed: bool) -> list[dict]:
    """The wall rules on one pull: `wall` (nominal thickness), `thick` (sections past THICK_RATIO x nominal) and
    `rib` (ribs against nominal). A sample is a rib when its face runs along the pull and the part lies on both
    sides of it; every other sample is wall."""
    forms = {"wall": f"median wall-sample thickness (ball inside the part touching the sample, capped by the inward "
                     f"ray) from {WALL_MIN_MM:g} to {WALL_MAX_MM:g} mm",
             "thick": f"share of wall samples thicker than {THICK_RATIO:g} x nominal <= {THICK_SHARE:g}",
             "rib": f"median rib thickness / nominal <= {RIB_RATIO:g}; a rib face has under {RIB_DRAFT_DEG:g} "
                    f"degrees of draft and the part on both sides"}
    why = OPEN if not is_closed else TOO_BIG if len(m.tris) > MAX_TRIANGLES else None
    if why:
        return [_r(k, "skip", f, {"reason": why}) for k, f in forms.items()]
    rng, every = np.random.default_rng(orient.SEED), np.flatnonzero(m.areas > 0)
    face, p = _sample(m, every, WALL_SAMPLES, rng)
    _, q = _sample(m, every, WALL_POINTS, rng)
    n = m.normals[face]
    inward = geometry.ray_distances(p, -n, m.tris, min_t=MIN_HIT_MM)
    t = _thickness(m, p, n, q, inward)
    rib = (_draft_deg(m, axis)[face] < RIB_DRAFT_DEG) & np.isfinite(inward)
    c = np.flatnonzero(rib)
    rib[c] = np.isfinite(geometry.ray_distances(p[c], n[c], m.tris, min_t=MIN_HIT_MM))      # part outside p
    c = np.flatnonzero(rib)
    far = p[c] - n[c] * inward[c, None]                                 # the far face, then on past it
    rib[c] = np.isfinite(geometry.ray_distances(far, -n[c], m.tris, min_t=MIN_HIT_MM))
    if rib.all():                                                       # no nominal wall to compare with
        return [_r(k, "skip", f, {"reason": NO_WALL}) for k, f in forms.items()]
    wt, rt = t[~rib], t[rib]
    nominal = float(np.median(wt))
    st = "pass" if WALL_MIN_MM <= nominal <= WALL_MAX_MM else "warn"
    out = [_r("wall", st, forms["wall"], {"nominal_mm": nominal, "samples": len(wt)},
              "" if st == "pass" else f"Bring the main wall to {WALL_MIN_MM:g} to {WALL_MAX_MM:g} mm (0.040 to 0.140 "
              "in): thinner may not fill, thicker shrinks more and cools slowly")]
    big = wt > THICK_RATIO * nominal
    share = float(big.mean())
    st = "warn" if share > THICK_SHARE else "pass"
    at = _spread(np.unique(np.round(p[~rib][big], 1), axis=0)) if big.any() else []
    out.append(_r("thick", st, forms["thick"], {"share": share, "thickest_mm": float(wt.max()), "at": at},
                  "" if st == "pass" else
                  "Core out the thick section to the nominal wall: it shrinks more and leaves sink marks or voids"))
    if not len(rt):
        return out + [_r("rib", "pass", forms["rib"], {"ratio": None, "ribs": 0, "note": "no ribs found"})]
    ratio = float(np.median(rt)) / nominal
    st = "warn" if ratio > RIB_RATIO else "pass"
    return out + [_r("rib", st, forms["rib"], {"ratio": ratio, "ribs": len(rt)},
                     "" if st == "pass" else
                     "Thin each rib to about half the wall it joins, or move it so the face opposite can show a "
                     "sink mark")]


def _spread(pts: np.ndarray, n: int = 5) -> list:
    """Up to n of the sorted points, each the farthest from those already kept, so separate undercuts all show."""
    keep = [0]
    gap = np.linalg.norm(pts - pts[0], axis=1)
    while len(keep) < min(n, len(pts)):
        keep.append(int(np.argmax(gap)))
        gap = np.minimum(gap, np.linalg.norm(pts - pts[keep[-1]], axis=1))
    return pts[sorted(keep)].tolist()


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
    rules = rules + walls(m, axis, shut["status"] == "pass")     # after the pick: walls never choose the pull
    out = {"verdict": verdict(rules), "pull": axis, "rules": rules, "triangles": len(m.tris),
           "notes": ["A straight-pull, two-plate mold only: no parting-line search, gate, flow, texture or "
                     "slides. The molder's own review still decides."]}
    if tried:
        out["tried"] = tried
    return _round(out)
