"""gantrel-printer dfm: the slice 6b1 case table, one test per row, meshes built in code."""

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


def box_tray(hole: bool = False, w: float = 60, d: float = 40, h: float = 20) -> Mesh:
    """tray(w, d, h, 2) with no draft, built by boxes; with hole, a 10 x 2 x 6 hole through one long wall."""
    x0, x1, _, _, z0, z1 = HOLE
    front = [(0, x0, 0, 2, 0, h), (x1, w, 0, 2, 0, h), (x0, x1, 0, 2, 0, z0), (x0, x1, 0, 2, z1, h)] if hole \
        else [(0, w, 0, 2, 0, h)]
    return shapes.boxes((0, w, 0, d, 0, 2), *front, (0, w, d - 2, d, 0, h), (0, 2, 0, d, 0, h),
                        (w - 2, w, 0, d, 0, h), name="box-tray")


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
    assert [(k, x["status"]) for k, x in r.items()] == [("closed", "pass"), ("draft", "pass"), ("undercut", "pass")]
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
    rep, _ = rules(box_tray(hole=True), "auto")
    assert rep["pull"] == "z" and set(rep["tried"]) == {"x", "y", "z"}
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
    assert r["undercut"]["status"] == "skip" and r["undercut"]["values"]["reason"] == dfm.OPEN


def test_12_same_report_twice():
    assert dfm.to_json(dfm.report(box_tray(hole=True))) == dfm.to_json(dfm.report(box_tray(hole=True)))


@pytest.mark.parametrize("make, code", [(lambda: shapes.tray(60, 40, 20, 2, 2), 0), (box_tray, 3)])
def test_13_cli_text_and_json(make, code, capsys, tmp_path):
    stl = str(pmesh.write_stl(tmp_path / "t.stl", make()))
    rc, out, _ = run(capsys, "dfm", stl, "--json")
    rep = json.loads(out)
    assert rc == code and rep["next"] == cli.DFM_NEXT[rep["verdict"]]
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
    assert r["undercut"]["status"] == "skip" and r["undercut"]["values"]["reason"] == dfm.TOO_BIG
    assert r["draft"]["status"] in ("pass", "warn", "fail")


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
