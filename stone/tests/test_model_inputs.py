"""File identity, byte limits and physical dimensions for imported models."""
import io

import pytest
import trimesh

from smoothstone import models


def test_duplicate_cleaned_names(tmp_path, monkeypatch):
    files = [{"id": "https://example.org/" + n, "name": name, "size": 1}
             for n, name in zip("ab", ["tower base.stl", "tower_base.stl"])]
    monkeypatch.setattr(models.urllib.request, "urlopen", lambda req, **kw: io.BytesIO(req.full_url[-1:].encode()))
    paths = models.download({"source": "commons"}, files, tmp_path)
    assert [p.read_bytes() for p in paths] == [b"a", b"b"]


@pytest.mark.parametrize("declared", [0, 1])
def test_actual_download_budget(tmp_path, monkeypatch, declared):
    monkeypatch.setattr(models, "MAX_DOWNLOAD", 5)
    monkeypatch.setattr(models.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(b"abc"))
    files = [{"id": "https://example.org/" + n, "name": n + ".stl", "size": declared} for n in "ab"]
    with pytest.raises(models.ModelsProblem):
        models.download({"source": "commons"}, files, tmp_path)
    assert not list(tmp_path.rglob("b.stl"))


def test_hollow_model_keeps_its_cavity():
    shell = trimesh.creation.box((10, 10, 10))
    inner = trimesh.creation.box((8, 8, 8))
    inner.invert()
    fixed = models.repair(shell + inner, [])
    assert fixed.is_volume and fixed.volume == pytest.approx(488)
    assert fixed.body_count == 2


@pytest.mark.parametrize("setup", ["0.4 mm nozzle", "0.2 mm layer height", "nozzle diameter 0.6 mm"])
def test_size_of_model_excludes_printer_settings(setup):
    target = models.target(f"With my {setup}, print Cologne Cathedral 200 mm tall", (220,) * 3)
    assert (target["mode"], target["mm"]) == ("z", 200)
    assert models.target(f"Print a castle with a {setup}", (220,) * 3)["mode"] == "fit"


def test_nested_solid_inside_cavity():
    shell = trimesh.creation.box((10, 10, 10))
    inner = trimesh.creation.box((8, 8, 8))
    inner.invert()
    core = trimesh.creation.box((2, 2, 2))
    fixed = models.repair(shell + inner + core, [])
    assert fixed.is_volume and fixed.volume == pytest.approx(496)


def test_cached_bytes_also_count(tmp_path, monkeypatch):
    files = [{"id": "https://example.org/" + n, "name": n + ".stl", "size": 0} for n in "ab"]
    monkeypatch.setattr(models.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(b"abc"))
    models.download({"source": "commons"}, files, tmp_path)
    monkeypatch.setattr(models, "MAX_DOWNLOAD", 5)
    with pytest.raises(models.ModelsProblem):
        models.download({"source": "commons"}, files, tmp_path)
