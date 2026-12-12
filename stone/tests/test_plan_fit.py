import sys
from contextvars import copy_context
from types import SimpleNamespace

import pytest

from smoothstone import catalog, recipes, scad
from smoothstone.job import Job, write_json


@pytest.mark.parametrize("face", ["-y", "+y", "-x", "+x"])
@pytest.mark.parametrize("span,offset,fits", [
    (6.999, 0, False), (7, 0, True), (7.001, 0.004, False), (7.01, 0.004, True),
])
def test_rounded_arm_stays_on_surface(face, span, offset, fits):
    along_x = face.endswith("y")
    mid = 20 + offset
    p = {"body": {"w": 50, "d": 50, "h": 10},
         "features": [{"name": "port", "face": "+x" if along_x else "-y",
                       "c": [49 if face.startswith("+") else 1, 9], "kind": "port", "size": [2, 2]}],
         "snap_catch": [{"feature": "port", "x" if along_x else "y": [mid - span / 2, mid + span / 2]}]}
    arms = catalog.snap_arms(p)
    assert bool(arms) == fits
    if arms:
        wall, u, *_ = arms[0]
        assert wall == face
        t = 50 - u if wall in ("+y", "-x") else u
        assert abs(t - mid) + 3.5 <= span / 2 + 1e-9


def test_catalog_context(tmp_path):
    write_json(tmp_path / "products" / "mine.json", {"slug": "mine"})
    ctx = copy_context()
    ctx.run(catalog.use_job, tmp_path)
    assert "mine" in ctx.run(catalog.job_products)
    assert "mine" not in catalog.job_products()


def test_checked_build_tracks_current_plan(tmp_path, monkeypatch):
    job = Job(tmp_path)
    job.build_dir.mkdir()
    job.save_plan("_demo", {"w": 55})
    job.update(passed=True)
    try:
        from smoothstone.cli import build_stamp
    except ModuleNotFoundError as exc:
        if exc.name != "smoothstone.cli":
            raise

        def build_stamp(job, recipe, given):
            return {"recipe": recipe.name, "params": recipe.merged(given)}

        monkeypatch.setitem(sys.modules, "smoothstone.cli", SimpleNamespace(build_stamp=build_stamp))
    write_json(job.build_dir / "stamp.json", build_stamp(job, recipes.load("_demo"), {"w": 55}))
    write_json(job.build_dir / "check.json", {"passed": True})
    (job.build_dir / "part.stl").write_bytes(b"first")
    final = tmp_path / "_demo.stl"
    final.write_bytes(b"first")
    assert scad.matches_plan(job, job.plan())
    job.save_plan("_demo", {"w": 65})
    assert not scad.matches_plan(job, job.plan())
    job.save_plan("_demo", {"w": 55})
    final.write_bytes(b"other")
    assert not scad.matches_plan(job, job.plan())
