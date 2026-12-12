"""Ensure a broken OFF cannot silently turn into a different printable solid."""
from pathlib import Path
import subprocess
import sys

import pytest

from smoothstone import check, clean


@pytest.fixture
def block(tmp_path, openscad):
    source, path = tmp_path / "block.scad", tmp_path / "block.off"
    source.write_text("cube([16,12,8]);")
    subprocess.run([openscad, "--hardwarnings", "-o", path, source], check=True, timeout=30)
    return path


def test_exported_block(block):
    mesh = check.load_off(block)
    assert mesh.is_volume and mesh.volume == pytest.approx(1536)
    assert not clean.problems(clean.slicer_view(mesh.vertices, mesh.faces))
    broken = clean.slicer_view(mesh.vertices, mesh.faces[1:])
    assert broken["bad_edges"] == 3 and clean.problems(broken)


@pytest.mark.parametrize("defect", ["short", "negative", "outside", "nonfinite", "edge", "extra"])
def test_broken_off(block, defect):
    lines = block.read_text().splitlines()
    nv, nf, _ = map(int, lines[1].split())
    first = nv + 2
    face = lines[first].split()
    if defect == "short":
        lines[1] = f"{nv} {nf+1} 0"
    elif defect in {"negative", "outside"}:
        face[1] = "-1" if defect == "negative" else str(nv)
        lines[first] = " ".join(face)
    elif defect == "nonfinite":
        lines[2] = "nan 0 0"
    elif defect == "edge":
        lines[first] = "2 0 1"
    else:
        lines.append(lines[first])
    block.write_text("\n".join(lines) + "\n")
    with pytest.raises(ValueError):
        check.load_off(block)


def test_failed_rebuild(tmp_path, openscad):
    from smoothstone import recipes, scad

    recipe = recipes.load("_demo", Path(__file__).resolve().parents[1] / "recipes")
    path = tmp_path / "part.stl"
    first = scad.build_stl(openscad, recipe, {"w": 55}, path)
    assert first.ok, first.log
    mesh = check._load(path)
    assert mesh.is_volume and mesh.euler_number == 0
    assert mesh.extents == pytest.approx([55, 40, 4], abs=.01)
    original = path.read_bytes(), path.with_suffix(".off").read_bytes()
    second = scad.build_stl(openscad, recipe, {"hole_d": 45}, path)
    assert not second.ok and "hole_d" in second.error
    # A successful process exit without an export must not reuse an old OFF.
    noop = tmp_path / "nothing.py"
    noop.write_text("pass\n")
    from unittest.mock import patch
    with patch.object(scad, "_base_cmd", return_value=[sys.executable, str(noop)]):
        missing = scad.build_stl(openscad, recipe, {"w": 65}, path)
    assert missing.returncode == 0 and not missing.ok
    assert (path.read_bytes(), path.with_suffix(".off").read_bytes()) == original
