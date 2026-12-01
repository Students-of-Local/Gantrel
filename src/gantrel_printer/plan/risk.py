"""Predict whether a part will fail to print, and why, from the mesh alone.

One mesh in one orientation on one printer with one filament. Nothing is sliced, no printer is contacted
and the network is never used. Every rule returns check.py's shape {rule, status, formula, values, fix}.
The verdict is will_fail if any rule fails, at_risk if none fails and any warns, should_print otherwise; a
skip never changes it. Supports are a setting: rules that supports cure (floating body, islands, overhang,
bridge) fail only with supports off. A brim counts as extra bed contact and widens the base against tipping.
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
BRIDGE_WARN_MM = checks.BRIDGE_WARN_MM       # Gantrel default, uncited; tuned in slice 2
BRIDGE_FAIL_MM = 50.0                        # Gantrel default, uncited; tuned in slice 2
CONTACT_FAIL_MM2 = 10.0                      # Gantrel default, uncited; tuned in slice 2
CONTACT_WARN_MM2 = 50.0                      # Gantrel default, uncited; tuned in slice 2
TIP_WARN_ASPECT = optimize.BRIM_ASPECT       # Gantrel default, uncited; tuned in slice 2
TIP_FAIL_ASPECT = 8.0                        # Gantrel default, uncited; tuned in slice 2
THIN_FAIL_NOZZLE = 0.5                       # Gantrel default, uncited; tuned in slice 2
WARP_WARN_MM = 50.0                          # Gantrel default, uncited; tuned in slice 2
WARP_FAIL_MM = 100.0                         # Gantrel default, uncited; tuned in slice 2
LOWER_MM = 1e-4                              # a vertex this much below all its neighbours is a local minimum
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
    contact: tuple[float, float] | None   # the bed contact's bounding rectangle, x by y, or None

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
    if p.held:
        values |= {"support_volume_mm3": p.cand.support_volume_mm3, "support_contact_mm2": p.cand.support_contact_mm2}
        return _r(rule, "pass", formula, values, SCAR.format(p.cand.support_contact_mm2))
    return _r(rule, "fail" if fail else "warn", formula, values, fix)


def closed(p: Part) -> dict:
    wt = p.mesh.watertight()
    return _r("closed", "pass" if wt["watertight"] else "fail", "open edges + nonmanifold edges = 0",
              {"open_edges": wt["open_edges"], "nonmanifold_edges": wt["nonmanifold_edges"]},
              "" if wt["watertight"] else
              "Repair the mesh in the CAD program or a mesh repair tool: with holes in it the slicer guesses "
              "which side is inside")


def fits(p: Part) -> dict:
    c = p.cand
    return _r("fits", "pass" if c.fits else "fail", "footprint <= bed (either way round), height <= max",
              {"size_mm": [*c.footprint_mm, c.height_mm], "bed_mm": list(p.printer.bed),
               "max_height_mm": p.printer.height},
              "" if c.fits else "Scale the part down, split it, or use a bigger printer")


def _components(faces: np.ndarray) -> np.ndarray:
    """Per vertex, the smallest vertex id it connects to: hook each root to its smallest neighbour's root,
    then jump pointers until every vertex points at its root, until no edge joins two roots."""
    parent = np.arange(int(faces.max()) + 1)
    a, b = faces.ravel(), np.roll(faces, 1, axis=1).ravel()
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
    _, comp = np.unique(_components(p.placed.faces)[p.placed.faces[:, 0]], return_inverse=True)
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
    below = np.full(len(z), np.inf)
    np.minimum.at(below, a, z[b])
    np.minimum.at(below, b, z[a])
    # The facets around the vertex face down on balance: material is above it. A cavity's lowest point, a
    # floor with its facets facing up, is held from below.
    facing = np.bincount(f.ravel(), weights=np.repeat(m.normals[:, 2] * m.areas, 3), minlength=len(z))
    isl = (z > flh) & (z < below - LOWER_MM) & (facing < 0)
    return _cured(p, "islands", "no vertex above the first layer lower than all its neighbours, or supports on",
                  {"count": int(isl.sum()), "lowest_z_mm": float(z[isl].min()) if isl.any() else None,
                   "first_layer_mm": flh},
                  bool(isl.any()), True,
                  "A point hangs lower than everything around it, so its first layer prints on air: turn supports "
                  "on, turn the part, or add a cone under it")


def overhang(p: Part) -> dict:
    m = p.placed
    nz, off_bed = m.normals[:, 2], corner_z(m.tris, np.maximum) > orient.BED_CONTACT_MM
    fail_deg = max(OVERHANG_FAIL_DEG, p.fil.max_overhang_deg)
    proj = m.areas * -nz
    steep = off_bed & (nz < -math.sin(math.radians(fail_deg)))
    droop = off_bed & (nz < -math.sin(math.radians(p.fil.max_overhang_deg))) & ~steep
    steep_mm2, droop_mm2 = float(proj[steep].sum()), float(proj[droop].sum())
    return _cured(p, "overhang", f"no area past {fail_deg:g} degrees from vertical (fail) or past the "
                                 f"material's {p.fil.max_overhang_deg:g} (warn), or supports on",
                  {"max_overhang_deg": p.fil.max_overhang_deg, "fail_deg": fail_deg,
                   "droop_mm2": droop_mm2, "steep_mm2": steep_mm2},
                  steep_mm2 + droop_mm2 > 0, steep_mm2 > 0,
                  "Faces hang past what the material bridges in open air: turn supports on, or turn the part so "
                  "they face up or sideways" if steep_mm2 else
                  f"Faces between {p.fil.max_overhang_deg:g} and {fail_deg:g} degrees will droop and look rough: "
                  "turn supports on or turn the part")


def bridge(p: Part) -> dict:
    worst = max((b["span_mm"] for b in p.cand.bridges), default=0.0)
    return _cured(p, "bridge", f"longest bridge <= {BRIDGE_WARN_MM:g} mm (warn) and <= {BRIDGE_FAIL_MM:g} mm "
                               "(fail) without supports",
                  {"longest_bridge_mm": worst, "warn_mm": BRIDGE_WARN_MM, "fail_mm": BRIDGE_FAIL_MM},
                  worst > BRIDGE_WARN_MM, worst > BRIDGE_FAIL_MM,
                  "A long bridge sags or falls: turn supports on, turn the part, or add a pillar under the middle")


def bed_contact(p: Part) -> dict:
    area, b = p.cand.bed_contact_mm2, p.brim_mm
    brim = (p.contact[0] + 2 * b) * (p.contact[1] + 2 * b) - p.contact[0] * p.contact[1] if p.contact else 0.0
    total = area + brim
    st = "fail" if total < CONTACT_FAIL_MM2 else "warn" if total < CONTACT_WARN_MM2 else "pass"
    return _r("bed_contact", st, f"bed contact + brim >= {CONTACT_FAIL_MM2:g} mm2 (fail), "
                                 f">= {CONTACT_WARN_MM2:g} mm2 (warn)",
              {"contact_mm2": area, "brim_mm2": brim, "total_mm2": total},
              "" if st == "pass" else
              "Too little of the part touches the bed to hold it: turn it onto a flat face, add a brim, or add a "
              "flat base")


def tip_over(p: Part) -> dict:
    if not p.contact:
        return _r("tip_over", "skip", "height / narrower side of the bed contact", {"reason": "nothing touches the "
                  "bed, so there is no base to tip over; see bed_contact"})
    width = min(p.contact) + 2 * p.brim_mm
    aspect = p.cand.height_mm / max(width, 1e-9)
    st = "fail" if aspect > TIP_FAIL_ASPECT else "warn" if aspect > TIP_WARN_ASPECT else "pass"
    return _r("tip_over", st, f"height / (narrower side of the bed contact + 2 x brim) <= {TIP_WARN_ASPECT:g} "
                              f"(warn), <= {TIP_FAIL_ASPECT:g} (fail)",
              {"height_mm": p.cand.height_mm, "base_mm": width, "brim_mm": p.brim_mm, "aspect": aspect},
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
    diag = math.hypot(*p.contact) if p.contact else 0.0
    values = {"needs_enclosure": p.fil.needs_enclosure, "enclosed": p.printer.enclosed, "contact_diagonal_mm": diag,
              "warn_mm": WARP_WARN_MM, "fail_mm": WARP_FAIL_MM, "shrinkage_pct": None}
    level = 0
    if p.fil.needs_enclosure:
        level = (2 if diag > WARP_FAIL_MM else 1 if diag > WARP_WARN_MM else 0) - (1 if p.printer.enclosed else 0)
    st = ("pass", "warn", "fail")[max(level, 0)]
    return _r("warp", st, "longest bed contact diagonal, for materials that need an enclosure; an enclosure "
                          "lowers the severity one step", values,
              "" if st == "pass" else
              f"{p.fil.name} shrinks as it cools and a long footprint lifts at the corners: add a brim, split the "
              "part, " + ("keep the enclosure closed and warm" if p.printer.enclosed else
                          "use an enclosed printer, or print it in PLA or PETG"))


def small_layer(p: Part) -> dict:
    e = est.estimate(p.placed, p.settings, p.printer, p.fil, p.cand.support_volume_mm3, p.cand.support_contact_mm2)
    return checks.min_layer_time(p.fil, e) | {"rule": "small_layer"}


RULES = (closed, fits, floating_body, islands, overhang, bridge, bed_contact, tip_over, thin_wall, warp, small_layer)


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
        return round(v, 2) + 0.0
    return v


def report(m: Mesh, printer: PrinterProfile, material: str, supports: str = "auto", brim_mm: float = 0.0,
           orient_mode: str = "best") -> dict:
    """Every rule, in order, and the verdict. seconds is the run time, the one field that varies by run."""
    t0 = time.perf_counter()
    if supports not in SUPPORTS:
        raise ConfigError(f"unknown supports setting {supports!r}", f"Use one of {', '.join(SUPPORTS)}")
    if orient_mode not in ORIENTS:
        raise ConfigError(f"unknown orientation {orient_mode!r}", f"Use one of {', '.join(ORIENTS)}")
    if not (math.isfinite(brim_mm) and brim_mm >= 0):
        raise ConfigError(f"a brim of {brim_mm} mm is not possible", "Give a brim width of 0 mm or more")
    if printer.resin:
        raise ConfigError(f"Gantrel does not predict resin prints like the {printer.label}",
                          "Check it in CHITUBOX or VOXELDANCE TANGO")
    fits_planner(m)
    fil = materials.get(material)
    if orient_mode == "best":
        cand = orient.rank(m, printer, fil, "quality")[0]
    else:
        cand = orient.evaluate(m, np.array([0.0, 0.0, -1.0]), printer, fil)
    placed = cand.mesh
    t, nz = placed.tris, placed.normals[:, 2]
    on_bed = (corner_z(t, np.maximum) <= orient.BED_CONTACT_MM) & (nz < orient.BED_NORMAL_Z)
    contact = None
    if on_bed.any():
        xy = t[on_bed][:, :, :2].reshape(-1, 2)
        w, d = xy.max(axis=0) - xy.min(axis=0)
        contact = (float(w), float(d))
    p = Part(m, cand, placed, printer, fil, optimize.settings_for("quality", printer, fil, placed, cand, turned=placed),
             supports, float(brim_mm), contact)
    rules = [rule(p) for rule in RULES]
    s = cand.summary()
    return _round({
        "verdict": verdict(rules), "model": m.name, "printer": printer.key, "material": fil.name,
        "supports": supports, "brim_mm": float(brim_mm),
        "orientation": {"mode": orient_mode, "rotate_xyz_deg": s["rotate_xyz_deg"], "down_vector": s["down_vector"],
                        "z_rotation_deg": s["z_rotation_deg"]},
        "rules": rules, "fails": [r["rule"] for r in rules if r["status"] == "fail"],
        "warns": [r["rule"] for r in rules if r["status"] == "warn"], "seconds": time.perf_counter() - t0,
    })


def to_json(rep: dict) -> str:
    return json.dumps(rep, indent=2, sort_keys=True)
