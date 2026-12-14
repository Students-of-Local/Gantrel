"""Exercise the public CLI in an isolated work folder, including preservation of existing CAD."""

import json
import math

import pytest

BOARD = """(kicad_pcb (general (thickness 2))
(gr_rect (start 100 50) (end 140 80) (layer "Edge.Cuts"))
(footprint "Switch" (layer "B.Cu") (at 110 60 90) (property "Reference" "J1"))
(footprint "MountingHole" (layer "F.Cu") (at 130 70) (property "Reference" "H1")
 (pad "" np_thru_hole circle (at 0 0) (drill 3.2))))"""
BOX = {"size_mm": [6, 2, 2], "offset_mm": [3, 4], "source": "test drawing, rev 2"}
TOP = {"size_mm": [4, 4, 6], "offset_mm": [0, 0], "source": "test fastener"}


def evaluate(run, board=BOARD, parts=None, **changes):
    (run.work / "board.kicad_pcb").write_text(board)
    spec = {"J1": BOX | changes, "H1": TOP} if parts is None else parts
    (run.work / "boxes.json").write_text(spec if isinstance(spec, str) else json.dumps(spec))
    out = run.work / "design.json"
    out.write_text("previous")
    code, report = run("enclosure", "board.kicad_pcb", "--envelopes", "boxes.json", "--out", "design.json")
    assert code == (0 if report["ok"] else 1)
    if code:
        assert out.read_text() == "previous"
    else:
        assert json.loads(out.read_text())["commands"]
    return report


def test_rotated_bottom_offset_and_measured_stack(run):
    r = evaluate(run)
    assert r["ok"]
    bottom, top = r["fit"]["parts"]
    # Local (3, 4) mirrors to (3, -4), then turns to (4, 3).
    assert bottom["min_mm"] == pytest.approx([15.9, 22.9, 3.4])
    assert bottom["max_mm"] == pytest.approx([17.9, 28.9, 5.4])
    assert bottom["gaps_mm"]["floor"] == pytest.approx(1)
    assert top["min_mm"] == pytest.approx([30.9, 10.9, 7.4])
    assert top["max_mm"][2] == pytest.approx(13.4)
    assert "boss_1" not in top["gaps_mm"]
    tall = evaluate(run, parts={"J1": BOX, "H1": TOP | {"size_mm": [4, 4, 6.8]}})
    assert tall["fit"]["parts"][1]["conflicts"] == ["rim"]


def test_diagonal_wall_and_boss(run):
    rotated = BOARD.replace("110 60 90", "102 60 45")
    r = evaluate(run, rotated, offset_mm=[0, 0])
    p = r["fit"]["parts"][0]
    radius = math.sqrt(8)
    assert p["min_mm"] == pytest.approx([4.9 - radius, 22.9 - radius, 3.4])
    assert p["max_mm"] == pytest.approx([4.9 + radius, 22.9 + radius, 5.4])
    assert p["gaps_mm"]["left"] == pytest.approx(2.5 - radius)
    assert p["conflicts"] == ["left"]
    r = evaluate(run, BOARD.replace("110 60 90", "130 70 0"), offset_mm=[0, 0])
    assert r["fit"]["parts"][0]["conflicts"] == ["boss_1"]


@pytest.mark.parametrize("height,ok", [(2.99999, True), (3, False), (3.00001, False)])
def test_floor_contact(run, height, ok):
    assert evaluate(run, size_mm=[6, 2, height])["ok"] is ok


@pytest.mark.parametrize("invalid", [True, -2, 0, None, float("nan"), float("inf"), "2"])
def test_bad_dimensions(run, invalid):
    assert "error" in evaluate(run, size_mm=[6, 2, invalid])


def test_coverage_and_ambiguity(run):
    fit = evaluate(run, parts={"J7": BOX})["fit"]
    assert fit["unknown"] == ["J7"] and fit["missing"] == ["H1", "J1"]
    assert "duplicate" in evaluate(run, BOARD.replace("H1", "J1"))["error"]
    assert "duplicate" in evaluate(run, parts='{"J1": {}, "J1": {}}')["error"]
    assert "thickness" in evaluate(run, BOARD.replace("(thickness 2)", ""))["error"]
    assert "source" in evaluate(run, source="")["error"]
    assert "explicit" in run("enclosure", ".", "--envelopes", "boxes.json")[1]["error"]


def test_protect_inputs_and_submicron_rim(run):
    assert evaluate(run)["ok"]
    for name in ("board.kicad_pcb", "boxes.json"):
        before = (run.work / name).read_bytes()
        assert run("enclosure", "board.kicad_pcb", "--envelopes", "boxes.json", "--out", name)[0] == 1
        assert (run.work / name).read_bytes() == before
    parts = {"J1": BOX, "H1": TOP | {"size_mm": [4, 4, 6.5999]}}
    report = evaluate(run, BOARD.replace("thickness 2", "thickness 2.0002"), parts)
    assert report["fit"]["parts"][1]["conflicts"] == ["rim"]
