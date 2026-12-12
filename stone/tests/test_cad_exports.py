"""Exercise export staging with real STL files and a controlled SolidCraft response."""
import json
from pathlib import Path

import pytest
import trimesh

from smoothstone import cad
from smoothstone.job import Job, write_json


@pytest.fixture
def job(tmp_path):
    job = Job(tmp_path)
    job.build_dir.mkdir()
    trimesh.creation.box().export(job.build_dir / "part.stl")
    return job


@pytest.fixture
def convert(job, monkeypatch):
    responses = {}

    def call(cmd, log):
        if cmd[1] == "run":
            script = json.loads(Path(cmd[2]).read_text())
            for action in script["commands"]:
                if action["command"] == "file.export_step":
                    Path(action["params"]["path"]).write_text("step")
            if "--save" in cmd:
                Path(cmd[cmd.index("--save") + 1]).write_text("design")
            if "fail" in responses:
                raise cad.Failed("conversion failed")
            return ""
        ext = Path(cmd[2]).suffix
        closed, volume = responses.get(ext, (True, 1))
        return json.dumps({"bodies": [{"closed": closed}], "total": {"volume_mm3": volume}})

    monkeypatch.setattr(cad, "_call", call)
    return lambda fmt="both": cad.export_one("cli", job, job.build_dir / "part.stl", "part", fmt), responses


def test_repeat_exports(job, convert):
    run, _ = convert
    (job.root / "part.sc").write_text("edited")
    first, second = run()["kept"], run()["kept"]
    assert first.read_text() == "edited" and second.read_text() == "design"


@pytest.mark.parametrize("mode", ["fail", ".sc", ".step", "NaN", "Infinity", "-1", "0", "1.02"])
def test_failed_export_keeps_files(job, convert, mode):
    run, responses = convert
    for name in ("part.sc", "part.step", "part.sc.bak"):
        (job.root / name).write_text(name)
    if mode in ("fail", ".sc", ".step"):
        responses[mode] = (False, 1)
    else:
        responses[".sc"] = (True, mode)
    with pytest.raises(cad.Failed):
        run()
    for name in ("part.sc", "part.step", "part.sc.bak"):
        assert (job.root / name).read_text() == name


def test_negative_input_volume(job, convert):
    mesh = trimesh.creation.box()
    mesh.invert()
    mesh.export(job.build_dir / "part.stl")
    with pytest.raises(cad.Failed):
        convert[0]()


@pytest.mark.parametrize("entry", [{}, {"file": "lost.stl"}, None, "duplicate"])
def test_incomplete_model_never_exports_recipe(job, entry):
    manifest = job.build_dir / "model" / "parts.json"
    stl = job.build_dir / "part.stl"
    if entry == "duplicate":
        other = job.root / "part.stl"
        other.write_bytes(stl.read_bytes())
        entry = {"file": str(other)}
    write_json(manifest, {"parts": [{"file": str(stl)}, entry]})
    with pytest.raises(cad.Failed, match="rebuild") as error:
        cad.parts(job)
    if isinstance(entry, dict) and entry.get("file") == "lost.stl":
        assert "lost.stl" in str(error.value)


@pytest.mark.parametrize("bad", [b"{}", b"{", b"\xff"])
def test_unreadable_model(job, bad):
    manifest = job.build_dir / "model" / "parts.json"
    manifest.parent.mkdir()
    manifest.write_bytes(bad)
    with pytest.raises(cad.Failed, match="parts.json"):
        cad.parts(job)


def test_reject_unverified_recipe(job):
    job.save_plan("_demo", {"w": 65})
    with pytest.raises(cad.Failed, match="rebuild"):
        cad.parts(job)


@pytest.mark.parametrize("fmt,unused", [("step", "sc"), ("sc", "step")])
def test_single_format_leaves_other_file_alone(job, convert, fmt, unused):
    other = job.root / f"part.{unused}"
    other.write_text("edited")
    result = convert[0](fmt)
    assert result[fmt].is_file() and result[unused] is None and other.read_text() == "edited"


def test_fitted_parts_are_relative_to_manifest(job):
    manifest = job.build_dir / "model" / "parts.json"
    write_json(manifest, {"parts": [{"file": "model.stl"}]})
    mesh = manifest.parent / "model.stl"
    trimesh.creation.box().export(mesh)
    with pytest.raises(cad.Failed):
        cad.parts(job)
    model = dict.fromkeys(("name", "author", "license", "url", "source", "id"))
    write_json(job.root / "model" / "model.json", dict(model, stl=str(mesh)))
    write_json(manifest, {"model": model, "passed": True, "parts": [{"file": "model.stl"}]})
    job.update(passed=True)
    assert cad.parts(job) == [(mesh, "model")]
    job.save_plan("_demo", {"w": 65})
    with pytest.raises(cad.Failed, match="rebuild"):
        cad.parts(job)
