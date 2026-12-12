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
