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


@pytest.mark.parametrize("corner", [60, 90, 120])
@pytest.mark.parametrize("height", [10, 6])
def test_quarter_round_height(tmp_path, openscad, corner, height):
    mesh = solid(tmp_path, openscad, "masks", f"""
        linear_extrude(1) mask2d_roundover(r=10,h={height},mask_angle={corner},
                                          quarter_round=true,excess=0,$fn=96);
    """)
    assert mesh.extents[1] == pytest.approx(height, abs=.001)


@pytest.mark.parametrize("kind", ["sharp", "round", "chamfer"])
def test_asymmetric_corner_scale(tmp_path, openscad, kind):
    def model(scale):
        return solid(tmp_path, openscad, "masks", f"""
            $fn=32;
            cuboid({30*scale})
                edge_profile_asym(BOT,corner_type="{kind}",excess={.01*scale})
                    xflip() mask2d_chamfer(x={8*scale},excess={.01*scale});
        """)
    small, large = model(1), model(10)
    assert large.volume == pytest.approx(1000*small.volume, rel=1e-5)
