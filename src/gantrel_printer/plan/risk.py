"""Predict whether a part will fail to print, and why, from the mesh alone.

One mesh in one orientation (with supports off and --orient best, chosen from the planner's first five)
on one printer with one filament. Nothing is sliced, no printer is contacted
and the network is never used. Every rule returns check.py's shape {rule, status, formula, values, fix}.
The verdict is will_fail if any rule fails, at_risk if none fails and any warns, should_print otherwise; a
skip never changes it. Supports are a setting: rules that supports cure (floating body, islands, overhang,
bridge) fail only with supports off; with them auto or on (the same here: both put supports wherever they are
needed) those rules pass with what supports cost and a note, listed in notes. Bed contact, tipping and warp are
judged per body that touches the bed, and a brim adds a ring around each contact patch and widens the base.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass

import numpy as np

from .. import materials
from ..errors import ConfigError
from ..slicing import PrinterProfile
from . import check as checks, estimate as est, optimize, orient
from .mesh import Mesh, corner_z, fits_planner

SUPPORTS = ("off", "auto", "on")
ORIENTS = ("best", "asis")
DEFAULT_PRINTER = "generic-marlin-220"
OVERHANG_FAIL_DEG = 60.0                     # Gantrel default, uncited; tuned in slice 2
BRIDGE_WARN_MM = checks.BRIDGE_WARN_MM       # owned by check.py, so the two agree
BRIDGE_FAIL_MM = 50.0                        # Gantrel default, uncited; tuned in slice 2
CONTACT_FAIL_MM2 = 10.0                      # Gantrel default, uncited; tuned in slice 2
CONTACT_WARN_MM2 = 50.0                      # Gantrel default, uncited; tuned in slice 2
TIP_WARN_ASPECT = optimize.BRIM_ASPECT       # owned by optimize.py, whose brim heuristic it matches
TIP_FAIL_ASPECT = 8.0                        # Gantrel default, uncited; tuned in slice 2
THIN_FAIL_NOZZLE = 0.5                       # Gantrel default, uncited; tuned in slice 2
WARP_WARN_MM = 50.0                          # Gantrel default, uncited; tuned in slice 2
WARP_FAIL_MM = 100.0                         # Gantrel default, uncited; tuned in slice 2
JUDGE_TOP = 5                                # supports off, --orient best: the planner's first five are judged
JUDGE_MAX_TRIANGLES = orient.SCORE_FULL_MAX  # past this only the first: five cost too long on the CI runner
LOWER_MM = 1e-4                              # a vertex this much below all its neighbours is a local minimum
UNREACHED = ("Supports are on, but Gantrel's support estimate puts none here (its faces are within the "
             "material's overhang angle): check in the slicer's preview that supports reach it")
SCAR = ("Supports hold it up, and leave a rough scar on about {:.0f} mm2 where they touch: turn the part to "
        "need fewer, or plan to sand those faces")


@dataclass
class Part:
    mesh: Mesh                 # as loaded
    cand: orient.Candidate     # the orientation measured
    placed: Mesh               # the part as it sits on the bed
    printer: PrinterProfile
    fil: materials.Filament
    settings: dict             # optimize.settings_for: first layer and line width
    supports: str
    brim_mm: float
    bases: list[dict]          # _bases: each body that touches the bed
    bridges: list[tuple[dict, list[int]]]  # orient.bridge_regions of the placed part: each bridge and its facets

    @property
    def held(self) -> bool:
        return self.supports != "off"


def _r(rule, status, formula, values, fix=""):
    return {"rule": rule, "status": status, "formula": formula, "values": values, "fix": fix}


def _cured(p: Part, rule: str, formula: str, values: dict, needed: bool, fail: bool, fix: str) -> dict:
    """A rule supports cure: fail (or warn) with supports off; with them on, pass with what they cost."""
    values = values | {"supports": p.supports}
    if not needed:
        return _r(rule, "pass", formula, values)
    if p.held and p.cand.support_volume_mm3 <= 0:
        return _r(rule, "warn", formula, values | {"support_volume_mm3": 0.0}, UNREACHED)
    if p.held:
        values |= {"support_volume_mm3": p.cand.support_volume_mm3, "support_contact_mm2": p.cand.support_contact_mm2}
        return _r(rule, "pass", formula, values, SCAR.format(p.cand.support_contact_mm2))
    return _r(rule, "fail" if fail else "warn", formula, values, fix)


def closed(p: Part) -> dict:
    wt = p.mesh.watertight()
    edges = {"open_edges": wt["open_edges"], "nonmanifold_edges": wt["nonmanifold_edges"]}
    if p.mesh.flipped_edges:
        return _r("closed", "fail", "open edges + nonmanifold edges + flipped edges = 0",
                  edges | {"flipped_edges": p.mesh.flipped_edges},
                  "Repair the mesh in the CAD program so it is closed and neighboring faces agree on the outside")
    return _r("closed", "pass" if wt["watertight"] else "fail", "open edges + nonmanifold edges = 0",
              edges, "" if wt["watertight"] else
              "Repair the mesh in the CAD program or a mesh repair tool: with holes in it the slicer guesses "
              "which side is inside")


def fits(p: Part) -> dict:
    c = p.cand
    return _r("fits", "pass" if c.fits else "fail", "footprint <= bed (either way round), height <= max",
              {"size_mm": [*c.footprint_mm, c.height_mm], "bed_mm": list(p.printer.bed),
               "max_height_mm": p.printer.height},
              "" if c.fits else "Scale the part down, split it, or use a bigger printer")


def _components(n: int, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Per vertex of n, the smallest vertex id it connects to through the edges a[i]-b[i]: hook each root to
    its smallest neighbour's root, then jump pointers until every vertex points at its root, until no edge
    joins two roots."""
    parent = np.arange(n)
    while True:
        pa, pb = parent[a], parent[b]
        if (pa == pb).all():
            return parent
        np.minimum.at(parent, np.maximum(pa, pb), np.minimum(pa, pb))
        while True:
            nxt = parent[parent]
            if (nxt == parent).all():
                break
            parent = nxt


def floating_body(p: Part) -> dict:
    t, flh = p.placed.tris, float(p.settings["first_layer_height_mm"])
    f = p.placed.faces
    parent = _components(int(f.max()) + 1, f.ravel(), np.roll(f, 1, axis=1).ravel())
    _, comp = np.unique(parent[f[:, 0]], return_inverse=True)
    vol = np.bincount(comp, weights=np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])) / 6.0)
    low = np.full(len(vol), np.inf)
    np.minimum.at(low, comp, corner_z(t))
    low = low[vol > 0]                        # a shell with negative volume is a cavity's wall, not a body
    up = low[low > flh]
    return _cured(p, "floating_body", "every body's lowest point <= first layer height, or supports on",
                  {"bodies": int(len(low)), "floating": int(len(up)), "first_layer_mm": flh,
                   "lowest_floating_z_mm": float(up.min()) if len(up) else None},
                  len(up) > 0, True,
                  "A separate body starts in mid-air and falls: join it to the part, lay it on the bed, or turn "
                  "supports on")


def islands(p: Part) -> dict:
    m, flh = p.placed, float(p.settings["first_layer_height_mm"])
    f = m.faces
    z = np.empty(int(f.max()) + 1)
    z[f.ravel()] = m.tris[:, :, 2].ravel()
    a, b = m.edges[0].T
    # A plateau: vertices joined by level edges, so a hanging ridge or flat bottom counts as one low point.
    level = np.abs(z[a] - z[b]) <= LOWER_MM
    _, pl = np.unique(_components(len(z), a[level], b[level]), return_inverse=True)
    zp = np.full(pl.max() + 1, np.inf)
    np.minimum.at(zp, pl, z)
    out = pl[a] != pl[b]
    below = np.full(len(zp), np.inf)
    np.minimum.at(below, pl[a[out]], z[b[out]])
    np.minimum.at(below, pl[b[out]], z[a[out]])
    low = (zp > flh) & (zp < below - LOWER_MM)
    isl = low & (_slice_above(m, z, pl, zp, low) < 0)
    return _cured(p, "islands", "no vertex or level plateau above the first layer lower than all its neighbours "
                                "with solid just above it, or supports on",
                  {"count": int(isl.sum()), "lowest_z_mm": float(zp[isl].min()) if isl.any() else None,
                   "first_layer_mm": flh},
                  bool(isl.any()), True,
                  "A point hangs lower than everything around it, so its first layer prints on air: turn supports "
                  "on, turn the part, or add a cone under it")


def _slice_above(m: Mesh, z: np.ndarray, pl: np.ndarray, zp: np.ndarray, low: np.ndarray) -> np.ndarray:
    """Per plateau marked low, the sign of the area of the horizontal slice just above it: negative where the
    slice is solid (a part starts there), positive where it is a cavity's floor, 0 if no facet decides.

    A facet lying in the plateau adds its own signed xy area; a facet with one edge in it adds a strip that grows
    with the height above, area x n_z / the rise of its third corner; a facet with one corner in it adds a fan
    that grows with the square, area x n_z / the product of its other corners' rises. The first of the three
    sums that is not zero decides, so neither the tilt nor the length of the facets can hide a point that starts
    in mid-air."""
    f = m.faces
    pf = pl[f]
    sel = low[pf].any(axis=1)
    f, pf = f[sel], pf[sel]
    w = (m.areas * m.normals[:, 2])[sel]
    same = pf[:, :, None] == pf[:, None, :]           # corners i and j on one plateau
    rise = z[f][:, None, :] - zp[pf][:, :, None]      # corner j's height above corner i's plateau
    k = same.sum(axis=2)
    with np.errstate(divide="ignore", invalid="ignore"):
        term = (w[:, None] / np.where(same, 1.0, rise).prod(axis=2) / k).ravel()
    keep = low[pf].ravel()                            # a low plateau's other corners are all above it
    key = (pf * 3 + 3 - k).ravel()[keep]              # order 0, 1 or 2 per plateau
    total = np.bincount(key, weights=term[keep], minlength=3 * len(zp)).reshape(-1, 3)
    scale = np.bincount(key, weights=np.abs(term[keep]), minlength=3 * len(zp)).reshape(-1, 3)
    decided = np.abs(total) > 1e-9 * scale
    first = total[np.arange(len(zp)), decided.argmax(axis=1)]
    return np.where(decided.any(axis=1), np.sign(first), 0.0)


def overhang(p: Part) -> dict:
    m = p.placed
    nz, off_bed = m.normals[:, 2], corner_z(m.tris, np.maximum) > orient.BED_CONTACT_MM
    bridged = np.zeros(len(nz), bool)       # a ceiling held at both ends is the bridge rule's to judge
    bridged[np.array([i for _, facets in p.bridges for i in facets], np.intp)] = True
    off_bed &= ~bridged
    fail_deg = max(OVERHANG_FAIL_DEG, p.fil.max_overhang_deg)
    proj = m.areas * -nz
    steep = off_bed & (nz < -math.sin(math.radians(fail_deg)))
    droop = off_bed & (nz < -math.sin(math.radians(p.fil.max_overhang_deg))) & ~steep
    steep_mm2, droop_mm2 = float(proj[steep].sum()), float(proj[droop].sum())
    return _cured(p, "overhang", f"no area past {fail_deg:g} degrees from vertical (fail) or past the "
                                 f"material's {p.fil.max_overhang_deg:g} (warn), or supports on",
                  {"max_overhang_deg": p.fil.max_overhang_deg, "fail_deg": fail_deg,
                   "droop_mm2": droop_mm2, "steep_mm2": steep_mm2,
                   "bridged_mm2": float((m.areas * -nz)[bridged].sum())},
                  steep_mm2 + droop_mm2 > 0, steep_mm2 > 0,
                  "Faces hang past what the material bridges in open air: turn supports on, or turn the part so "
                  "they face up or sideways" if steep_mm2 else
                  f"Faces between {p.fil.max_overhang_deg:g} and {fail_deg:g} degrees will droop and look rough: "
                  "turn supports on or turn the part")


def bridge(p: Part) -> dict:
    worst = max((b["span_mm"] for b, _ in p.bridges), default=0.0)
    return _cured(p, "bridge", f"longest bridge <= {BRIDGE_WARN_MM:g} mm (warn) and <= {BRIDGE_FAIL_MM:g} mm "
                               "(fail) without supports",
                  {"longest_bridge_mm": worst, "warn_mm": BRIDGE_WARN_MM, "fail_mm": BRIDGE_FAIL_MM},
                  worst > BRIDGE_WARN_MM, worst > BRIDGE_FAIL_MM,
                  "A long bridge sags or falls: turn supports on, turn the part, or add a pillar under the middle")


def bed_contact(p: Part) -> dict:
    worst = min(p.bases, key=lambda b: b["contact_mm2"] + b["brim_mm2"], default=None)
    area, brim = (worst["contact_mm2"], worst["brim_mm2"]) if worst else (0.0, 0.0)
    total = area + brim
    st = "fail" if total < CONTACT_FAIL_MM2 else "warn" if total < CONTACT_WARN_MM2 else "pass"
    return _r("bed_contact", st, f"each body's bed contact + brim around each contact patch >= {CONTACT_FAIL_MM2:g} "
                                 f"mm2 (fail), >= {CONTACT_WARN_MM2:g} mm2 (warn)",
              {"contact_mm2": area, "brim_mm2": brim, "total_mm2": total, "bodies_on_bed": len(p.bases)},
              "" if st == "pass" else
              "Too little of the part touches the bed to hold it: turn it onto a flat face, add a brim, or add a "
              "flat base")


def tip_over(p: Part) -> dict:
    formula = (f"each body's height / (narrower side of its bed contact + 2 x brim) <= {TIP_WARN_ASPECT:g} (warn), "
               f"<= {TIP_FAIL_ASPECT:g} (fail)")
    if not p.bases:
        return _r("tip_over", "skip", formula, {"reason": "nothing touches the bed, so there is no base to tip "
                                                          "over; see bed_contact"})
    aspect, b = max(((b["height_mm"] / max(min(b["width_mm"], b["depth_mm"]) + 2 * p.brim_mm, 1e-9), b)
                     for b in p.bases), key=lambda x: x[0])
    st = "fail" if aspect > TIP_FAIL_ASPECT else "warn" if aspect > TIP_WARN_ASPECT else "pass"
    return _r("tip_over", st, formula,
              {"height_mm": b["height_mm"], "base_mm": min(b["width_mm"], b["depth_mm"]) + 2 * p.brim_mm,
               "brim_mm": p.brim_mm, "aspect": aspect},
              "" if st == "pass" else
              "Tall and narrow on the bed, so the nozzle can knock it over: lay it down, add a brim, or add a "
              "wider base")


def thin_wall(p: Part) -> dict:
    thin = orient.thinnest_wall(p.placed)
    n, lw = p.printer.nozzle, float(p.settings["line_width_mm"])
    formula = (f"thinnest wall >= {THIN_FAIL_NOZZLE:g} x nozzle (fail), "
               f">= {checks.THIN_WALL_LINES:g} x line width (warn)")
    if thin is None:
        tris = len(p.placed.tris)
        why = (f"the part has {tris} triangles, over the {orient.THIN_MAX_TRIANGLES} the wall test takes"
               if tris > orient.THIN_MAX_TRIANGLES else "no wall found by the inward rays")
        return _r("thin_wall", "skip", formula, {"reason": why})
    st = "fail" if thin < THIN_FAIL_NOZZLE * n else "warn" if thin < checks.THIN_WALL_LINES * lw else "pass"
    return _r("thin_wall", st, formula, {"thinnest_wall_mm": thin, "nozzle_mm": n, "line_width_mm": lw},
              "" if st == "pass" else
              "Walls thinner than half the nozzle do not extrude at all: thicken them to at least one line width "
              "or use a smaller nozzle" if st == "fail" else
              "Some walls are thinner than one line and may vanish when sliced: thicken them or use a smaller nozzle")


def warp(p: Part) -> dict:
    formula = ("longest bed contact diagonal of any body, for materials that need an enclosure; an enclosure "
               "lowers the severity one step")
    if not p.bases:
        return _r("warp", "skip", formula, {"reason": "nothing touches the bed; see bed_contact"})
    diag = max(math.hypot(b["width_mm"], b["depth_mm"]) for b in p.bases)
    values = {"needs_enclosure": p.fil.needs_enclosure, "enclosed": p.printer.enclosed, "contact_diagonal_mm": diag,
              "warn_mm": WARP_WARN_MM, "fail_mm": WARP_FAIL_MM, "shrinkage_pct": None}
    level = 0
    if p.fil.needs_enclosure:
        level = (2 if diag > WARP_FAIL_MM else 1 if diag > WARP_WARN_MM else 0) - (1 if p.printer.enclosed else 0)
    st = ("pass", "warn", "fail")[max(level, 0)]
    return _r("warp", st, formula, values,
              "" if st == "pass" else
              f"{p.fil.name} shrinks as it cools and a long footprint lifts at the corners: split the part, " +
              ("keep the enclosure closed and warm" if p.printer.enclosed else
               "use an enclosed printer, or print it in PLA or PETG") +
              " (a brim helps hold corners down, but this check does not count it)")


def printer_material(p: Part) -> dict:
    subs = checks.machine_fit(p.printer, p.fil)
    bad = [s for s in subs if s["status"] != "pass"]
    st = "fail" if any(s["status"] == "fail" for s in bad) else "warn" if bad else "pass"
    return _r("printer_material", st, "check.py's printer and material rules at the material's coolest "
                                      "temperatures: hotend, bed, enclosure, hardened nozzle, direct drive",
              {"checks": {s["rule"]: s["status"] for s in subs}}, " ".join(s["fix"] for s in bad))


def small_layer(p: Part) -> dict:
    # The settings turn supports on wherever the orientation needs them; with supports off none print, so
    # the estimate gets settings that say so, and no support volume or contact.
    s = p.settings if p.held else p.settings | {"supports": "off", "support_interface_layers": 0}
    e = est.estimate(p.placed, s, p.printer, p.fil, p.cand.support_volume_mm3 if p.held else 0.0,
                     p.cand.support_contact_mm2 if p.held else 0.0)
    return checks.min_layer_time(p.fil, e) | {"rule": "small_layer"}


RULES = (closed, fits, printer_material, floating_body, islands, overhang, bridge, bed_contact, tip_over, thin_wall,
         warp, small_layer)


def verdict(rules: list[dict]) -> str:
    status = {r["status"] for r in rules}
    return "will_fail" if "fail" in status else "at_risk" if "warn" in status else "should_print"


def _round(v):
    if isinstance(v, dict):
        return {k: _round(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_round(x) for x in v]
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, float):
        return round(v, 2) + 0.0 if math.isfinite(v) else None
    return v


def _rect(pts: np.ndarray) -> tuple[float, float]:
    """(narrow side, long side) of the narrowest rectangle around 2D points: the convex hull turned to each of
    its edges in turn (rotating calipers). Unlike an x-by-y box it does not change when the part turns about z."""
    p = np.unique(np.round(pts, 6), axis=0)
    keep = np.ones(len(p), bool)
    for a, b in ((0, 1), (1, 0)):   # a hull vertex is the top or bottom of its column and the end of its row
        o = np.lexsort((p[:, b], p[:, a]))
        s = p[o, a]
        edge = np.r_[True, s[1:] != s[:-1]] | np.r_[s[1:] != s[:-1], True]
        mask = np.zeros(len(p), bool)
        mask[o[edge]] = True
        keep &= mask
    q = sorted(map(tuple, p[keep]))

    def half(points):
        h = []
        for c in points:
            while len(h) >= 2 and ((h[-1][0] - h[-2][0]) * (c[1] - h[-2][1])
                                   - (h[-1][1] - h[-2][1]) * (c[0] - h[-2][0])) <= 0:
                h.pop()
            h.append(c)
        return h[:-1]
    hull = np.array(half(q) + half(q[::-1]) if len(q) > 2 else q, float).reshape(-1, 2)
    e = np.roll(hull, -1, axis=0) - hull
    n = np.hypot(e[:, 0], e[:, 1])
    if not (n > 0).any():
        return 0.0, 0.0
    u = e[n > 0] / n[n > 0, None]
    along, across = hull @ u.T, hull @ np.column_stack([-u[:, 1], u[:, 0]]).T
    w, d = np.ptp(across, axis=0), np.ptp(along, axis=0)
    i = int(np.argmin(w))
    return float(min(w[i], d[i])), float(max(w[i], d[i]))


def _bases(placed: Mesh, brim_mm: float) -> list[dict]:
    """Each body that touches the bed, in a fixed order: its contact area, the brim ring around each of its
    contact patches, its contact's narrowest rectangle (_rect: width is the narrow side) and its height."""
    t, f, nz = placed.tris, placed.faces, placed.normals[:, 2]
    top = corner_z(t, np.maximum)
    on = (top <= orient.BED_CONTACT_MM) & (nz < orient.BED_NORMAL_Z)
    if not on.any():
        return []
    n = int(f.max()) + 1
    body = _components(n, f.ravel(), np.roll(f, 1, axis=1).ravel())[f[:, 0]]
    fo = f[on]
    patch = _components(n, fo.ravel(), np.roll(fo, 1, axis=1).ravel())[fo[:, 0]]
    xy = t[on][:, :, :2]

    def size(g, count):
        o = np.argsort(g, kind="stable")   # one sort, then a slice per group: never one scan per group
        cuts = np.cumsum(np.bincount(g, minlength=count))[:-1]
        return np.array([_rect(c.reshape(-1, 2)) for c in np.split(xy[o], cuts)]).reshape(-1, 2)

    keys, bg = np.unique(body[on], return_inverse=True)
    _, first, pg = np.unique(patch, return_index=True, return_inverse=True)
    ps = size(pg, len(first))
    ring = (ps[:, 0] + 2 * brim_mm) * (ps[:, 1] + 2 * brim_mm) - ps[:, 0] * ps[:, 1]
    brim = np.bincount(bg[first], weights=ring, minlength=len(keys))
    bs = size(bg, len(keys))
    area = np.bincount(bg, weights=placed.areas[on], minlength=len(keys))
    idx = np.minimum(np.searchsorted(keys, body), len(keys) - 1)
    mine = keys[idx] == body
    height = np.zeros(len(keys))
    np.maximum.at(height, idx[mine], top[mine])
    return [{"contact_mm2": float(area[i]), "brim_mm2": float(brim[i]), "width_mm": float(bs[i, 0]),
             "depth_mm": float(bs[i, 1]), "height_mm": float(height[i])} for i in range(len(keys))]


def options(printer: PrinterProfile, material: str, supports: str = "auto", brim_mm: float = 0.0,
            orient_mode: str = "best") -> materials.Filament:
    """The filament, once every option is known good; ConfigError naming the first bad one. Callers run this
    before they read the mesh, so a bad option is not reported after a long load."""
    if supports not in SUPPORTS:
        raise ConfigError(f"unknown supports setting {supports!r}", f"Use one of {', '.join(SUPPORTS)}")
    if orient_mode not in ORIENTS:
        raise ConfigError(f"unknown orientation {orient_mode!r}", f"Use one of {', '.join(ORIENTS)}")
    if not (math.isfinite(brim_mm) and 0 <= brim_mm <= max(printer.bed)):
        raise ConfigError(f"a brim of {brim_mm} mm is not possible on the {printer.label}",
                          f"Give a brim width from 0 to {max(printer.bed):g} mm")
    if printer.resin:
        raise ConfigError(f"Gantrel does not predict resin prints like the {printer.label}",
                          "Check it in CHITUBOX or VOXELDANCE TANGO")
    return materials.get(material)


def _judge(m: Mesh, cand: orient.Candidate, printer: PrinterProfile, fil: materials.Filament, supports: str,
           brim_mm: float) -> list[dict]:
    """Every rule on the part laid as cand lays it."""
    placed = cand.mesh
    p = Part(m, cand, placed, printer, fil, optimize.settings_for("quality", printer, fil, placed, cand, turned=placed),
             supports, brim_mm, _bases(placed, brim_mm), orient.bridge_regions(placed))
    return [rule(p) for rule in RULES]


def _counts(rules: list[dict]) -> tuple[int, int]:
    return (sum(r["status"] == "fail" for r in rules), sum(r["status"] == "warn" for r in rules))


def report(m: Mesh, printer: PrinterProfile, material: str, supports: str = "auto", brim_mm: float = 0.0,
           orient_mode: str = "best") -> dict:
    """Every rule, in order, and the verdict. seconds is the run time, the one field that varies by run."""
    t0 = time.perf_counter()
    fil = options(printer, material, supports, brim_mm, orient_mode)
    fits_planner(m)
    if orient_mode == "best":
        # The planner ranks by what supports cost, which says nothing when supports are off. Then the rules
        # judge its first few that fit the bed, and the one with the fewest fails, then warns, wins; ties keep
        # the planner's order. One that does not fit is never traded for a fitting one's overhang.
        ranked = orient.rank(m, printer, fil, "quality")
        judge = supports == "off" and len(m.tris) <= JUDGE_MAX_TRIANGLES
        tries = ([c for c in ranked[:JUDGE_TOP] if c.fits] or ranked[:1]) if judge else ranked[:1]
    else:
        tries = [orient.evaluate(m, np.array([0.0, 0.0, -1.0]), printer, fil)]
    cand, rules, judged = None, None, 0
    for c in tries:
        r = _judge(m, c, printer, fil, supports, float(brim_mm))
        judged += 1
        if rules is None or _counts(r) < _counts(rules):
            cand, rules = c, r
        if _counts(rules) == (0, 0):
            break
    s = cand.summary()
    return _round({
        "verdict": verdict(rules), "model": m.name, "printer": printer.key, "material": fil.name,
        "supports": supports, "brim_mm": float(brim_mm),
        "orientation": {"mode": orient_mode, "rotate_xyz_deg": s["rotate_xyz_deg"], "down_vector": s["down_vector"],
                        "z_rotation_deg": s["z_rotation_deg"], "judged": judged},
        "rules": rules, "fails": [r["rule"] for r in rules if r["status"] == "fail"],
        "warns": [r["rule"] for r in rules if r["status"] == "warn"],
        "notes": [r["rule"] for r in rules if r["status"] == "pass" and r["fix"]], "seconds": time.perf_counter() - t0,
    })


def to_json(rep: dict) -> str:
    return json.dumps(rep, indent=2, sort_keys=True, allow_nan=False)
