"""A small turn can be the difference between fitting and needing a cut."""
import io
import math

import pytest
import trimesh

from smoothstone import modelprint


def _stl_roundtrip(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    data = mesh.export(file_type="stl")
    return trimesh.load(io.BytesIO(data), file_type="stl", force="mesh", process=False)


@pytest.mark.parametrize("target", [
    {"mode": "max", "mm": 180}, {"mode": "long", "mm": 180},
    {"mode": "fit", "bed": [180, 100, 60]}, {"mode": "fit", "bed": [100, 180, 60]},
])
def test_requested_footprint_wins_over_small_turn(target):
    mesh = trimesh.creation.box([180, 100, 10])
    mesh.apply_transform(trimesh.transformations.rotation_matrix(math.radians(.5), [0, 0, 1]))
    assert modelprint.footprint_turn(mesh, []).extents[0] > 180.1
    oriented = modelprint.footprint_turn(mesh, [], target=target)
    assert oriented.extents == pytest.approx([180, 100, 10], abs=1e-3)
    assert oriented.volume == pytest.approx(mesh.volume)
    stl_mesh = _stl_roundtrip(mesh)
    stl_oriented = modelprint.footprint_turn(stl_mesh, [], target=target)
    assert stl_oriented.extents == pytest.approx([180, 100, 10], abs=1e-3)


def test_small_turn_is_skipped_when_already_fitting_or_still_oversize():
    mesh = trimesh.creation.box([180, 100, 10])
    mesh.apply_transform(trimesh.transformations.rotation_matrix(math.radians(.5), [0, 0, 1]))
    already_fits = modelprint.footprint_turn(mesh, [], target={"mode": "max", "mm": 220})
    assert already_fits.extents[0] > 180.1
    still_oversize = modelprint.footprint_turn(mesh, [], target={"mode": "max", "mm": 150})
    assert still_oversize.extents[0] > 180.1
