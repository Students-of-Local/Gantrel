"""Keep calibration evidence and report only the material actually removed."""
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest
import trimesh

import smoothstone
from smoothstone import fit
from smoothstone.job import Job, read_json, write_json


class Output:
    def __init__(self, **kwargs):
        self.lines = []

    def add(self, *lines):
        self.lines.extend(lines)

    fix = add


@pytest.mark.parametrize("fail", [True, False])
def test_rebuild(tmp_path, monkeypatch, fail):
    job = Job(tmp_path)
    job.create("plate")
    old = tmp_path / "fit-coupon"
    old.mkdir()
    for name in ("measurements.csv", "fit_coupon.stl"):
        (old / name).write_text("user edit")
    write_json(old / "build/params.json", {"params": {"steps": 8}})

    def run(args):
        dest = Path(args[1])
        if args[2] == "build":
            write_json(dest / "build/params.json", {"params": {"steps": 7}})
            if fail:
                return "FIX: failed", 1
            (dest / "fit_coupon.stl").write_text("new")
        return "", 0

    monkeypatch.setattr(smoothstone, "cli", SimpleNamespace(run=run), raising=False)
    out = fit.cmd_coupon(job, Output)
    for name in ("measurements.csv", "fit_coupon.stl"):
        assert (old / name).read_text() == "user edit"
    assert fit.coupon_params(job)["steps"] == (8 if fail else 7)
    if not fail:
        assert (fit.coupon_dir(job) / "fit_coupon.stl").read_text() == "new"
        assert str(fit.coupon_dir(job)) in out.next


def test_nonjob_collision(tmp_path, monkeypatch):
    notes = tmp_path / "measurements.csv"
    notes.write_text("notes")
    monkeypatch.setattr(smoothstone, "cli", SimpleNamespace(), raising=False)
    out = fit.cmd_coupon(Job(tmp_path), Output)
    assert "empty" in out.lines[0] and notes.read_text() == "notes"


@pytest.mark.parametrize("answer", [
    "slide=0,2 square=20,12 hole=9,78", "2 doesn't slide, 3 slides",
    "label 2 doesn't slide, 3 does", "label 2 doesn’t slide", "2 did not slide",
    "label 2 or 3", "label 2 is too tight", "2 slides but 3 also slides",
])
def test_ambiguous_calibration(tmp_path, monkeypatch, answer):
    monkeypatch.setattr(fit.config, "user_config_dir", lambda: tmp_path)
    monkeypatch.setattr(fit, "_continue", lambda j: "new")
    config = tmp_path / "stone.toml"
    config.write_text("[fit]\nslide = 0.3\n")
    fit.cmd_calibrate([answer], Job(tmp_path), Output)
    assert config.read_text() == "[fit]\nslide = 0.3\n"


@pytest.mark.parametrize("count", [12, 13])
@pytest.mark.parametrize("explicit,existing", [(True, False), (True, True), (False, True)])
def test_report_length(tmp_path, monkeypatch, count, explicit, existing):
    job = Job(tmp_path)
    if existing:
        job.create("test")
    job.build_dir.mkdir()
    part = job.build_dir / "part.stl"
    part.touch()
    lines = [fit.Line(str(i)) for i in range(count)]
    monkeypatch.setattr(fit, "report", lambda *a: ([], lines, {"calibrated": True}))
    monkeypatch.setattr(fit, "_continue", lambda j: "done")
    out = fit.cmd_check([str(part)] if explicit else [], job, Output)
    assert sum("more in fit.json" in s for s in out.lines) == (not explicit and count > 12)
    if explicit:
        assert len(out.lines) == count
    else:
        assert len(read_json(job.build_dir / "fit.json")["lines"]) == count


@pytest.mark.parametrize("cut,depths", [
    ("cylinder(d1=8,d2=4,h=20,$fn=32);", []),
    ("translate([0,0,10]) cylinder(d1=4,d2=8,h=10,$fn=32);", []),
    ("bore(-1,5); bore(16,5);", [4, 4]),
    ("bore(-1,22);", [20]),
    ("bore(-1,22); bore(16,5,8);", [4, 16]),
    ("bore(-1,11,5,32); bore(10,11,5,64);", [10, 10]),
])
def test_bore_runs(tmp_path, openscad, cut, depths):
    src = tmp_path / "plate.scad"
    src.write_text("module bore(z,h,d=5,n=32) translate([0,0,z]) cylinder(d=d,h=h,$fn=n);"
                   "difference(){translate([-10,-10,0]) cube(20);" + cut + "}")
    path = src.with_suffix(".stl")
    subprocess.run([openscad, "--hardwarnings", "-o", path, src], check=True, timeout=30)
    mesh = fit.load_mesh(path)
    for offset in [0, .00004]:
        mesh.apply_translation([0, 0, offset])
        holes = [f for f in fit.find_features(mesh, ("z",)) if f.kind == "hole"]
        assert sorted(f.depth for f in holes) == pytest.approx(depths, abs=.0001)


def test_large_horizontal_bore(tmp_path, monkeypatch):
    mesh = trimesh.creation.annulus(2.5, 10, height=20)
    mesh.apply_transform(trimesh.transformations.rotation_matrix(1.57079632679, [0, 1, 0]))
    monkeypatch.setattr(fit, "load_mesh", lambda path: mesh)
    monkeypatch.setattr(fit, "printer", lambda root: fit.Printer(0, 0, 0, 0))
    for large in (False, True):
        if large:
            mesh += trimesh.creation.cylinder(2, 4, sections=100_000).apply_translation([0, 15, 0])
            assert len(mesh.faces) > 400_000
        info = fit.report(Job(tmp_path), tmp_path / "part.stl")[2]
        assert any(f["axis"] == "x" and f["kind"] == "hole" for f in info["features"])
