"""Check the mounting end of each neck and the usable cap cavity."""
import numpy as np
import pytest

from test_bosl2_partitions import solid


@pytest.mark.parametrize("style", [1810, 1881])
@pytest.mark.parametrize("wall", [None, 1, 3])
def test_neck_base(tmp_path, openscad, style, wall):
    arg = "" if wall is None else f"wall={wall},"
    mesh = solid(tmp_path, openscad, "bottlecaps",
                 f"$fn=64; pco{style}_neck({arg}anchor=BOTTOM);")
    assert mesh.euler_number == 0
    x, y, z = mesh.vertices.T
    diameter = 2*np.hypot(x, y)[abs(z) < .001]
    assert min(diameter) == pytest.approx(21.74, abs=.001)
    outer = 26.19 if wall is None else 21.74 + 2*wall
    assert max(diameter) == pytest.approx(outer, abs=.001)


@pytest.mark.parametrize("height", [16.1, 20])
def test_inside_top(tmp_path, openscad, height):
    mesh = solid(tmp_path, openscad, "bottlecaps",
                 f'$fn=64; pco1810_cap(h={height},wall=2,anchor="inside-top");')
    assert mesh.euler_number == 2
    # The upward-facing cavity floor should lie on the anchor plane.
    faces = mesh.triangles_center[mesh.face_normals[:, 2] > .99999]
    assert min(faces[:, 2]) == pytest.approx(0, abs=.001)
    assert min(mesh.vertices[:, 2]) == pytest.approx(14.1-height, abs=.001)
