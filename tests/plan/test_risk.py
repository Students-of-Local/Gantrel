"""gantrel-printer risk: the slice 1 case table, one test per row, meshes built in code. PLA on a generic
220 mm printer unless a row says otherwise. Rows whose expected result depends on how the part was drawn
(3 to 11) keep the file's orientation (asis): the planner's best orientation would turn the problem away."""

import json
import time

import numpy as np
import pytest

import shapes
from gantrel_printer import cli, materials, slicing
from gantrel_printer.plan import mesh as pmesh, orient, risk
from gantrel_printer.plan.mesh import Mesh

GENERIC = slicing.PRINTERS["generic-marlin-220"]
ENCLOSED = slicing.PRINTERS["creality-k1"]   # 220 x 220, enclosed
BUDGET_S = 20                                 # SPEC rule 8: a 1M-triangle part on the CI runner


def rules(m, material="PLA", printer=GENERIC, **kw):
    rep = risk.report(m, printer, material, **kw)
    return rep, {r["rule"]: r for r in rep["rules"]}


def floating_pair():
    return shapes.boxes((0, 20, 0, 20, 0, 20), (30, 40, 0, 10, 15, 25), name="floating")


def lone_pin():
    return shapes.boxes((0, 3, 0, 3, 0, 40), name="lone-pin")


def plate():
    return shapes.boxes((0, 150, 0, 150, 0, 5), name="plate")


def test_01_cube_should_print():
    # A 20 mm PLA cube's fastest layer (about 6.9 s) is under PLA's 8 s minimum, so the min layer time rule
    # check.py already had warns on it: every other rule passes. A 30 mm cube clears it and passes all.
    rep, r = rules(shapes.cube(20))
    assert rep["warns"] == ["small_layer"] and not rep["fails"]
    rep, r = rules(shapes.cube(30))
    assert rep["verdict"] == "should_print" and all(x["status"] == "pass" for x in r.values())
    assert list(r) == ["closed", "fits", "floating_body", "islands", "overhang", "bridge", "bed_contact", "tip_over",
                       "thin_wall", "warp", "small_layer"]


def test_02_open_mesh_fails_closed():
    rep, r = rules(Mesh(shapes.cube().tris[2:], name="open"))
    assert r["closed"]["status"] == "fail" and r["closed"]["values"]["open_edges"] > 0
    assert rep["verdict"] == "will_fail"


def test_03_floating_body_fails_with_supports_off():
    _, r = rules(floating_pair(), supports="off", orient_mode="asis")
    f = r["floating_body"]
    assert f["status"] == "fail" and f["values"]["bodies"] == 2 and f["values"]["lowest_floating_z_mm"] == 15


def test_04_floating_body_passes_with_supports_auto():
    _, r = rules(floating_pair(), supports="auto", orient_mode="asis")
    f = r["floating_body"]
    assert f["status"] == "pass" and f["values"]["support_volume_mm3"] > 0 and "scar" in f["fix"]


def test_05_pyramid_tip_is_an_island():
    _, r = rules(shapes.pyramid_arm(), supports="off", orient_mode="asis")
    i = r["islands"]
    assert i["status"] == "fail" and i["values"]["count"] >= 1 and i["values"]["lowest_z_mm"] == 10


def test_06_mushroom_overhang_fails_with_supports_off():
    _, r = rules(shapes.mushroom(), supports="off", orient_mode="asis")
    assert r["overhang"]["status"] == "fail" and r["overhang"]["values"]["steep_mm2"] == 800


def test_07_mushroom_overhang_passes_with_supports_on():
    _, r = rules(shapes.mushroom(), supports="on", orient_mode="asis")
    o = r["overhang"]
    measured = orient.evaluate(shapes.mushroom(), np.array([0.0, 0.0, -1.0]), GENERIC,
                               materials.get("PLA")).support_volume_mm3
    assert o["status"] == "pass"
    assert o["values"]["support_volume_mm3"] == pytest.approx(measured, rel=0.01)
    assert o["values"]["support_volume_mm3"] == pytest.approx(shapes.MUSHROOM_UPRIGHT_SUPPORT_MM3, rel=0.15)


def test_08_chamfer_between_45_and_60_degrees_warns():
    _, r = rules(shapes.chamfer(52), supports="off", orient_mode="asis")
    o = r["overhang"]
    assert o["status"] == "warn" and o["values"]["droop_mm2"] > 0 and o["values"]["steep_mm2"] == 0


@pytest.mark.parametrize("span, status", [(30, "warn"), (60, "fail")])
def test_09_10_bridge_span(span, status):
    _, r = rules(shapes.arch(span), supports="off", orient_mode="asis")
    b = r["bridge"]
    assert b["status"] == status and b["values"]["longest_bridge_mm"] == pytest.approx(span, rel=0.05)


def test_11_sphere_on_its_pole_has_no_bed_contact():
    _, r = rules(shapes.sphere(10), supports="off", orient_mode="asis")
    assert r["bed_contact"]["status"] == "fail" and r["bed_contact"]["values"]["total_mm2"] < risk.CONTACT_FAIL_MM2
    assert r["tip_over"]["status"] == "skip" and "nothing touches the bed" in r["tip_over"]["values"]["reason"]


def test_12_lone_pin_tips_over():
    _, r = rules(lone_pin(), orient_mode="asis")
    assert r["tip_over"]["status"] == "fail" and r["tip_over"]["values"]["aspect"] == pytest.approx(13.33)


def test_13_brim_widens_the_base():
    _, r = rules(lone_pin(), orient_mode="asis", brim_mm=5)
    t = r["tip_over"]
    assert t["status"] == "warn" and t["values"]["aspect"] == pytest.approx(40 / 13, abs=0.01)
    assert r["bed_contact"]["values"]["brim_mm2"] == pytest.approx(13 * 13 - 9)


def test_14_pin_on_a_base_stands():
    _, r = rules(shapes.pin())
    assert r["tip_over"]["status"] == "pass"


@pytest.mark.parametrize("wall, status", [(0.15, "fail"), (0.35, "warn")])
def test_15_16_thin_walls(wall, status):
    _, r = rules(shapes.boxes((0, wall, 0, 20, 0, 20), name="wall"))
    t = r["thin_wall"]
    assert t["status"] == status and t["values"]["thinnest_wall_mm"] == pytest.approx(wall, abs=0.01)
    assert t["values"]["nozzle_mm"] == 0.4 and t["values"]["line_width_mm"] == 0.45


@pytest.mark.parametrize("material, printer, status", [("ABS", GENERIC, "fail"), ("ABS", ENCLOSED, "warn"),
                                                       ("PLA", GENERIC, "pass")])
def test_17_18_19_warp(material, printer, status):
    _, r = rules(plate(), material, printer)
    w = r["warp"]
    assert w["status"] == status and w["values"]["shrinkage_pct"] is None
    if material == "ABS":
        assert w["values"]["contact_diagonal_mm"] == pytest.approx(150 * 2 ** 0.5, abs=0.01)


def test_20_bar_longer_than_the_bed_does_not_fit():
    rep, r = rules(shapes.boxes((0, 300, 0, 20, 0, 5), name="bar"))
    assert r["fits"]["status"] == "fail" and rep["verdict"] == "will_fail"


def run(capsys, *argv):
    rc = cli.main(list(argv))
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def without_seconds(out: str) -> str:
    """The JSON, less its run time: the one field that is not the same on every run."""
    return "\n".join(line for line in out.splitlines() if not line.lstrip().startswith('"seconds"'))


def test_21_same_inputs_give_identical_json(capsys, tmp_path):
    path = str(pmesh.write_stl(tmp_path / "m.stl", shapes.mushroom()))
    first = run(capsys, "risk", path, "--supports", "on", "--json")
    second = run(capsys, "risk", path, "--supports", "on", "--json")
    assert first[0] == second[0] == 0 and without_seconds(first[1]) == without_seconds(second[1])
    d = json.loads(first[1])
    assert set(d) == {"verdict", "model", "printer", "material", "supports", "brim_mm", "orientation", "rules",
                      "fails", "warns", "seconds", "next"}
    assert d["printer"] == risk.DEFAULT_PRINTER and d["seconds"] >= 0


@pytest.mark.parametrize("data", [b"", b"not a mesh at all " * 10, b"solid x\nfacet normal 0 0 1\nendsolid",
                                  b"\0" * 80 + (5).to_bytes(4, "little") + b"\0" * 10])
def test_22_malformed_stl_exits_2_without_a_traceback(capsys, tmp_path, data):
    path = tmp_path / "bad.stl"
    path.write_bytes(data)
    rc, out, err = run(capsys, "risk", str(path))
    assert rc == 2 and "Traceback" not in out + err and err.startswith("ERROR:")


def test_cli_text_and_exit_status(capsys, tmp_path):
    path = str(pmesh.write_stl(tmp_path / "m.stl", shapes.mushroom()))
    rc, out, _ = run(capsys, "risk", path, "--supports", "off", "--orient", "asis", "--model", "generic-marlin-220")
    assert rc == 3 and "WILL FAIL" in out.splitlines()[0]
    assert any(line.startswith("  FAIL: overhang") and "turn supports on" in line for line in out.splitlines())
    assert out.rstrip().splitlines()[-1].startswith("NEXT:")
    rc, out, _ = run(capsys, "risk", str(pmesh.write_stl(tmp_path / "c.stl", shapes.cube(30))), "--printer",
                     "generic-marlin-220")
    assert rc == 0 and "SHOULD PRINT" in out
    rc, _, err = run(capsys, "risk", path, "--material", "UNOBTAINIUM")
    assert rc == 2 and "UNOBTAINIUM" in err


def test_a_million_triangles_in_budget_and_the_skip_says_why():
    m = pmesh.read_stl(pmesh.stl_bytes(shapes.terrain_tris(500)))
    t0 = time.perf_counter()
    _, r = rules(m)
    elapsed = time.perf_counter() - t0
    assert len(m.tris) >= 1_000_000 and elapsed < BUDGET_S, f"risk on {len(m.tris)} triangles took {elapsed:.1f} s"
    assert r["thin_wall"]["status"] == "skip" and str(len(m.tris)) in r["thin_wall"]["values"]["reason"]
    assert r["bed_contact"]["values"]["contact_mm2"] == pytest.approx(80 * 60, abs=1)
