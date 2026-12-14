"""Run the skill exactly as shipped, with no installed Gantrel or supplier connection."""
import copy
import json
from pathlib import Path
import subprocess
import sys

import pytest

SKILL = Path(__file__).resolve().parents[3] / "skills/plugin/backplane"


def run(tmp_path, data, code=0):
    path = tmp_path / "quotes.json"
    path.write_text(data if isinstance(data, str) else json.dumps(data))
    p = subprocess.run([sys.executable, "-I", SKILL / "scripts/bom.py", path],
                       cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == code, p.stderr
    if code == 2:
        assert not p.stdout and "Traceback" not in p.stderr and "invalid" in p.stderr
    else:
        return json.loads(p.stdout)["batches"]


@pytest.fixture
def job():
    return json.loads((SKILL / "SKILL.md").read_text().split("## Choose components")[1]
                      .split("```json")[1].split("```")[0])


def test_documented_cart(tmp_path, job):
    small, large = run(tmp_path, job)
    assert small["front"][0]["total"] == 19000000
    assert small["front"][0]["per_board_ceiling"] == 760000
    assert small["lines"]["a"]["order"] == 50 and small["lines"]["a"]["extra"] == 23
    assert large["lines"]["a"]["order"] == 110
    assert large["front"][0]["total"] == 34000000


def test_shared_freight_changes_winner_and_preserves_ties(tmp_path, job):
    group = job["groups"][0]
    first = group["offers"]["a"]
    first.update(tiers=[[1, 10000]], multiple=1, moq=1)
    group["offers"]["b"] = dict(first, supplier="Y", tiers=[[1, 20000]])
    group["offers"]["c"] = dict(group["offers"]["b"], mpn="Demo C")
    job["shipping"]["Y"] = 3000000
    job["fitted"].append("U2")
    job["groups"].append(dict(group, refs=["U2"], offers={"d": dict(first, mpn="Demo D", supplier="Y")}))
    small, large = run(tmp_path, job)
    assert [r["offers"] for r in small["front"]] == [["b", "d"], ["c", "d"]]
    assert small["front"][0]["total"] == 13810000
    first["tiers"] = [[1, 1000]]
    job["shipping"]["X"] = 1000000
    small, large = run(tmp_path, job)
    assert small["front"][0]["offers"] == ["b", "d"]
    assert large["front"][0]["offers"] == ["a", "d"]
    first["days"] = 1
    assert len(run(tmp_path, job)[0]["front"]) == 2  # U2 still takes five days
    job["groups"][1]["offers"]["d"]["days"] = 1
    assert len(run(tmp_path, job)[0]["front"]) == 3


@pytest.mark.parametrize("field,value", [
    ("pinout", False), ("electrical", False), ("mechanical", False), ("active", False),
    ("footprint", "DBV6"), ("stock", 29), ("days", 11), ("valid_until", "2026-12-13"),
    ("quoted", "2026-12-15"), ("worst", {"current_mA": 300, "height_mm": 1}),
])
def test_exclusions(tmp_path, job, field, value):
    job["groups"][0]["offers"]["a"][field] = value
    for batch in run(tmp_path, job, 1):
        assert batch["excluded"]["a"] and not batch["front"]


def test_exact_boundary_and_budget(tmp_path, job):
    job["budget_each"] = 759999
    result = run(tmp_path, job, 1)[0]
    assert not result["front"] and result["over_budget"]["total"] == 19000000
    raw = json.dumps(job).replace('"height_mm": 1.2', '"height_mm": 1.20000000000000001')
    assert "height_mm" in run(tmp_path, raw, 1)[0]["excluded"]["a"]


@pytest.mark.parametrize("change", [
    {"pinout": 1}, {"datasheet": ""}, {"worst": {}}, {"currency": "EUR"}, {"multiple": 0},
    {"stock": True}, {"quoted": "now"}, {"tiers": [[1, 1], [1, 0]]}, {"tiers": [[1, -1]]},
    {"tiers": [[1, 0.3]]}, {"tiers": [[1, float("nan")]]}, {"unexpected_fee": 100},
])
def test_malformed(tmp_path, job, change):
    job["groups"][0]["offers"]["a"].update(change)
    run(tmp_path, job, 2)


def test_incomplete_or_ambiguous(tmp_path, job):
    run(tmp_path, dict(job, fitted=["U1", "J1"]), 2)
    run(tmp_path, dict(job, fitted=["U1", "U1"]), 2)
    other = dict(job["groups"][0], refs=["ſ1"])
    run(tmp_path, dict(job, fitted=["S1"], groups=[other]), 2)
    run(tmp_path, '{"budget_each":0,' + json.dumps(job)[1:], 2)
    offers = job["groups"][0]["offers"]
    offers["b"] = copy.deepcopy(offers["a"])
    run(tmp_path, job, 2)
    offers["b"]["mpn"] = "Demo B"
    job.update(fitted=[], groups=[])
    template = dict(refs=[], footprint="DBV5", limits={"current_mA": ["min", 400, "mA"],
                    "height_mm": ["max", 1.2, "mm"]}, spares=0, offers=offers)
    for i in range(16):
        job["fitted"].append(f"U{i}")
        job["groups"].append(dict(template, refs=[f"U{i}"], offers={
            k+str(i): dict(v, mpn=k+str(i)) for k, v in offers.items()}))
    run(tmp_path, job, 2)

def test_require_units_and_quote_from_first_available_tier(tmp_path, job):
    group = job["groups"][0]
    group["limits"]["current_mA"] = ["min", 400]
    run(tmp_path, job, 2)
    group["limits"]["current_mA"].append("mA")
    offer = group["offers"]["a"]
    offer.update(moq=0, tiers=[[1, 100000]])
    assert run(tmp_path, job)[0]["lines"]["a"]["order"] == 30
    offer.update(moq=41)
    assert run(tmp_path, job)[0]["lines"]["a"]["order"] == 50
    offer.update(moq=41, tiers=[[41, 100000]])
    assert run(tmp_path, job)[0]["lines"]["a"]["order"] == 50
    offer.update(moq=0, tiers=[[55, 100000]])
    assert run(tmp_path, job)[0]["lines"]["a"]["order"] == 60


def test_tie_output_budget_across_batches(tmp_path, job):
    job["batches"] = list(range(1, 33))
    job["budget_each"] = 100000000
    group = job["groups"][0]
    job["fitted"].append("U2")
    first = group["offers"]["a"]
    for key, ref in [("a", "U1"), ("b", "U2")]:
        other = dict(group, refs=[ref], offers={
            key + "Ω" * 30 + str(i): dict(first, mpn=key + str(i)) for i in range(41)})
        if ref == "U1":
            job["groups"][0] = other
        else:
            job["groups"].append(other)
    run(tmp_path, job, 2)
