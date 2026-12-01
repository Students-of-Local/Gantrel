"""gantrel-printer dfm: the slice 6b1 and 6b2 case tables, one test per row, meshes built in code."""

import json
import time

import numpy as np
import pytest

import shapes
from gantrel_printer import cli
from gantrel_printer.plan import dfm, mesh as pmesh
from gantrel_printer.plan.mesh import Mesh

BUDGET_S = 10   # SPEC 6b1 case 15: a 150k-triangle part on CI
OUTER_SIDES, INNER_SIDES = 2 * (60 + 40) * 20, 2 * (56 + 36) * 18
HOLE = (25, 35, 0, 2, 8, 14)   # 10 x 2 x 6 through the long wall at y = 0
WALL_RULES = ("wall", "thick", "rib")


def box_tray(hole: bool = False, w: float = 60, d: float = 40, h: float = 20, extra: tuple = ()) -> Mesh:
    """tray(w, d, h, 2) with no draft, built by boxes; with hole, a 10 x 2 x 6 hole through one long wall; extra
    boxes join it (a post or a rib)."""
    x0, x1, _, _, z0, z1 = HOLE
    front = [(0, x0, 0, 2, 0, h), (x1, w, 0, 2, 0, h), (x0, x1, 0, 2, 0, z0), (x0, x1, 0, 2, z1, h)] if hole \
        else [(0, w, 0, 2, 0, h)]
    return shapes.boxes((0, w, 0, d, 0, 2), *front, (0, w, d - 2, d, 0, h), (0, 2, 0, d, 0, h),
                        (w - 2, w, 0, d, 0, h), *extra, name="box-tray")


def rules(m, pull="z"):
    rep = dfm.report(m, pull)
    return rep, {r["rule"]: r for r in rep["rules"]}


def run(capsys, *argv):
    rc = cli.main(list(argv))
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def test_01_drafted_tray_is_ready():
    t = shapes.tray(60, 40, 20, 2, 2)
    assert t.watertight()["watertight"] and t.volume > 0
    rep, r = rules(t)
    assert [(k, x["status"]) for k, x in r.items()] == [("closed", "pass"), ("draft", "pass"), ("undercut", "pass"),
                                                        ("wall", "pass"), ("thick", "pass"), ("rib", "pass")]
    assert rep["verdict"] == "ready" and r["draft"]["values"]["min_draft_deg"] == pytest.approx(2, abs=0.01)


def test_02_box_tray_fails_draft_on_every_side():
    rep, r = rules(box_tray())
    assert r["draft"]["status"] == "fail" and rep["verdict"] == "needs_changes"
    assert r["draft"]["values"]["area_under_fail_mm2"] == OUTER_SIDES + INNER_SIDES


def test_03_shallow_draft_warns():
    rep, r = rules(shapes.tray(60, 40, 20, 2, 0.75))
    assert r["draft"]["status"] == "warn" and rep["verdict"] == "at_risk"


def test_04_hole_through_a_wall_is_an_undercut():
    _, r = rules(box_tray(hole=True))
    u = r["undercut"]
    assert u["status"] == "fail" and u["values"]["area_mm2"] == pytest.approx(40, rel=0.25)
    x0, x1, y0, y1, z0, z1 = HOLE
    assert u["values"]["at"] and all(x0 <= x <= x1 and y0 <= y <= y1 and z0 <= z <= z1 for x, y, z in u["values"]["at"])


def test_05_pull_x_finds_more_undercut():
    _, z = rules(box_tray(hole=True))
    _, x = rules(box_tray(hole=True), "x")
    assert x["undercut"]["status"] == "fail"
    assert x["undercut"]["values"]["area_mm2"] > z["undercut"]["values"]["area_mm2"]


def test_06_auto_picks_z():
    rep, r = rules(box_tray(hole=True), "auto")
    assert rep["pull"] == "z" and set(rep["tried"]) == {"x", "y", "z"} and r["rib"]["status"] == "pass"
    # Deep and narrow: y has more undercut but less low draft than z, so the undercut area must decide first.
    rep, _ = rules(box_tray(hole=True, d=10, h=40), "auto")
    t = rep["tried"]
    assert t["z"]["undercut_mm2"] < t["y"]["undercut_mm2"] and t["z"]["low_draft_mm2"] > t["y"]["low_draft_mm2"]
    assert rep["pull"] == "z" and t["z"]["fails"] == t["y"]["fails"]


def test_07_closed_cavity_is_an_undercut():
    _, r = rules(shapes.hollow_cube())
    assert r["undercut"]["status"] == "fail"


def test_08_sphere_passes():
    _, r = rules(shapes.sphere())
    assert r["draft"]["status"] == "pass" and r["undercut"]["status"] == "pass"
    rep, _ = rules(shapes.cube(), "auto")        # every count ties, so the order z, x, y decides
    assert rep["pull"] == "z" and len({json.dumps(v) for v in rep["tried"].values()}) == 1


def test_09_mushroom_has_no_undercut_but_no_draft():
    _, r = rules(shapes.mushroom())
    assert r["undercut"]["status"] == "pass" and r["draft"]["status"] == "fail"
    assert r["draft"]["values"]["area_under_fail_mm2"] == 4 * 10 * 20 + 4 * 30 * 5


def test_10_turned_tray_pulls_along_y():
    up_y = shapes.tray(60, 40, 20, 2, 2).transformed(np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float))
    rep, r = rules(up_y, "y")
    base, b = rules(shapes.tray(60, 40, 20, 2, 2))
    assert rep["verdict"] == base["verdict"] and [(k, x["status"]) for k, x in r.items()] == \
        [(k, x["status"]) for k, x in b.items()]
    assert rules(up_y, "auto")[0]["pull"] == "y"


def test_11_open_tray_skips_undercut():
    t = shapes.tray(60, 40, 20, 2, 2)
    _, r = rules(Mesh(t.tris[1:], name="open"))
    assert r["closed"]["status"] == "fail" and r["draft"]["status"] == "pass"
    assert all(r[k]["status"] == "skip" and r[k]["values"]["reason"] == dfm.OPEN for k in WALL_RULES + ("undercut",))
    assert r["closed"]["values"]["shells_reason"] == dfm.OPEN and r["closed"]["values"]["overlapping_shells"] is None


def test_12_same_report_twice():
    assert dfm.to_json(dfm.report(box_tray(hole=True))) == dfm.to_json(dfm.report(box_tray(hole=True)))


@pytest.mark.parametrize("make, code", [(lambda: shapes.tray(60, 40, 20, 2, 2), 0), (box_tray, 3)])
def test_13_cli_text_and_json(make, code, capsys, tmp_path):
    stl = str(pmesh.write_stl(tmp_path / "t.stl", make()))
    rc, out, _ = run(capsys, "dfm", stl, "--json")
    rep = json.loads(out)
    assert rc == code and rep["next"] == cli.DFM_NEXT[rep["verdict"]]
    assert not any(r["status"] == "skip" for r in rep["rules"])
    rc, text, _ = run(capsys, "dfm", stl)
    assert rc == code and "NEXT:" in text
    assert all(r["fix"] in text for r in rep["rules"] if r["status"] == "fail")


def test_14_bad_input_exits_2(capsys, tmp_path):
    stl = str(pmesh.write_stl(tmp_path / "t.stl", shapes.cube()))
    for argv in ([str(tmp_path / "no-such.stl")], [stl, "--pull", "w"]):
        rc, out, err = run(capsys, "dfm", *argv, "--json")
        assert rc == 2 and set(json.loads(out)) == {"error", "fix", "next"} and "Traceback" not in out + err
        rc, out, err = run(capsys, "dfm", *argv)
        assert rc == 2 and err.startswith("ERROR:") and out == ""


def test_15_150k_triangles_in_budget():
    m = Mesh(shapes.terrain_tris(193), name="terrain")
    t0 = time.perf_counter()
    _, r = rules(m)
    elapsed = time.perf_counter() - t0
    assert len(m.tris) >= 150_000 and r["closed"]["status"] == "pass" and r["undercut"]["status"] != "skip"
    assert elapsed < BUDGET_S, f"dfm on {len(m.tris)} triangles took {elapsed:.1f} s"


def test_16_too_many_triangles_skips_undercut():
    _, r = rules(Mesh(shapes.terrain_tris(250), name="terrain"))
    assert all(r[k]["status"] == "skip" and r[k]["values"]["reason"] == dfm.TOO_BIG for k in WALL_RULES + ("undercut",))
    assert r["draft"]["status"] in ("pass", "warn", "fail")


def test_16b_ready_with_rules_skipped_says_which(monkeypatch, capsys, tmp_path):
    """Review r1 F7: over MAX_TRIANGLES a drafted tray is ready on closed and draft alone, so NEXT names the rules
    nothing measured and why."""
    monkeypatch.setattr(dfm, "MAX_TRIANGLES", 10)
    stl = str(pmesh.write_stl(tmp_path / "t.stl", shapes.tray(60, 40, 20, 2, 2)))
    rc, out, _ = run(capsys, "dfm", stl, "--json")
    rep = json.loads(out)
    assert rc == 0 and rep["verdict"] == "ready"
    assert rep["next"] == ("No problems found in closed (edges and volume), draft, but the closed test for "
                           f"overlapping bodies, undercut, wall, thick, rib went unchecked ({dfm.TOO_BIG}); say so "
                           "and let the molder's own review decide")   # #85 review r1 F3: closed is not both
    rc, text, _ = run(capsys, "dfm", stl)
    assert rc == 0 and f"NEXT: {rep['next']}" in text
    stl = str(pmesh.write_stl(tmp_path / "b.stl", box_tray()))    # fails draft: the usual next
    rc, out, _ = run(capsys, "dfm", stl, "--json")
    assert rc == 3 and json.loads(out)["next"] == cli.DFM_NEXT["needs_changes"]


def test_16c_ready_with_only_the_wall_rules_skipped_names_what_passed(monkeypatch, capsys, tmp_path):
    """#83 review r2 F2: undercut ran and passed, so the next line says so beside the skipped wall rules."""
    monkeypatch.setattr(dfm, "RIB_DRAFT_DEG", 91.0)
    monkeypatch.setattr(dfm, "RIB_CROSS", np.inf)
    monkeypatch.setattr(dfm, "_escape", lambda m, axis, pts: np.ones(len(pts), int))
    monkeypatch.setattr(dfm, "_enclosed", lambda m, axis, pts: np.ones(len(pts), bool))
    stl = str(pmesh.write_stl(tmp_path / "t.stl", shapes.tray(60, 40, 20, 2, 2)))
    rc, out, _ = run(capsys, "dfm", stl, "--json")
    rep = json.loads(out)
    assert rc == 0 and rep["verdict"] == "ready"
    assert rep["next"] == (f"No problems found in closed, draft, undercut, but wall, thick, rib went unchecked "
                           f"({dfm.NO_WALL}); say so and let the molder's own review decide")


def test_02b_a_finely_meshed_wall_still_needs_draft():
    """Review r1 F1: cut every face into 0.25 mm bands along z; no triangle spans DRAFT_DEPTH_MM, the walls do."""
    bands = [(0, 2, 0, 2, k / 4, (k + 1) / 4) for k in range(80)]
    m = shapes.boxes((0, 60, 0, 40, 0, 2), (0, 60, 0, 2, 0, 20), (0, 60, 38, 40, 0, 20), (0, 2, 0, 40, 0, 20),
                     (58, 60, 0, 40, 0, 20), *bands, name="banded")
    assert np.ptp(m.tris[:, :, 2], axis=1).max() < dfm.DRAFT_DEPTH_MM
    rep, by = rules(m)
    assert by["draft"]["status"] == "fail" and rep["verdict"] == "needs_changes"
    assert by["draft"]["values"]["area_under_fail_mm2"] == pytest.approx(OUTER_SIDES + INNER_SIDES)


def test_11b_faces_wound_inward_are_not_closed():
    """Review r1 F4: a patch wound the wrong way, or a whole part inside out, would read as undercuts."""
    cube = shapes.cube()
    patch = cube.tris.copy()
    patch[:2] = patch[:2][:, [0, 2, 1]]
    for m in (Mesh(patch, name="patch", kind="test"), pmesh.inside_out(cube)):
        rep, by = rules(m)
        assert by["closed"]["status"] == "fail"
        assert by["undercut"]["status"] == "skip"
    assert rules(Mesh(patch, name="patch", kind="test"))[1]["closed"]["values"]["flipped_edges"] > 0


def test_04b_two_undercuts_both_show_in_at():
    """Review r1 F3: the spots to fix come from every undercut, not the first one in sort order."""
    walls = [(0, 5, 0, 2, 0, 20), (15, 45, 0, 2, 0, 20), (55, 60, 0, 2, 0, 20),
             (5, 15, 0, 2, 0, 8), (5, 15, 0, 2, 14, 20), (45, 55, 0, 2, 0, 8), (45, 55, 0, 2, 14, 20)]
    m = shapes.boxes((0, 60, 0, 40, 0, 2), *walls, (0, 60, 38, 40, 0, 20), (0, 2, 0, 40, 0, 20),
                     (58, 60, 0, 40, 0, 20), name="two-holes")
    at = rules(m)[1]["undercut"]["values"]["at"]
    assert any(p[0] < 20 for p in at) and any(p[0] > 40 for p in at)


def test_06b_low_draft_area_breaks_a_tie():
    """Review r1 F6: a 40 x 10 x 20 block fails draft once on every axis with no undercut; y leaves the least
    low-draft area (1200 mm2 against 2000 on z and 2400 on x)."""
    rep = dfm.report(shapes.boxes((0, 40, 0, 10, 0, 20)), "auto")
    assert rep["pull"] == "y"
    assert {k: v["low_draft_mm2"] for k, v in rep["tried"].items()} == {"x": 2400, "y": 1200, "z": 2000}


def test_08b_a_fine_sphere_parted_at_its_widest_point_needs_no_draft():
    """Review r2 F7: R 40 mm in 0.5 degree rings; the faces by the equator lean both ways, a parting band."""
    m = shapes.sphere(40, rings=360, sides=64)
    _, r = rules(m)
    assert r["draft"]["status"] == "pass", r["draft"]["values"]
    assert r["draft"]["values"]["min_draft_deg"] >= dfm.DRAFT_WARN_DEG - 0.5


def test_02c_a_finely_meshed_drafted_wall_reports_its_draft():
    """Review r2 F8: walls cut into bands under 0.5 mm along z still give min_draft_deg."""
    t = shapes.tray(60, 40, 20, 2, 2)
    _, r = rules(Mesh(_banded(t.tris), name="banded-tray", kind="test"))
    assert r["draft"]["status"] == "pass"
    assert r["draft"]["values"]["min_draft_deg"] == pytest.approx(2.0, abs=0.01)


def _banded(tris: np.ndarray, step: float = 0.45) -> np.ndarray:
    """Split triangles in half across their longest edge, all at once, until none spans step mm along z."""
    done = []
    while len(tris):
        tall = np.ptp(tris[:, :, 2], axis=1) >= step
        done.append(tris[~tall])
        t = tris[tall]
        i = np.argmax(np.linalg.norm(t - np.roll(t, -1, axis=1), axis=2), axis=1)   # edge i runs i to i + 1
        k = np.arange(len(t))
        a, b, c = t[k, i], t[k, (i + 1) % 3], t[k, (i + 2) % 3]
        mid = (a + b) / 2
        tris = np.concatenate([np.stack([a, mid, c], 1), np.stack([mid, b, c], 1)])
    return np.concatenate(done)


def test_08c_a_flat_wall_between_leaning_faces_still_counts():
    """A side that leans 0.3 degrees out, runs straight up 10 mm, then leans back in: the leaning faces are a
    parting band, the straight 10 x 20 mm2 between them is a wall with no draft."""
    m = shapes.prism_xz([(0, 0), (10, 0), (10.02, 4), (10.02, 14), (10, 18), (0, 18)], 20)
    _, r = rules(m)
    assert r["draft"]["status"] == "fail"
    assert r["draft"]["values"]["area_under_fail_mm2"] > 360 + 200


def test_w01_drafted_tray_has_a_2_mm_wall_and_no_ribs():
    """SPEC 6b2 case 1. The inward ray caps the ball, whose sampled q points alone read about 3 percent thick."""
    _, r = rules(shapes.tray(60, 40, 20, 2, 2))
    assert [r[k]["status"] for k in WALL_RULES] == ["pass", "pass", "pass"]
    assert r["wall"]["values"]["nominal_mm"] == pytest.approx(2, abs=0.02)
    assert r["rib"]["values"]["note"] == "no ribs found" and r["rib"]["values"]["ribs"] == 0


def test_w02_thin_or_thick_wall_warns():
    for wall in (0.8, 5):
        rep, r = rules(shapes.tray(60, 40, 20, wall, 2))
        assert r["wall"]["status"] == "warn" and r["wall"]["values"]["nominal_mm"] == pytest.approx(wall, rel=0.05)
        assert rep["verdict"] == "at_risk"


def test_w03_a_solid_post_is_a_thick_rib():
    """A 6 x 6 post from the floor to the rim: the air round it all leaves upward, so it is a rib (rule 2). Near
    its corners the side faces hold the ball under 4 mm, so the 6 mm inward ray is not straight across and those
    samples count as wall; the rest read about 2.6 x the wall. The ball reads no thicker than 6, so `thick` never
    sees it."""
    _, r = rules(box_tray(extra=((27, 33, 17, 23, 2, 20),)))
    assert r["rib"]["status"] == "warn" and r["rib"]["values"]["ratio"] == pytest.approx(2.6, rel=0.1)
    assert r["thick"]["status"] == "pass"


PAD = (20, 40, 10, 30, -4, 2)   # a 20 x 20 pad under the floor: 6 mm of solid where the wall is 2


def test_w03b_a_thick_floor_pad_is_a_thick_section():
    _, r = rules(box_tray(extra=(PAD[:4] + (-4, 0),)))
    x0, x1, y0, y1, z0, z1 = PAD
    assert r["thick"]["status"] == "warn" and r["rib"]["values"]["note"] == "no ribs found"
    assert r["thick"]["values"]["at"]
    assert all(x0 <= x <= x1 and y0 <= y <= y1 and z0 <= z <= z1 for x, y, z in r["thick"]["values"]["at"])


@pytest.mark.parametrize("t, status, ratio", [(1, "pass", 0.5), (2, "warn", 1.0)])
def test_w04_w05_rib_across_the_tray(t, status, ratio):
    """A rib t mm thick across the inside, from the floor to 2 mm under the rim."""
    _, r = rules(box_tray(extra=((30 - t / 2, 30 + t / 2, 2, 38, 2, 18),)))
    assert r["rib"]["status"] == status and r["rib"]["values"]["ratio"] == pytest.approx(ratio, rel=0.1)
    assert r["wall"]["values"]["nominal_mm"] == pytest.approx(2, abs=0.02)


def test_w06_a_solid_cube_has_no_wall():
    """The ball touching a face is held in by the side faces, so the nominal reads near 5.9, not 20; the cube's
    sides have no draft, so draft fails too."""
    rep, r = rules(shapes.cube(20))
    assert r["wall"]["status"] == "warn" and r["wall"]["values"]["nominal_mm"] > dfm.WALL_MAX_MM
    assert r["thick"]["status"] == "warn" and r["draft"]["status"] == "fail" and rep["verdict"] == "needs_changes"


def test_w07_a_rib_standing_on_a_plate_is_a_rib():
    """A 1 mm rib on a 2 mm plate: the air on both of its sides leaves upward, so one mold half forms it."""
    _, r = rules(shapes.boxes((0, 60, 0, 40, 0, 2), (29.5, 30.5, 0, 40, 2, 12), name="plate-rib"))
    assert r["rib"]["status"] == "pass" and r["rib"]["values"]["ribs"] > 0
    assert r["rib"]["values"]["ratio"] == pytest.approx(0.5, rel=0.1)


U_TRAY = ((0, 60, 0, 20, 0, 2), (0, 20, 0, 40, 0, 2), (40, 60, 0, 40, 0, 2),          # floor around a 20 x 20 notch
          (0, 60, 0, 2, 0, 20), (0, 2, 0, 40, 0, 20), (58, 60, 0, 40, 0, 20),         # front, left and right walls
          (0, 20, 38, 40, 0, 20), (40, 60, 38, 40, 0, 20),                            # the back, either side
          (18, 20, 18, 40, 0, 20), (40, 42, 18, 40, 0, 20), (18, 42, 18, 20, 0, 20))  # the notch walls


def test_w07b_the_walls_round_a_notch_are_walls():
    """Review r1 F6: a U-shaped tray. A ray across the notch hits the other leg and a ray across the cavity hits
    the far wall, yet the core forms one face of each notch wall and the cavity the other, so neither is a rib."""
    _, r = rules(shapes.boxes(*U_TRAY, name="u-tray"))
    assert r["rib"]["status"] == "pass" and r["rib"]["values"]["note"] == "no ribs found"
    assert r["wall"]["values"]["nominal_mm"] == pytest.approx(2, abs=0.02)


FLANGE = (0, 80, 0, 60, 0, 2)   # a base plate 10 mm wider than the tray on every side


def test_w07d_a_tray_on_a_wider_flange_has_walls_not_ribs():
    """#83 review r2 architect F1: the air in the tray and the air past its wall, over the flange, both leave
    upward, but only the tray's is walled in on every side, so the wall is wall."""
    tray = [(x0 + 10, x1 + 10, y0 + 10, y1 + 10, z0 + 2, z1 + 2) for x0, x1, y0, y1, z0, z1 in
            ((0, 60, 0, 40, 0, 2), (0, 60, 0, 2, 0, 20), (0, 60, 38, 40, 0, 20), (0, 2, 0, 40, 0, 20),
             (58, 60, 0, 40, 0, 20))]
    _, r = rules(shapes.boxes(FLANGE, *tray, name="flange-tray"))
    assert r["rib"]["values"]["note"] == "no ribs found"
    _, r = rules(shapes.boxes(FLANGE, *tray, (39.5, 40.5, 12, 48, 4, 20), name="flange-tray-rib"))
    assert r["rib"]["status"] == "pass" and r["rib"]["values"]["ratio"] == pytest.approx(0.5, rel=0.1)
    u = [(x0 + 10, x1 + 10, y0 + 10, y1 + 10, z0 + 2, z1 + 2) for x0, x1, y0, y1, z0, z1 in U_TRAY]
    _, r = rules(shapes.boxes(FLANGE, *u, name="flange-u-tray"))   # rays across the notch hit both legs
    assert r["rib"]["values"]["note"] == "no ribs found"
    turn = np.radians(30)   # #85 review r1 F2: turned off the axes, the notch is open only along a diagonal ray
    rz = np.array([[np.cos(turn), -np.sin(turn), 0], [np.sin(turn), np.cos(turn), 0], [0, 0, 1]])
    _, r = rules(Mesh(tris=shapes.boxes(FLANGE, *u).tris @ rz.T, name="turned"))
    assert r["rib"]["values"]["note"] == "no ribs found"


def test_w07c_a_standing_plate_is_wall():
    """A lone 2 mm plate standing along the pull: the air on both sides is open up and down, so neither mold half
    alone forms it and it is no rib."""
    _, r = rules(shapes.boxes((0, 2, 0, 40, 0, 20), name="plate"))
    assert r["rib"]["values"]["note"] == "no ribs found"
    assert r["wall"]["values"]["nominal_mm"] == pytest.approx(2, abs=0.02)


def _cube(lo=(0, 0, 0), size: float = 20) -> np.ndarray:
    return shapes.cube(size).tris + np.asarray(lo, float)


def test_w08_overlapping_shells_are_not_closed():
    """SPEC 6b2 rule 8: two cube shells that overlap, not unioned."""
    rep, r = rules(Mesh(np.concatenate([_cube(), _cube((10, 10, 10))]), name="overlap", kind="test"))
    v = r["closed"]["values"]
    assert r["closed"]["status"] == "fail" and (v["overlapping_shells"], v["inside_out_shells"]) == (2, 0)
    assert r["closed"]["fix"] == "Union the bodies in the CAD program so the part is one closed surface"
    assert all(r[k]["status"] == "skip" and r[k]["values"]["reason"] == dfm.OVERLAP
               for k in WALL_RULES + ("undercut",))
    assert rep["verdict"] == "needs_changes"


@pytest.mark.parametrize("lo", [(0, 0, 30), (-5, -5, 30), (30, 0, 0)])
def test_w08b_separate_bodies_and_a_cavity_are_closed(lo):
    """Review r1 F3: a second cube straight above the first (its corners over the first's), offset, or beside
    it; and hollow_cube, whose cavity is wound inward inside its body."""
    for m in (Mesh(np.concatenate([_cube(), _cube(lo)]), name="two", kind="test"), shapes.hollow_cube()):
        v = rules(m)[1]["closed"]
        assert v["status"] == "pass" and (v["values"]["overlapping_shells"], v["values"]["inside_out_shells"]) == (0, 0)


def test_w08c_a_block_inside_two_crossed_bars_overlaps():
    """Review r1 F8: two bars crossed in a plus with a block at the crossing, none unioned. The block lies inside
    two bodies, which a parity count would read as outside."""
    bars = [shapes.boxes((0, 60, 20, 30, 0, 10)).tris, shapes.boxes((20, 30, 0, 50, 0, 10)).tris,
            shapes.boxes((22, 28, 22, 28, 2, 8)).tris]
    _, r = rules(Mesh(np.concatenate(bars), name="plus", kind="test"))
    assert r["closed"]["status"] == "fail" and r["closed"]["values"]["overlapping_shells"] == 3


def test_w08d_a_body_wound_inside_out_on_its_own_is_not_closed():
    """Review r1 F2: a cube beside a bigger one, wound inward but inside no body, reads as a cavity with nothing
    round it. Its edges agree and the total volume stays over 0, so only the winding catches it."""
    m = Mesh(np.concatenate([_cube(), _cube((30, 0, 0), 10)[:, [0, 2, 1]]]), name="inside-out", kind="test")
    rep, r = rules(m)
    v = r["closed"]["values"]
    assert r["closed"]["status"] == "fail" and (v["overlapping_shells"], v["inside_out_shells"]) == (0, 1)
    assert v["flipped_edges"] == 0 and v["volume_mm3"] > 0
    assert r["closed"]["fix"].startswith("Repair the mesh")
    assert r["undercut"]["values"]["reason"] == dfm.OVERLAP and rep["verdict"] == "needs_changes"


def test_w08e_many_shells_in_budget():
    """Review r1 F1: the shell test costs two vertical passes however many shells there are."""
    m = Mesh(np.concatenate([_cube((i % 40 * 3, i // 40 * 3, 0), 2) for i in range(2000)]), name="grid", kind="test")
    t = time.perf_counter()
    r = dfm.closed(m)
    assert time.perf_counter() - t < BUDGET_S and r["status"] == "pass", r["values"]


def test_w08f_over_max_triangles_the_bodies_are_not_tested(monkeypatch):
    """Over MAX_TRIANGLES the shell test does not run, as undercut and the wall rules skip there too."""
    monkeypatch.setattr(dfm, "MAX_TRIANGLES", 10)
    v = dfm.closed(Mesh(np.concatenate([_cube(), _cube((10, 10, 10))]), name="overlap", kind="test"))
    assert v["status"] == "pass" and v["values"]["shells_reason"] == dfm.TOO_BIG
    assert v["values"]["overlapping_shells"] is None and v["values"]["inside_out_shells"] is None


def test_w09_all_rib_samples_skip_the_wall_rules(monkeypatch):
    """With every sample a rib (rib draft over 90 degrees, any inward ray, all air leaving upward) there is no
    nominal wall."""
    monkeypatch.setattr(dfm, "RIB_DRAFT_DEG", 91.0)
    monkeypatch.setattr(dfm, "RIB_CROSS", np.inf)
    monkeypatch.setattr(dfm, "_escape", lambda m, axis, pts: np.ones(len(pts), int))
    out = dfm.walls(shapes.cube(), "z", None)
    assert [(x["rule"], x["status"], x["values"]["reason"]) for x in out] == \
        [(k, "skip", dfm.NO_WALL) for k in WALL_RULES]


U_OPEN = ((0, 60, 0, 40, 0, 2), (0, 60, 0, 2, 0, 20), (0, 60, 38, 40, 0, 20), (0, 2, 0, 40, 0, 20))   # open at x=60
LIP_TRAY = shapes.boxes((0, 80, 0, 60, 0, 2), (10, 70, 10, 12, 0, 20), (10, 70, 48, 50, 0, 20), (10, 12, 10, 50, 0, 20),
                        (68, 70, 10, 50, 0, 20), (5, 75, 5, 7, 0, 8), (5, 75, 53, 55, 0, 8), (5, 7, 5, 55, 0, 8),
                        (73, 75, 5, 55, 0, 8), name="lip-tray")
# A closed tray whose end wall at x 58 to 60 has a 10 x 8 mm hole through it (y 15 to 25, z 8 to 16).
END_HOLE = ((0, 60, 0, 40, 0, 2), (0, 60, 0, 2, 0, 20), (0, 60, 38, 40, 0, 20), (0, 2, 0, 40, 0, 20),
            (58, 60, 0, 15, 0, 20), (58, 60, 25, 40, 0, 20), (58, 60, 15, 25, 0, 8), (58, 60, 15, 25, 16, 20))


def _on_flange(boxes):
    """The boxes moved onto FLANGE, 10 mm in from its edges."""
    return [(x0 + 10, x1 + 10, y0 + 10, y1 + 10, z0 + 2, z1 + 2) for x0, x1, y0, y1, z0, z1 in boxes]


@pytest.mark.parametrize("part, ribs", [
    (shapes.boxes(*U_OPEN, (40, 41, 2, 38, 2, 12), name="u-divider"), 0),
    (shapes.boxes((0, 60, 0, 40, 0, 2), (0, 2, 0, 40, 0, 20), (58, 60, 0, 40, 0, 20), (0, 60, 38, 40, 0, 20),
                  (2, 58, 20, 21, 2, 12), name="u-divider-open-low-y"), 0),
    (LIP_TRAY, "some"),
    (shapes.boxes(FLANGE, *_on_flange(U_OPEN), name="u-open-on-flange"), "warn"),
    (shapes.boxes(FLANGE, *_on_flange(END_HOLE), name="flange-tray-end-hole"), "warn"),
])
def test_w07e_the_misses_the_docs_name(part, ribs):
    """#85 review r1 F1 and F4 and r2 P2-F1 (#86), listed under What it does not do in PRINTERS.md. The rib test
    asks whether rays across the pull hit the part, not which pocket of air a face is in, so a divider in a U-tray
    that runs along the open side reads as wall, and a tray wall inside a lip ring, or on a flange with an open
    side or a hole through a wall, reads as a rib. This pins today's answer; a pocket-based rib test should
    change it, and this test with it."""
    rib = next(r for r in dfm.report(part, "z")["rules"] if r["rule"] == "rib")
    assert (rib["values"]["ribs"] == 0) == (ribs == 0)
    if ribs == "warn":   # the symptom the docs name: whole walls read as ribs, so the ratio is about 1
        assert rib["status"] == "warn" and rib["values"]["ratio"] == pytest.approx(1.0, abs=0.05)
