"""Repair must preserve material, and required checks must actually measure it."""
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import trimesh

import smoothstone
from smoothstone import check, clean, recipes


def test_repair_keeps_void():
    inner = trimesh.creation.box([8]*3)
    inner.invert()
    dust = trimesh.creation.box([.05]*3).apply_translation([8, 0, 0])
    part = clean.for_slicer(trimesh.creation.box([10]*3) + inner + dust)
    assert part.volume == pytest.approx(488)
    assert sorted(s.volume for s in part.split()) == pytest.approx([-512, 1000])


def test_first_pass_volume_loss():
    sliver = trimesh.creation.box([.09]*3).apply_translation([1, 0, 0])
    with pytest.raises(ValueError, match="volume"):
        clean.for_slicer(trimesh.creation.box([.4]*3) + sliver)


@pytest.mark.parametrize("height", [-1, 0, np.nan])
def test_bad_baseline(height):
    part = trimesh.creation.box()
    part.vertices[:, 2] *= height
    with np.errstate(invalid="ignore"), pytest.raises(ValueError, match="volume"):
        clean.for_slicer(part)


@pytest.fixture
def layers(monkeypatch):
    # Isolate the verdicts from the slicer and occupancy modules staged later.
    report = SimpleNamespace(problems=[], layers=4, layer=.2, dropped=0, nozzle=.4)
    printable = SimpleNamespace(occupancy=lambda m: object(), tip_angle=lambda m, g: 60, TIP_MIN=15)
    monkeypatch.setattr(smoothstone, "slicer", SimpleNamespace(slice_mesh=lambda m, bed: report), raising=False)
    monkeypatch.setattr(smoothstone, "printable", printable, raising=False)
    return printable


def plate(h=.8):
    return trimesh.creation.box([10, 10, h]).apply_translation([0, 0, h/2])


@pytest.mark.parametrize("h", [.79999, .8, .80001])
def test_wall_limit(layers, h):
    results = check.check_mesh(plate(h))
    wall = next(r for r in results if r.name == "min_wall")
    assert wall.measured == pytest.approx(h, abs=1e-8)
    assert check.passed(results) == (h >= check.MIN_WALL)


@pytest.mark.parametrize("expr", ["widht", "w/0", "1e309", "'nan'"])
def test_invalid_dimension(layers, expr):
    recipe = recipes.load("_demo", Path(__file__).resolve().parents[1] / "recipes")
    recipe.skip = {"bed_edge": "plain test plate"}
    recipe.dims = {"x": expr}
    results = check.check_mesh(plate(2), recipe)
    dims = next(r for r in results if r.name == "dims")
    assert not dims.ok and expr in dims.detail and not check.passed(results)


@pytest.mark.parametrize("missing", ["engine", "hits", "tipping"])
def test_unmeasured(layers, monkeypatch, missing):
    if missing == "tipping":
        layers.occupancy = lambda m: None
    else:
        def rays(*args, **kwargs):
            if missing == "engine":
                raise ImportError
            return [], [], []
        monkeypatch.setattr(type(plate().ray), "intersects_location", rays)
    results = check.check_mesh(plate(2))
    assert not check.passed(results)
    assert [r.name for r in results if not r.ok] == ["tipping" if missing == "tipping" else "min_wall"]
