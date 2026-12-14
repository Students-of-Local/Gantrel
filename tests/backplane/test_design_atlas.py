"""Exercise the standalone skill without a catalog, installed package or network."""
import json
import os
import re
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills/plugin/backplane/scripts/design_atlas.py"


def run(tmp_path, data, *args, bad=False):
    path = tmp_path / "input.json"
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    cmd = [sys.executable, "-I", str(SCRIPT), *(args or ("score", str(path)))]
    p = subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True,
                       env=dict(os.environ, DESIGN_ATLAS_PATH=str(path)))
    if bad:
        assert p.returncode == 2 and not p.stdout and "Traceback" not in p.stderr and "\x1b" not in p.stderr, p
    else:
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)


def part(name, gap, price, neighbors=(), passed=True):
    return dict(id=name, cost=price, checks_passed=passed, neighbors=list(neighbors),
                measurements={"cold": {"gap": 2, "warp": 0}, "hot": {"gap": gap, "warp": 1}})


@pytest.fixture
def table():
    return dict(limits={"gap": ["min", 1, 2], "warp": ["max", 2, 1]},
                corners=["hot", "cold"], starts=["base"], min_gain=0.1, candidates=[
                    part("base", 1, 2, ["z", "q", "b", "veto"]),
                    part("z", 1.4, 4), part("q", 1.4, 3), part("b", 1.4, 3),
                    part("veto", 2, 1, passed=False), part("rub", 0.8, 1), part("far", 2, 6)])


def test_cost_ties_gates_and_disconnected_better_design(tmp_path, table):
    r = run(tmp_path, table)
    assert r["pareto_ids"] == ["b", "base", "far", "q"]
    assert r["climbs"] == [["base", "b"]]
    assert r["scores"]["rub"]["failures"] == [["hot", "gap"]]
    assert r["scores"]["veto"]["failures"] == [["all", "checks_passed"]]
    assert r["scores"]["far"]["limiting_corner"] == "cold"
    table["candidates"][3]["neighbors"] = ["far"]
    assert run(tmp_path, table)["climbs"] == [["base", "b", "far"]]
    table["min_gain"] = 0.2
    assert run(tmp_path, table)["climbs"] == [["base"]]
    table["candidates"][0]["measurements"]["cold"]["warp"] = 3
    table["starts"] = []
    assert run(tmp_path, table)["scores"]["base"]["failures"] == [["cold", "warp"]]


def test_exact_decimal_order(tmp_path, table):
    data = json.dumps(table).replace("1.4", "1.4000000000000000001", 1)
    assert run(tmp_path, data)["climbs"] == [["base", "z"]]


@pytest.mark.parametrize("field,value", [
    ("limits", {}), ("corners", []), ("starts", ["veto"]), ("starts", ["absent"]),
    ("min_gain", -1), ("min_gain", float("nan")), ("min_gain", 1e308),
    ("candidates", []), ("corners", ["hot", "hot"]),
])
def test_bad_table(tmp_path, table, field, value):
    if field == "min_gain" and value == 1e308:
        table["limits"] = {"gap": ["min", -1e308, 1]}
        for row in table["candidates"]:
            for readings in row["measurements"].values():
                del readings["warp"]
    table[field] = value
    run(tmp_path, table, bad=True)


@pytest.mark.parametrize("invalid", ["missing", "infinite", "bool", "gate", "scale", "direction",
                                     "corner", "duplicate", "cost", "neighbor", "overflow", "key"])
def test_bad_inputs(tmp_path, table, invalid):
    row = table["candidates"][1]
    hot = row["measurements"]["hot"]
    if invalid == "missing": del hot["gap"]
    if invalid == "infinite": hot["gap"] = float("inf")
    if invalid == "bool": hot["gap"] = True
    if invalid == "gate": row["checks_passed"] = 1
    if invalid == "scale": table["limits"]["gap"][2] = 0
    if invalid == "direction": table["limits"]["gap"][0] = "up"
    if invalid == "corner": del row["measurements"]["cold"]
    if invalid == "duplicate": row["id"] = "base"
    if invalid == "cost": row["cost"] = -1
    if invalid == "neighbor": row["neighbors"] = ["missing"]
    if invalid == "overflow": table["limits"]["gap"] = ["min", -1e308, 0.1]
    if invalid == "key": table = json.dumps(table).replace('"hot":', '"hot": {}, "hot":', 1)
    run(tmp_path, table, bad=True)


def test_resolve_only_selected_sheet_and_reject_broken_links(tmp_path):
    names = ["backplane", "pcb", "printed_part", "machined_part"]
    atlas = dict(entries=[dict(id=n, title=n, rights="review", url="https://example.org/" + n,
                               source="lab") for n in names],
                 engineering=dict(workflows={n: {"sheets": [n], "hard_checks": "inspect",
                                                 "variables": "slot", "search": "vary"} for n in names},
                                  quick_sheets=[dict(title=n, reference_ids=[n], research_ids=["pcb"],
                                                     formula_ids=["area"], prepare="measure", compare="pair",
                                                     verify="repeat") for n in names],
                                  formulas={"area": dict(expression="a*b", output_unit="mm2",
                                                         title="Area", limits="flat")}))
    for n in names:
        r = run(tmp_path, atlas, "workflow", n)
        assert set(r["entries"]) == {n, "pcb"}
        assert r["entries"][n]["rights"] == "review" and r["formulas"]["area"]["limits"] == "flat"
    atlas["entries"].append(atlas["entries"][0])
    run(tmp_path, atlas, "workflow", "pcb", bad=True)
    atlas["entries"].pop()
    atlas["engineering"]["formulas"].clear()
    run(tmp_path, atlas, "workflow", "pcb", bad=True)


def test_documented_example_and_explicit_path(tmp_path):
    text = (SCRIPT.parents[1] / "SKILL.md").read_text(encoding="utf-8")
    table = json.loads(re.findall(r"```json\n(.*?)\n```", text, re.S)[-1])
    output = run(tmp_path, table)
    assert output["climbs"] == [["flat", "rib"]]
    assert output["pareto_ids"] == ["flat", "rib"]
    example = tmp_path / "other.json"
    example.write_text(json.dumps({"engineering": {"example": {"table": table}}}), encoding="utf-8")
    assert run(tmp_path, {}, "example", "--atlas", str(example)) == output


def test_negative_slack_below_float_resolution(tmp_path, table):
    table["limits"]["gap"] = ["min", 0, 1e308]
    table["candidates"][0]["measurements"]["hot"]["gap"] = -1e-100
    run(tmp_path, table, bad=True)
    table["starts"] = []
    report = run(tmp_path, table)
    assert "base" not in report["pareto_ids"]
    assert report["scores"]["base"]["failures"] == [["hot", "gap"]]


def test_small_scale_and_safe_diagnostics(tmp_path, table):
    table["limits"]["gap"] = ["min", 0, 1]
    for row in table["candidates"]:
        for readings in row["measurements"].values():
            readings["gap"] = 0.125
    data = json.dumps(table).replace('["min", 0, 1]', '["min", 0, 1e-325]').replace("0.125", "2e-325")
    assert run(tmp_path, data)["scores"]["base"]["margin"] == 1
    table["candidates"].append(part("\x1b[2J", 1, -1))
    run(tmp_path, table, bad=True)
