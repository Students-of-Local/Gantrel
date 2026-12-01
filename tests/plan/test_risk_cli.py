"""gantrel-printer risk with a plan's orientation, its JSON errors, and the docs: slice 1b's CLI case rows (4 to
7, and 9). The MCP rows (1, 2, 3 and 8) are in tests/mcp/test_mcp_tools.py."""

import json
from pathlib import Path

import pytest

import shapes
from gantrel_printer import cli
from gantrel_printer.plan import mesh as pmesh, risk

ROOT = Path(__file__).resolve().parents[2]


def run(capsys, *argv):
    rc = cli.main(list(argv))
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


@pytest.fixture
def mushroom_plan(capsys, tmp_path):
    """The mushroom STL, its plan --json written to p.json, and the plan's --write-oriented file."""
    stl = str(pmesh.write_stl(tmp_path / "mushroom.stl", shapes.mushroom()))
    turned = tmp_path / "turned.stl"
    rc, out, _ = run(capsys, "plan", stl, "--printer", "generic-marlin-220", "--material", "PLA", "--json",
                     "--write-oriented", str(turned))
    assert rc == 0
    plan = tmp_path / "p.json"
    plan.write_text(out)
    return stl, str(plan), str(turned), json.loads(out)


def test_case_4_plan_turns_the_part_the_plans_way(capsys, mushroom_plan):
    stl, plan, turned, p = mushroom_plan
    best = p["orientations"][0]
    assert best["rotate_xyz_deg"] != [0, 0, 0]          # the plan really turns the mushroom
    rc, out, _ = run(capsys, "risk", stl, "--plan", plan, "--json")
    rep = json.loads(out)
    assert rep["orientation"]["mode"] == "plan"
    # Angles compare modulo 360: -180 and 180 degrees are the same turn.
    assert all(abs((a - b + 180) % 360 - 180) <= 0.01
               for a, b in zip(rep["orientation"]["rotate_xyz_deg"], best["rotate_xyz_deg"], strict=True))
    assert rep["orientation"]["down_vector"] == pytest.approx(best["down_vector"], abs=0.01)
    assert rep["orientation"]["z_rotation_deg"] == best["z_rotation_deg"]
    rc2, out2, _ = run(capsys, "risk", turned, "--orient", "asis", "--json")
    asis = json.loads(out2)
    assert (rc, rep["verdict"], rep["fails"], rep["warns"]) == (rc2, asis["verdict"], asis["fails"], asis["warns"])
    # A --write-oriented file is already turned by some plan: a plan cannot say how it sits, so it is refused.
    rc3, out3, _ = run(capsys, "risk", turned, "--plan", plan, "--json")
    assert rc3 == 2 and "already turned" in json.loads(out3)["error"]


def test_case_5_plan_and_orient_together_are_refused(capsys, mushroom_plan):
    stl, plan, _, _ = mushroom_plan
    for orient in ("asis", "best"):
        rc, out, err = run(capsys, "risk", stl, "--plan", plan, "--orient", orient)
        assert rc == 2 and err.startswith("ERROR:") and "--orient" in err and "Traceback" not in out + err


def test_case_6_plan_without_orientations_is_refused(capsys, mushroom_plan, tmp_path):
    stl, _, _, p = mushroom_plan
    bare = tmp_path / "settings.json"
    bare.write_text(json.dumps({"settings": p["settings"]}))
    rc, out, err = run(capsys, "risk", stl, "--plan", str(bare))
    assert rc == 2 and err.startswith("ERROR:") and "plan --json" in err and "Traceback" not in out + err
    rc, out, _ = run(capsys, "risk", stl, "--plan", str(bare), "--json")
    assert rc == 2 and "plan --json" in json.loads(out)["fix"]
    for bad in ("[1, 2", "[]", "null"):
        bare.write_text(bad)
        rc, out, err = run(capsys, "risk", stl, "--plan", str(bare))
        assert rc == 2 and err.startswith("ERROR:") and "Traceback" not in out + err


@pytest.mark.parametrize("flag, value", [("--supports", "sideways"), ("--orient", "up"), ("--brim", "abc"),
                                         ("--brim", "-1")])
def test_bad_values_answer_in_json(capsys, tmp_path, flag, value):
    stl = str(pmesh.write_stl(tmp_path / "c.stl", shapes.cube(30)))
    rc, out, err = run(capsys, "risk", stl, flag, value, "--json")
    d = json.loads(out)
    assert rc == 2 and set(d) == {"error", "fix", "next"} and "Traceback" not in out + err


def test_case_7_json_error_on_a_missing_file(capsys, tmp_path):
    rc, out, err = run(capsys, "risk", str(tmp_path / "no-such.stl"), "--json")
    d = json.loads(out)
    assert rc == 2 and set(d) == {"error", "fix", "next"} and "no file at" in d["error"]
    assert d["fix"] and d["next"] and err == ""


def test_case_9_docs_list_every_rule_in_order():
    text = (ROOT / "docs" / "PRINTERS.md").read_text()
    section = text.split("### Predicting failure\n", 1)[1].split("\n## ", 1)[0]
    listed = [line.split("`")[1] for line in section.splitlines() if line.startswith("| `")]
    assert listed == [rule.__name__ for rule in risk.RULES]
    assert len(listed) == 12
