"""gantrel-printer risk: the slice 1 case table, one test per row, meshes built in code. PLA on a generic
220 mm printer unless a row says otherwise. Rows whose expected result depends on how the part was drawn
(3 to 11) keep the file's orientation (asis): the planner's best orientation would turn the problem away."""

import json
import time

import numpy as np
import pytest

import shapes
from gantrel_printer import cli, materials, slicing
from gantrel_printer.plan import estimate, mesh as pmesh, optimize, orient, risk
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
    assert list(r) == ["closed", "fits", "printer_material", "floating_body", "islands", "overhang", "bridge", "bed_contact", "tip_over",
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


@pytest.mark.parametrize("shape, low", [(shapes.ridge_arm, 8), (
    lambda: shapes.boxes((0, 20, 0, 20, 0, 30), (20, 40, 0, 20, 20, 30), (25, 35, 5, 15, 10, 20)), 10)])
def test_05_level_low_points_are_islands(shape, low):
    # A ridge's lowest edge, or a block's flat bottom, has no single lowest vertex: the level plateau is one.
    rep, r = rules(shape(), supports="off", orient_mode="asis")
    i = r["islands"]
    assert i["status"] == "fail" and i["values"]["count"] == 1 and i["values"]["lowest_z_mm"] == low
    assert rep["verdict"] == "will_fail"


def test_05_ridge_sides_are_not_overhangs_so_only_islands_catch_it():
    _, r = rules(shapes.ridge_arm(), supports="off", orient_mode="asis")
    o = r["overhang"]
    assert o["status"] == "pass" and o["values"]["steep_mm2"] == o["values"]["droop_mm2"] == 0


def spike_on_a_wall():
    """A 20 x 20 x 30 column with a three-sided spike out of its x = 10 wall: the spike's tip hangs 10 mm above the
    bed, its underside about 40 deg from vertical. Its base ring lies in the wall, so its facets' n_z x area sums
    to zero: only the slice just above the tip shows it is solid."""
    v, a, b, c = (0, 10, 10), (10, 8, 22), (10, 12, 22), (10, 10, 28)
    p0, p1, p2, p3 = (10, 0, 0), (10, 20, 0), (10, 20, 30), (10, 0, 30)
    wall = [(p0, p1, b), (p0, b, a), (p1, p2, b), (p2, c, b), (p2, p3, c), (p3, a, c), (p3, p0, a)]
    col = shapes.boxes((10, 30, 0, 20, 0, 30)).tris
    col = col[~(col[:, :, 0] == 10).all(axis=1)]

    def out_from(tri, inside):
        t = np.array(tri, float)
        n = np.cross(t[1] - t[0], t[2] - t[0])
        return t if n @ (t.mean(axis=0) - inside) > 0 else t[[0, 2, 1]]

    tris = [out_from(t, (20, 10, 15)) for t in wall]
    tris += [out_from(t, np.mean([v, a, b, c], axis=0)) for t in ((v, a, b), (v, b, c), (v, c, a))]
    return Mesh(np.concatenate([col, np.array(tris)]), name="spike", kind="test")


def test_05_tilted_spike_with_a_flat_ring_is_an_island():
    rep, r = rules(spike_on_a_wall(), supports="off", orient_mode="asis")
    assert r["closed"]["status"] == "pass" and r["overhang"]["values"]["steep_mm2"] == 0
    assert r["islands"]["status"] == "fail" and r["islands"]["values"]["lowest_z_mm"] == 10


def test_bed_rules_judge_each_body():
    # A cube beside a lone pin: the pin's own 9 mm2 and its aspect decide, not the pair's combined footprint.
    _, r = rules(shapes.boxes((0, 20, 0, 20, 0, 20), (40, 43, 0, 3, 0, 40)), orient_mode="asis")
    assert r["bed_contact"]["status"] == "fail" and r["bed_contact"]["values"]["contact_mm2"] == pytest.approx(9)
    assert r["bed_contact"]["values"]["bodies_on_bed"] == 2
    assert r["tip_over"]["status"] == "fail" and r["tip_over"]["values"]["aspect"] == pytest.approx(13.33)


def test_brim_rings_each_contact_patch():
    # One body on two 2 x 2 feet 100 mm apart: a 1 mm brim is a ring around each foot, not the 102 mm square.
    _, r = rules(shapes.boxes((0, 2, 0, 2, 0, 5), (100, 102, 100, 102, 0, 5), (0, 102, 0, 102, 5, 10)),
                 orient_mode="asis", brim_mm=1)
    b = r["bed_contact"]["values"]
    assert b["contact_mm2"] == pytest.approx(8) and b["brim_mm2"] == pytest.approx(2 * (16 - 4))
    assert r["bed_contact"]["status"] == "warn"


def test_nothing_on_the_bed_skips_warp():
    _, r = rules(shapes.sphere(10), "ABS", ENCLOSED, supports="off", orient_mode="asis")
    assert r["warp"]["status"] == "skip" and r["tip_over"]["status"] == "skip"


def test_printer_material_uses_check_rules():
    rep, r = rules(shapes.cube(30), "TPU")
    pm = r["printer_material"]
    assert pm["status"] == "fail" and pm["values"]["checks"]["direct drive for flexible"] == "fail"
    assert "direct drive" in pm["fix"] and rep["verdict"] == "will_fail"
    _, r = rules(shapes.cube(30), "TPU", slicing.PRINTERS["elegoo-centauri-carbon"])
    assert r["printer_material"]["values"]["checks"]["direct drive for flexible"] == "pass"


def test_supports_pass_with_a_note():
    rep, r = rules(shapes.mushroom(), supports="auto", orient_mode="asis")
    assert r["overhang"]["status"] == "pass" and "scar" in r["overhang"]["fix"] and "overhang" in rep["notes"]


def test_supports_that_reach_nothing_do_not_cure_an_island():
    # The ridge's sides are within PLA's overhang angle, so the support estimate puts nothing under it.
    rep, r = rules(shapes.ridge_arm(), supports="auto", orient_mode="asis")
    i = r["islands"]
    assert i["status"] == "warn" and i["values"]["support_volume_mm3"] == 0 and "preview" in i["fix"]
    assert "islands" not in rep["notes"]


def test_missing_file_and_resin_printer_exit_2(capsys, tmp_path):
    rc, out, err = run(capsys, "risk", str(tmp_path / "no-such.stl"))
    assert rc == 2 and "Traceback" not in out + err and err.startswith("ERROR:")
    path = str(pmesh.write_stl(tmp_path / "c.stl", shapes.cube(30)))
    rc, out, err = run(capsys, "risk", path, "--printer", "elegoo-mars-5-ultra")
    assert rc == 2 and err.startswith("ERROR:") and "Traceback" not in out + err


def test_cavity_is_neither_a_body_nor_an_island():
    _, r = rules(shapes.hollow_cube(), supports="off", orient_mode="asis")
    assert r["closed"]["status"] == "pass"
    assert r["floating_body"]["status"] == "pass" and r["floating_body"]["values"]["bodies"] == 1
    assert r["islands"]["status"] == "pass" and r["islands"]["values"]["count"] == 0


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


@pytest.mark.parametrize("span, status", [(15, "pass"), (30, "warn"), (60, "fail")])
def test_09_10_bridge_span(span, status):
    # The ceiling between the pillars is judged by the bridge rule alone: it is not an overhang or an island.
    rep, r = rules(shapes.arch(span), supports="off", orient_mode="asis")
    b = r["bridge"]
    assert b["status"] == status and b["values"]["longest_bridge_mm"] == pytest.approx(span, rel=0.05)
    assert r["overhang"]["status"] == "pass" and r["overhang"]["values"]["bridged_mm2"] == pytest.approx(span * 10)
    assert r["islands"]["status"] == "pass" and r["floating_body"]["status"] == "pass"
    assert ("bridge" in rep["fails"]) == (status == "fail") and rep["fails"] in ([], ["bridge"])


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
    _, r = rules(shapes.pin(), orient_mode="asis")
    assert r["tip_over"]["status"] == "pass" and r["tip_over"]["values"]["aspect"] == pytest.approx(42 / 20)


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
                      "fails", "warns", "notes", "seconds", "next"}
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
    rc, out, _ = run(capsys, "risk", path, "--supports", "off", "--orient", "asis", "--printer", "generic-marlin-220")
    assert rc == 3 and "WILL FAIL" in out.splitlines()[0]
    assert any(line.startswith("  FAIL: overhang") and "turn supports on" in line for line in out.splitlines())
    assert out.rstrip().splitlines()[-1].startswith("NEXT:")
    rc, out, _ = run(capsys, "risk", str(pmesh.write_stl(tmp_path / "c.stl", shapes.cube(30))), "--printer",
                     "generic-marlin-220")
    assert rc == 0 and "SHOULD PRINT" in out
    rc, out, _ = run(capsys, "risk", path, "--orient", "asis")
    assert rc == 0 and any(line.startswith("  NOTE: overhang:") and "scar" in line for line in out.splitlines())
    rc, _, err = run(capsys, "risk", path, "--material", "UNOBTAINIUM")
    assert rc == 2 and "UNOBTAINIUM" in err
    for brim in ("-1", "1e200", "nan"):
        rc, out, err = run(capsys, "risk", path, "--brim", brim, "--json")
        assert rc == 2 and "brim" in json.loads(out)["error"] and "Traceback" not in out + err


@pytest.mark.parametrize("supports", ["auto", "off"])   # past JUDGE_MAX_TRIANGLES off judges one, as auto does
def test_a_million_triangles_in_budget_and_the_skip_says_why(supports):
    m = pmesh.read_stl(pmesh.stl_bytes(shapes.terrain_tris(500)))
    t0 = time.perf_counter()
    rep, r = rules(m, supports=supports)
    assert rep["orientation"]["judged"] == 1
    elapsed = time.perf_counter() - t0
    assert len(m.tris) >= 1_000_000 and elapsed < BUDGET_S, f"risk on {len(m.tris)} triangles took {elapsed:.1f} s"
    assert r["thin_wall"]["status"] == "skip" and str(len(m.tris)) in r["thin_wall"]["values"]["reason"]
    assert r["bed_contact"]["values"]["contact_mm2"] == pytest.approx(80 * 60, abs=1)


@pytest.mark.parametrize("deg", [0, 30, 45, 70])
def test_tip_over_does_not_change_when_the_part_turns_about_z(deg):
    """#61 item 1: the base is measured on its narrowest rectangle, not an x-by-y box."""
    a = np.radians(deg)
    rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    tower = shapes.boxes((0, 10, 0, 10, 0, 50)).tris - [5, 5, 0]
    _, r = rules(Mesh(tower @ rz.T, name="tower", kind="test"), orient_mode="asis")
    t = r["tip_over"]
    assert t["status"] == "warn" and t["values"]["aspect"] == pytest.approx(5.0, abs=1e-3)


def test_narrowest_rectangle_cases():
    assert risk._rect(np.array([[0, 0], [10, 0], [10, 4], [0, 4], [5, 2]], float)) == pytest.approx((4, 10))
    assert risk._rect(np.array([[0, 0], [4, 3]], float)) == pytest.approx((0, 5))
    assert risk._rect(np.array([[1, 1], [1, 1]], float)) == (0.0, 0.0)
    diamond = np.array([[0, -5], [5, 0], [0, 5], [-5, 0]], float)
    assert risk._rect(diamond) == pytest.approx((50 ** 0.5, 50 ** 0.5))


def _turned(m, deg):
    a = np.radians(deg)
    rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    return Mesh(m.tris @ rz.T, name=m.name, kind="test")


def test_brim_and_warp_do_not_change_when_a_two_patch_part_turns():
    """An arch stands on two pillars: one body, two contact patches, each with its own brim ring."""
    def values(deg):
        _, r = rules(_turned(shapes.arch(30), deg), orient_mode="asis", brim_mm=3.0)
        return (r["bed_contact"]["values"]["brim_mm2"], r["warp"]["values"]["contact_diagonal_mm"],
                r["tip_over"]["values"]["aspect"])
    flat = values(0)
    assert flat[0] == pytest.approx(2 * (16 * 16 - 100))
    for deg in (25, 45, 80):
        assert values(deg) == pytest.approx(flat, abs=1e-3)


def test_a_triangular_base_is_measured_across_its_narrowest_side():
    """A right-triangle footprint with 10 mm legs: the narrowest rectangle is 7.07 x 14.14 (height onto the
    hypotenuse by the hypotenuse), where the old x-by-y box said 10 x 10."""
    m = shapes.prism_xz([(0, 0), (10, 0), (0, 10)], 50.0, "wedge")   # triangle in xz, 50 mm along y
    up = shapes.outward(m.tris[:, :, [0, 2, 1]], "wedge")   # stand it up: the triangle is now in xy
    _, r = rules(up, orient_mode="asis")
    assert r["tip_over"]["values"]["base_mm"] == pytest.approx(50 ** 0.5, abs=0.01)   # the report rounds to 0.01


def test_small_layer_counts_no_support_time_with_supports_off():
    """#95: the settings turn supports on wherever the orientation needs them, so with supports off the support
    time must be left out by small_layer itself. The mushroom's cap needs supports as drawn."""
    m = shapes.mushroom()
    off = {r["rule"]: r for r in risk.report(m, GENERIC, "PLA", "off", orient_mode="asis")["rules"]}["small_layer"]
    on = {r["rule"]: r for r in risk.report(m, GENERIC, "PLA", "auto", orient_mode="asis")["rules"]}["small_layer"]
    cand = orient.evaluate(m, np.array([0.0, 0.0, -1.0]), GENERIC, materials.get("PLA"))
    assert cand.needs_support and cand.support_volume_mm3 > 0
    bare = optimize.settings_for("quality", GENERIC, materials.get("PLA"), cand.mesh, cand, turned=cand.mesh)
    assert estimate.supports_on(bare)          # the settings alone would count support time
    e = estimate.estimate(cand.mesh, bare, GENERIC, materials.get("PLA"))
    assert off["values"]["fastest_layer_s"] == pytest.approx(round(e["smallest_layer_seconds"], 2))
    # Settings that say supports are off leave the support volume out on their own too.
    e2 = estimate.estimate(cand.mesh, bare | {"supports": "off"}, GENERIC, materials.get("PLA"),
                           cand.support_volume_mm3, cand.support_contact_mm2)
    assert e2["smallest_layer_seconds"] == e["smallest_layer_seconds"]
    assert off["values"]["fastest_layer_s"] < on["values"]["fastest_layer_s"]


@pytest.mark.parametrize("supports", ["off", "auto", "on"])
def test_small_layer_is_the_same_for_every_supports_setting_when_none_are_needed(supports):
    """#96 review r1 F2: the pyramid arm needs no supports as drawn, so the setting cannot move small_layer;
    the mushroom needs them, and auto and on (the same here) give the same value."""
    def fastest(m, sup):
        rules = risk.report(m, GENERIC, "PLA", sup, orient_mode="asis")["rules"]
        return {r["rule"]: r for r in rules}["small_layer"]["values"]["fastest_layer_s"]
    assert fastest(shapes.pyramid_arm(), supports) == fastest(shapes.pyramid_arm(), "auto")
    if supports != "off":
        assert fastest(shapes.mushroom(), supports) == fastest(shapes.mushroom(), "auto")


@pytest.mark.parametrize("deg", [52, 70])
def test_orient_best_with_supports_off_judges_the_planners_first_few(deg):
    """#61 item 4: the planner ranks a chamfer by support cost, which is nothing with supports off, and its first
    pick leaves the chamfer hanging. The rules judge its first few and print the one that should print."""
    m = shapes.chamfer(deg)
    first = orient.rank(m, GENERIC, materials.get("PLA"), "quality")[0]
    assert risk.report(first.mesh, GENERIC, "PLA", "off", orient_mode="asis")["verdict"] == "at_risk"
    rep = risk.report(m, GENERIC, "PLA", "off", orient_mode="best")
    assert rep["verdict"] == "should_print" and 1 < rep["orientation"]["judged"] <= risk.JUDGE_TOP
    on = risk.report(m, GENERIC, "PLA", "auto", orient_mode="best")
    assert on["orientation"]["judged"] == 1 and on["orientation"]["down_vector"] == first.summary()["down_vector"]
    assert risk.report(m, GENERIC, "PLA", "off", orient_mode="asis")["orientation"]["judged"] == 1


@pytest.mark.parametrize("statuses, picked, judged", [
    (["warn"] * 7, 0, risk.JUDGE_TOP),            # all tie: the planner's first, after judging the first five
    (["warn", "fail", "pass", "pass"], 2, 3),     # the first that should print ends the judging
    (["fail", "warn", "warn", "fail", "warn"], 1, risk.JUDGE_TOP),   # fewest fails, then the planner's order
    (["pass"], 0, 1),                             # the planner's first should print: nothing else is judged
])
def test_judging_keeps_the_planners_order_on_ties(monkeypatch, statuses, picked, judged):
    ranked = orient.rank(shapes.chamfer(52), GENERIC, materials.get("PLA"), "quality")
    assert len(ranked) > risk.JUDGE_TOP
    seen = []

    def judge(m, cand, *a):
        seen.append(cand)
        i = next(k for k, c in enumerate(ranked) if c is cand)
        return [{"rule": "x", "status": statuses[i] if i < len(statuses) else "warn", "fix": ""}]

    monkeypatch.setattr(orient, "rank", lambda *a, **k: ranked)
    monkeypatch.setattr(risk, "_judge", judge)
    rep = risk.report(shapes.chamfer(52), GENERIC, "PLA", "off", orient_mode="best")
    assert rep["orientation"]["judged"] == judged == len(seen)
    assert rep["orientation"]["down_vector"] == ranked[picked].summary()["down_vector"]


def test_judging_five_with_the_wall_test_running_is_in_budget():
    """#94 review r1 F1: just under orient.THIN_MAX_TRIANGLES the wall test runs on each orientation judged."""
    m = shapes.sphere(40, 310, 316)
    assert len(m.tris) <= orient.THIN_MAX_TRIANGLES
    t0 = time.perf_counter()
    rep, r = rules(m, supports="off")
    elapsed = time.perf_counter() - t0
    assert rep["orientation"]["judged"] == risk.JUDGE_TOP and r["thin_wall"]["status"] != "skip"
    assert elapsed < BUDGET_S, f"risk on {len(m.tris)} triangles took {elapsed:.1f} s"


def test_an_orientation_that_does_not_fit_is_never_picked(monkeypatch):
    """#94 review r1 F2: the planner's first fits and fails two rules; a later one fails only fits. Turning the
    part is the fix, so the fitting one stays, and the one that does not fit is not judged."""
    ranked = orient.rank(shapes.chamfer(52), GENERIC, materials.get("PLA"), "quality")
    ranked[1].fits = False
    seen = []

    def judge(m, cand, *a):
        seen.append(cand)
        bad = 1 if cand is ranked[1] else 2
        return [{"rule": f"x{k}", "status": "fail", "fix": ""} for k in range(bad)]

    monkeypatch.setattr(orient, "rank", lambda *a, **k: ranked)
    monkeypatch.setattr(risk, "_judge", judge)
    rep = risk.report(shapes.chamfer(52), GENERIC, "PLA", "off", orient_mode="best")
    assert ranked[1] not in seen and rep["orientation"]["judged"] == risk.JUDGE_TOP - 1
    assert rep["orientation"]["down_vector"] == ranked[0].summary()["down_vector"]
