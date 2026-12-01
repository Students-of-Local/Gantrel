"""Does the risk report agree with a real slicer about which parts need supports?

predict says which support rules flag a part as drawn (supports off, orientation asis). The slicer is run on
the same part with supports on at the same angle, and its G-code says whether it made support. table scores
the two over a corpus, and ratchet compares that score with a floor kept in the repo: any change, up or down,
fails until the floor is edited, so a gain is recorded and a loss is seen. This scores whether a part gets
support, not where on the part it goes. Bridges are left out: PrusaSlicer does not support bridges by
default. A slicer says where supports go, not whether a print fails, so fail thresholds are not scored here.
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


def agrees(row: dict) -> bool:
    """One part: the slicer made support exactly when some rule predicted it."""
    return (row["support_mm"] > SUPPORT_MIN_MM) == bool(row["predicted"])


def table(rows: list[dict]) -> dict:
    """rows: {model, predicted: [rules], support_mm}. Each part counts once: under its rule when one rule flags
    it (agree: the slicer made support), under several when more than one does (so no rule takes credit for
    another's support), under none when none does (agree: the slicer made none), and always under all."""
    out = {k: {"agree": 0, "total": 0} for k in (*SUPPORT_RULES, "several", "none", "all")}
    for r in rows:
        made = r["support_mm"] > SUPPORT_MIN_MM
        k = "none" if not r["predicted"] else r["predicted"][0] if len(r["predicted"]) == 1 else "several"
        out[k]["total"] += 1
        out[k]["agree"] += made if r["predicted"] else not made
        out["all"]["total"] += 1
        out["all"]["agree"] += agrees(r)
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
            what = "the corpus changed" if k == "all" else "the predictions or the corpus changed"
            problems.append(f"{k}: {f['total']} -> {g['total']} parts, {what}: update the floor")
        elif g["agree"] < f["agree"]:
            problems.append(f"{k}: agreement dropped from {f['agree']} to {g['agree']} of {g['total']}")
        elif g["agree"] > f["agree"]:
            problems.append(f"{k}: agreement rose: raise the floor to {g['agree']} of {g['total']}")
    return problems
