"""A small turn can be the difference between fitting and needing a cut."""
import math

import pytest
import trimesh

from smoothstone import modelprint


@pytest.mark.parametrize("target", [
    {"mode": "max", "mm": 180}, {"mode": "long", "mm": 180},
    {"mode": "fit", "bed": [180, 100, 60]},
])
def test_requested_footprint_wins_over_small_turn(target):
    mesh = trimesh.creation.box([180, 100, 10])
    mesh.apply_transform(trimesh.transformations.rotation_matrix(math.radians(.5), [0, 0, 1]))
    assert modelprint.footprint_turn(mesh, []).extents[0] > 180.1
    oriented = modelprint.footprint_turn(mesh, [], target=target)
    assert oriented.extents == pytest.approx([180, 100, 10])
    assert oriented.volume == pytest.approx(mesh.volume)
