"""Wrong units must be rejected before indexing faces or allocating layer grids."""
import numpy as np
import pytest
import trimesh

from smoothstone import slicer


@pytest.mark.parametrize("size", [[20, 20, 100000], [200.001, 50, 20], [50, 200.001, 20]])
def test_outside_bed_never_builds_layer_indices(size, monkeypatch):
    mesh = trimesh.creation.box(size)
    def unexpected(*args, **kwargs):
        pytest.fail("allocated triangle spans for an oversized mesh")
    monkeypatch.setattr(np, "repeat", unexpected)
    report = slicer.slice_mesh(mesh, bed=[200]*3)
    assert not report.ok and report.layers == 0 and report.floating == []
    assert [p.kind for p in report.problems] == ["size"]


@pytest.mark.parametrize("settings", [
    {"nozzle": 0}, {"layer": -1}, {"nozzle": np.nan}, {"layer": np.inf},
    {"bed": [200, 200, np.nan]}, {"bed": [200, 200]}, {"bed": []},
])
def test_invalid_settings(settings):
    with pytest.raises(ValueError):
        slicer.slice_mesh(trimesh.creation.box(), **settings)
