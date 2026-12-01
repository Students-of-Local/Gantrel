"""Slice 3a: score the risk report on the generated corpus (corpus.py). Cases 1 to 4 run everywhere; the full
score, the time budget and the rerun check (5 to 7) run in CI's corpus job, with GANTREL_CORPUS=1."""

import json
import os
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from corpus import FAMILIES, generate
from gantrel_printer import slicing
from gantrel_printer.plan import agree, risk
from gantrel_printer.plan.mesh import fits_planner

GENERIC = slicing.PRINTERS["generic-marlin-220"]
FLOOR = Path(__file__).with_name("corpus_floor.json")
PART_BUDGET_S, TOTAL_BUDGET_S = 3.0, 400.0
full = pytest.mark.skipif(os.environ.get("GANTREL_CORPUS") != "1", reason="the full corpus runs in CI's corpus job")


def test_01_same_seed_same_parts():
    a, b = generate(0, 4), generate(0, 4)
    def key(cases):
        return [(c.name, c.family, c.expect, c.material) for c in cases]
    assert key(a) == key(b)
    assert all(np.array_equal(x.build().tris, y.build().tris) for x, y in zip(a, b))


def test_02_size():
    cases = generate(0)
    assert len(cases) >= 500 and set(Counter(c.family for c in cases)) == set(FAMILIES)


def test_03_other_seed_other_sizes():
    a, b = generate(0, 2), generate(1, 2)
    assert [c.family for c in a] == [c.family for c in b]
    assert not any(np.array_equal(x.build().tris, y.build().tris) for x, y in zip(a, b))


def test_04_every_family_builds_closed_parts():
    t0 = time.perf_counter()
    for c in generate(0, 3):
        m = c.build()
        fits_planner(m)
        assert m.watertight()["watertight"], c.name
    assert time.perf_counter() - t0 < 30


def _report(c):
    return risk.report(c.build(), GENERIC, c.material, supports="off", orient_mode="asis")


@full
def test_05_06_score_and_budget():
    score = {f: {"agree": 0, "total": 0} for f in (*FAMILIES, "all")}
    times, t0 = [], time.perf_counter()
    for c in generate(0):
        t = time.perf_counter()
        rules = {r["rule"]: r["status"] for r in _report(c)["rules"]}
        times.append((time.perf_counter() - t, c.name))
        wrong = {k: (v, rules[k]) for k, v in c.expect.items() if rules[k] != v}
        if wrong:
            print(c.name, "expected, got:", wrong)
        for k in (c.family, "all"):
            score[k]["total"] += 1
            score[k]["agree"] += not wrong
    total = time.perf_counter() - t0
    print(json.dumps(score, indent=2))
    slow = sorted(times, reverse=True)[:5]
    print(f"total {total:.1f}s; slowest: {[(n, round(s, 2)) for s, n in slow]}")
    problems = agree.ratchet(score, json.loads(FLOOR.read_text())["rows"])
    assert not problems, "\n".join(problems)
    assert slow[0][0] <= PART_BUDGET_S, f"{slow[0][1]} took {slow[0][0]:.1f}s, over {PART_BUDGET_S}s"
    assert total <= TOTAL_BUDGET_S, f"the corpus took {total:.0f}s, over {TOTAL_BUDGET_S:g}s"


@full
def test_07_reports_repeat():
    cases = generate(0)
    pick = np.random.default_rng(7).choice(len(cases), 25, replace=False)
    for i in pick:
        a, b = (risk.to_json({k: v for k, v in _report(cases[i]).items() if k != "seconds"}) for _ in range(2))
        assert a == b, cases[i].name
