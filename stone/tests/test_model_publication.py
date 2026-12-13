"""Exercise fitted model publication with small, local solids."""
import concurrent.futures
from contextlib import nullcontext
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import trimesh

import smoothstone
from smoothstone import clean, modelprint as mp


@pytest.fixture
def tower(tmp_path, monkeypatch):
    # This source layer precedes the landmark repair fallback. Use its normal first pass.
    if not (Path(mp.__file__).parent / "landmark.py").exists():
        monkeypatch.setattr(smoothstone, "landmark",
                            SimpleNamespace(_closed=lambda man, mesh, notes: clean.for_slicer(mesh)), raising=False)
    monkeypatch.setattr(concurrent.futures, "ProcessPoolExecutor", lambda **kw: nullcontext(SimpleNamespace(map=map)))
    monkeypatch.setattr(concurrent.futures, "ThreadPoolExecutor", lambda **kw: nullcontext(SimpleNamespace(map=map)))
    monkeypatch.setattr(mp, "render", lambda *args: None)
    model = tmp_path / "model"
    model.mkdir()
    stl = model / "source.stl"
    trimesh.creation.box((12, 12, 20)).export(stl)
    (model / "model.json").write_text(json.dumps({"name": "Tower", "stl": str(stl)}))
    return tmp_path


def build(root, height=20):
    return mp.make(root, f"tower {height} mm tall", (100, 100, 100))


def test_other_meshes_survive(tower):
    other = [tower / name for name in ("tower_reference.stl", "custom_part1.stl", "other_pins.stl")]
    for path in other:
        path.write_bytes(b"mine")
    result = build(tower)
    assert result["ok"] and trimesh.load(result["files"][0]).is_volume
    assert all(p.read_bytes() == b"mine" for p in other)


@pytest.mark.parametrize("failure", ["export", "check", "manifest"])
def test_failed_rebuild_preserves_checked_parts(tower, monkeypatch, failure):
    result = build(tower)
    part = Path(result["files"][0])
    manifest = tower / "build/model/parts.json"
    saved = part.read_bytes(), manifest.read_bytes()

    def fail(*args, **kwargs):
        raise OSError("injected failure")

    if failure == "export":
        monkeypatch.setattr(mp, "export", fail)
    if failure == "manifest":
        monkeypatch.setattr(smoothstone.job, "write_json", fail)
    if failure == "check":
        original = mp.found_checks

        def reject(*args):
            data = original(*args)
            data["checks"][0]["ok"] = False
            return data

        monkeypatch.setattr(mp, "found_checks", reject)
        failed = build(tower, 30)
        assert not failed["ok"]
        candidate = Path(failed["files"][0])
        assert candidate.is_file() and candidate.parent.name.startswith("failed-")
        assert (candidate.parent / "parts.json").is_file()
    else:
        with pytest.raises(OSError, match="injected"):
            build(tower, 30)
    assert (part.read_bytes(), manifest.read_bytes()) == saved


def test_modified_output_is_not_owned(tower):
    part = Path(build(tower)["files"][0])
    part.write_bytes(b"replacement")
    with pytest.raises(FileExistsError):
        build(tower)
    assert part.read_bytes() == b"replacement"


def test_mixed_peg_lengths(tower, monkeypatch):
    monkeypatch.setattr(mp, "joints", lambda *args: [
        mp.Joint(1, 2, 2, 10, "peg", [(1, 2, 4), (9, 2, 6)])])
    result = mp.make(tower, "tower 20 mm tall", (100, 100, 15))
    summary = next(line for line in result["lines"] if line.startswith("Joints:"))
    detail = next(line for line in result["lines"] if line.startswith("Parts 1 and 2"))
    for line in (summary, detail):
        assert "1 at 7.5 mm" in line and "1 at 11.5 mm" in line


def test_retire_parts_and_pins_after_success(tower):
    split = mp.make(tower, "tower 20 mm tall", (100, 100, 15))
    assert split["ok"] and split["pins"]
    previous = [Path(path) for path in [*split["files"], split["pins"]]]
    assert all(path.is_file() for path in previous)
    other = tower / "custom_pins.stl"
    other.write_bytes(b"mine")
    assert build(tower)["ok"]
    assert not any(path.exists() for path in previous)
    assert other.read_bytes() == b"mine"


def test_partial_swap_rolls_back(tower, monkeypatch):
    part = Path(build(tower)["files"][0])
    manifest = tower / "build/model/parts.json"
    saved = part.read_bytes(), manifest.read_bytes()
    replace = Path.replace

    def interrupt(src, dst):
        if src.name == "tower_part2.stl" and dst.parent == tower:
            raise OSError("interrupted swap")
        return replace(src, dst)

    monkeypatch.setattr(Path, "replace", interrupt)
    with pytest.raises(OSError, match="interrupted swap"):
        mp.make(tower, "tower 20 mm tall", (100, 100, 15))
    assert (part.read_bytes(), manifest.read_bytes()) == saved
    assert list(tower.glob("*.stl")) == [part]
