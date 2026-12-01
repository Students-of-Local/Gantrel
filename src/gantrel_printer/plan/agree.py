"""Does the risk report agree with a real slicer about where supports go?

predict says which support rules flag a part as drawn (supports off, orientation asis). The slicer is run on
the same part with supports on at the same angle, and its G-code says whether it made support. table scores
the two over a corpus, one row per rule, and ratchet compares that score with a floor kept in the repo, so a
gain is kept and a loss is seen. Bridges are left out: PrusaSlicer does not support bridges by default. A
slicer says where supports go, not whether a print fails, so the fail thresholds are not scored here.
"""

from __future__ import annotations

from ..slicing import PrinterProfile
from . import risk
from .mesh import Mesh

SUPPORT_RULES = ("floating_body", "islands", "overhang")
SUPPORT_MIN_MM = 1.0   # less filament than this under the support types is stray dabs, not support


def predict(m: Mesh, printer: PrinterProfile, material: str = "PLA") -> list[str]:
    """The support rules that do not pass for the part as drawn with supports off."""
    rep = risk.report(m, printer, material, supports="off", orient_mode="asis")
    return [r["rule"] for r in rep["rules"] if r["rule"] in SUPPORT_RULES and r["status"] != "pass"]


def table(rows: list[dict]) -> dict:
    """rows: {model, predicted: [rules], support_mm}. One row per rule (agree: how many it flags got slicer
    support), none (no rule flags it and the slicer made none) and all (per model)."""
    out = {k: {"agree": 0, "total": 0} for k in (*SUPPORT_RULES, "none", "all")}
    for r in rows:
        made = r["support_mm"] > SUPPORT_MIN_MM
        for rule in r["predicted"]:
            out[rule]["total"] += 1
            out[rule]["agree"] += made
        if not r["predicted"]:
            out["none"]["total"] += 1
            out["none"]["agree"] += not made
        out["all"]["total"] += 1
        out["all"]["agree"] += made == bool(r["predicted"])
    return out


def ratchet(got: dict, floor: dict) -> list[str]:
    """What differs between a measured table and the floor. Empty when they match."""
    problems = []
    for k in sorted(set(got) | set(floor)):
        if k not in got or k not in floor:
            problems.append(f"{k}: missing from the {'table' if k not in got else 'floor'}")
            continue
        g, f = got[k], floor[k]
        if g["total"] != f["total"]:
            problems.append(f"{k}: the corpus changed ({f['total']} -> {g['total']} models): update the floor")
        elif g["agree"] < f["agree"]:
            problems.append(f"{k}: agreement dropped from {f['agree']} to {g['agree']} of {g['total']}")
        elif g["agree"] > f["agree"]:
            problems.append(f"{k}: agreement rose: raise the floor to {g['agree']} of {g['total']}")
    return problems
