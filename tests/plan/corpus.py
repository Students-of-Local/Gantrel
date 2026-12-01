"""Slice 3a: a seeded corpus of parts whose risk labels follow from how they are built.

generate(seed) draws every size from one numpy generator, so a seed always gives the same parts. Each family
asserts only the rules its construction decides, and every random range stays at least 10% of a threshold away
from it, so no label depends on rounding. Parts are judged with supports off, as drawn, on the generic 220 mm
printer, in PLA unless the case says otherwise. The dense family (tilted terrain, 6k to 80k triangles) is
what makes the time budget mean something. The turned family repeats towers turned about z: tip_over
should not change, and today it does (#61 item 1), which the floor records.
"""

from __future__ import annotations

import math
import zlib
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

import shapes
from gantrel_printer.plan.mesh import Mesh


@dataclass
class Case:
    name: str
    family: str
    build: Callable[[], Mesh] = field(repr=False)
    expect: dict[str, str]
    material: str = "PLA"


def _box(w, d, h, name):
    return lambda: shapes.boxes((0, w, 0, d, 0, h), name=name)


def _scaled(make, k, name):
    def build():
        m = make()
        return Mesh(m.tris * k, name=name, kind="test")
    return build


def _turned(b, h, deg, name):
    def build():
        a = math.radians(deg)
        rot = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
        t = shapes.boxes((0, b, 0, b, 0, h)).tris - [b / 2, b / 2, 0]
        return Mesh(t @ rot.T, name=name, kind="test")
    return build


def _band(rng, i, bands):
    """The i-th case's band (cycling through them) and a value drawn inside it."""
    k = i % len(bands)
    lo, hi = bands[k][0]
    return float(rng.uniform(lo, hi)), bands[k][1]


TOWER = [((1.0, 2.5), "pass"), ((3.5, 7.0), "warn"), ((9.0, 14.0), "fail")]


def _family(fam: str, i: int, rng: np.random.Generator) -> Case:
    n = f"{fam}-{i:03d}"
    u = rng.uniform
    if fam == "block":
        w, d, h = u(20, 80), u(20, 80), u(5, 40)
        exp = {k: "pass" for k in ("closed", "fits", "floating_body", "islands", "overhang", "tip_over")}
        return Case(n, fam, _box(w, d, h, n), exp)
    if fam.startswith("chamfer-"):
        lo, hi, st = {"chamfer-ok": (5, 38, "pass"), "chamfer-droop": (50, 54, "warn"),
                      "chamfer-steep": (66, 78, "fail")}[fam]
        deg = u(lo, hi)
        return Case(n, fam, lambda: shapes.chamfer(deg), {"overhang": st})
    if fam == "mushroom":
        s, hs, o = u(8, 20), u(5, 30), u(3, 15)
        return Case(n, fam, lambda: shapes.boxes((o, o + s, o, o + s, 0, hs), (0, s + 2 * o, 0, s + 2 * o, hs, hs + 5),
                                                 name=n), {"overhang": "fail"})
    if fam == "floating":
        w, g = u(15, 40), u(2, 15)
        return Case(n, fam, lambda: shapes.boxes((0, w, 0, 20, 0, 20), (w + 5, w + 15, 0, 10, g, g + 10), name=n),
                    {"floating_body": "fail"})
    if fam == "hang":
        make = (shapes.pyramid_arm, shapes.ridge_arm)[i % 2]
        return Case(n, fam, _scaled(make, u(0.8, 2.0), n), {"islands": "fail"})
    if fam == "arch":
        span, st = _band(rng, i, [((5, 20), "pass"), ((30, 44), "warn"), ((56, 90), "fail")])
        return Case(n, fam, lambda: shapes.arch(span), {"bridge": st})
    if fam == "tower":
        b = u(8, 12)
        aspect, st = _band(rng, i, TOWER)
        return Case(n, fam, _box(b, b, aspect * b, n), {"tip_over": st})
    if fam == "thin":
        t, st = _band(rng, i, [((0.08, 0.17), "fail"), ((0.24, 0.4), "warn"), ((3.0, 6.0), "pass")])
        return Case(n, fam, _box(t, 20, 15, n), {"thin_wall": st})
    if fam == "warp":
        diag, st = _band(rng, i, [((20, 44), "pass"), ((56, 90), "warn"), ((112, 180), "fail")])
        w = diag / math.sqrt(2)
        return Case(n, fam, _box(w, w, 10, n), {"warp": st}, "ABS")
    if fam == "toobig":
        side = u(240, 300)
        return Case(n, fam, _box(side, side, 5, n), {"fits": "fail"})
    if fam == "turned":
        b = u(8, 12)
        aspect, st = _band(rng, i, TOWER[1:])
        return Case(n, fam, _turned(b, aspect * b, u(10, 80), n), {"tip_over": st})
    if fam == "dense":
        k = int(rng.integers(40, 141))
        return Case(n, fam, lambda: shapes.terrain(k), {"closed": "pass", "fits": "pass"})
    raise ValueError(fam)


FAMILIES = ("block", "chamfer-ok", "chamfer-droop", "chamfer-steep", "mushroom", "floating", "hang", "arch",
            "tower", "thin", "warp", "toobig", "turned", "dense")


def generate(seed: int = 0, per_family: int = 48) -> list[Case]:
    """Each family draws from its own stream, keyed by seed and family name, so changing one family's draws
    never moves another family's parts."""
    out = []
    for f in FAMILIES:
        rng = np.random.default_rng([seed, zlib.crc32(f.encode())])
        out += [_family(f, i, rng) for i in range(per_family)]
    return out
