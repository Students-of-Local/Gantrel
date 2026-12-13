"""Finishing, coloring and exporting must refer to the same checked part."""
import shutil
from pathlib import Path

import pytest

from smoothstone import cad, cli, config, scad
from smoothstone.job import Job


def test_changed_source_invalidates_every_consumer(tmp_path, monkeypatch):
    if not config.find_openscad():
        pytest.skip("OpenSCAD required")
    job = Job(tmp_path / "job")
    root = tmp_path / "recipes"
    shutil.copytree(Path(__file__).parents[1] / "recipes" / "_demo", root / "_demo")
    monkeypatch.setenv("STONE_JOB", str(job.root))
    monkeypatch.setenv("STONE_RECIPES", str(root))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    for command in [["new", "a plate"], ["set", "_demo"], ["build"], ["done"]]:
        text, code = cli.run(command)
        assert code == 0, text
    assert cad.parts(job) == [(job.build_dir / "part.stl", "_demo")]
    final = job.root / "_demo.stl"
    original = final.read_bytes()
    (root / "_demo" / "recipe.scad").write_text("cube(3);")
    assert not scad.matches_plan(job, job.plan())
    with pytest.raises(cad.Failed):
        cad.parts(job)
    for command in ["done", "colors"]:
        text, code = cli.run([command])
        assert code and "NEXT: stone build" in text, text
    assert final.read_bytes() == original


@pytest.mark.parametrize("holes,axis", [("ends", "w"), ("top_bottom", "d")])
def test_plate_repair_keeps_the_requested_cutouts(tmp_path, monkeypatch, openscad, holes, axis):
    import trimesh

    job = Job(tmp_path / "job")
    monkeypatch.setenv("STONE_JOB", str(job.root))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    assert cli.run(["new", "arcade buttons"])[1] == 0
    settings = ["cutouts=4", "cut_shape=round", "cut_w=22", "w=128", "d=38"]
    if holes == "top_bottom":
        settings = ["cutouts=1", "cut_shape=round", "cut_w=22", "w=60", "d=38"]
    assert cli.run(["set", "panel", "holes=" + holes, *settings])[1] == 0
    text, code = cli.run(["build"])
    assert code and f"NEXT: stone set {axis}=" in text, text
    assert cli.run(text.split("NEXT: stone ")[-1].split())[1] == 0
    text, code = cli.run(["build"])
    assert code == 0, text
    mesh = trimesh.load(job.root / "panel.stl")
    section = mesh.section(plane_normal=[0, 0, 1], plane_origin=[0, 0, 1])
    assert len(section.discrete) == 3 + job.plan()["params"]["cutouts"]
