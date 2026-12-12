"""Check chamfer endpoints in the exported mask's native coordinate system."""
from math import radians, tan

import pytest

from test_bosl2_partitions import solid


@pytest.mark.parametrize("corner,angle", [(60, 45), (120, 45), (70, 30), (90, 60)])
def test_width_and_angle(tmp_path, openscad, corner, angle):
    mesh = solid(tmp_path, openscad, "masks", f"""
        linear_extrude(1) mask2d_chamfer(w=10,angle={angle},mask_angle={corner},
                                         excess=0,anchor="origin");
    """)
    base = mesh.vertices[mesh.vertices[:, 2] == 0, :2]
    assert len(base) == 3
    upper = max(base, key=lambda p: p[1])
    lower = max(base, key=lambda p: p[0])
    rise = 10 / tan(radians(angle))
    run = rise / tan(radians(corner))
    assert upper == pytest.approx([run, rise], abs=.0001)
    assert lower == pytest.approx([run + 10, 0], abs=.0001)
