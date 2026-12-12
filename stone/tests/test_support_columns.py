"""Support extrusion must follow the same area cutoff as the report."""
import pytest
import trimesh

from smoothstone import fitted, gcode, recipes, supports


@pytest.mark.parametrize("large", [False, True])
def test_filtered_support_regions(large):
    mesh = trimesh.creation.box([6, 6, 2]).apply_translation([0, 0, 1])
    mesh += trimesh.creation.box([.55, .55, 1]).apply_translation([7, 0, 3.5])
    if large:
        mesh += trimesh.creation.box([3, 3, 1]).apply_translation([-7, 0, 3.5])
    report = supports.analyze(mesh, columns=True)
    assert report["needed"] == large
    assert {col[0] for col in report["_columns"]} == {r["root"] for r in report["regions"]}

    from smoothstone import toolpaths
    paths = toolpaths.generate(mesh, toolpaths.profile(), sup=report)
    extruded = paths.feature == gcode.FEATURES.index("support")
    assert bool(extruded.any()) == large
    if large:
        assert paths.p1[extruded, 0].max() < 0


def test_engineering_report_belongs_to_current_build(tmp_path):
    report = tmp_path / "engineering.json"
    report.write_text('{"product": "earlier"}')
    assert fitted.write(tmp_path, recipes.load("_demo"), {}, "") is None
    assert not report.exists()


def box(size, center):
    return trimesh.creation.box(size).apply_translation(center)


def test_fine_layers():
    mesh = box([5, 6, 1], [2.5, 3, .5]) + box([12, 6, 1], [6, 3, 1.5])
    rep = supports.analyze(mesh, layer=.05, columns=True)
    assert rep["_columns"] and all((rep["_grid"].x(c) >= 5).all() for _, _, _, c, _ in rep["_columns"])


@pytest.mark.parametrize("height", [1, 4])
def test_growing_tip(height):
    from smoothstone import slicer
    mesh = box([6, 6, height], [0, 0, height/2]) + box([.6, .5, .2], [8, 0, 2.1]) + box([1, .8, .2], [8, 0, 2.3])
    assert slicer.slice_mesh(mesh).floating[0]["rise"] == .4
    assert supports.analyze(mesh, columns=True)["_columns"]


@pytest.mark.parametrize("axis", [0, 1])
def test_short_bridge_runs_between_walls(axis):
    from smoothstone import toolpaths
    mesh = box([4, 40, 2], [-6, 0, 1]) + box([4, 40, 2], [6, 0, 1]) + box([16, 40, 2], [0, 0, 3])
    if axis:
        mesh.apply_transform(trimesh.transformations.rotation_matrix(1.5707963267948966, [0, 0, 1]))
    rep = supports.analyze(mesh, columns=True)
    assert not rep["needed"] and rep["bridges"][0]["span_mm"] == 8
    tp = toolpaths.generate(mesh, toolpaths.profile(), sup=rep)
    across = (tp.feature == gcode.FEATURES.index("bottom surface")) & (abs(tp.p1[:, 2] - 2.2) < .001)
    assert across.any() and (abs(tp.p1[across, 1-axis] - tp.p0[across, 1-axis]) < .001).all()


@pytest.mark.parametrize("width", [200.001, 200.04])
def test_fractional_oversize(width, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from unittest.mock import Mock
    path = tmp_path / "plate.stl"
    box([width, 10, 2], [0, 0, 1]).export(path)
    monkeypatch.setattr(supports.config, "bed", lambda _: [200]*3)
    out = Mock()
    supports.cmd(SimpleNamespace(file=str(path), material="PLA", layer=.2), Mock(), out)
    assert "does not fit" in out.fix.call_args.args[0]
