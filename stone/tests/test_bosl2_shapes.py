"""Test both profile ends and both axes of a nonsquare heightfield."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("end", [1, 2])
@pytest.mark.parametrize("align", [0, 1])
@pytest.mark.parametrize("sides", [15, 16])
@pytest.mark.parametrize("cut", [0.5, 1])
def test_corner(tmp_path, openscad, end, align, sides, cut):
    result, _ = render(tmp_path, openscad, f"teardrop(h=10,r=5,bot_corner{end}=1,"
                      f"chamfer{end}={cut},realign={str(bool(align)).lower()},$fn={sides});")
    if cut == 1 and sides % 2 != align:
        assert result.returncode != 0 and f"chamfer{end}==bot_corner{end}" in result.stderr
    else:
        assert result.returncode == 0, result.stderr


def test_transpose(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        ref=cylindrical_heightfield([[1,4],[2,5],[3,6]],l=10,r=30);
        assert(cylindrical_heightfield([[1,2,3],[4,5,6]],l=10,r=30,transpose=true)==ref);
        assert(cylindrical_heightfield(function(x,y) x+3*y,l=10,r=30,
               xrange=[1:3],yrange=[0:1],transpose=true)==ref);
    """)
    assert result.returncode == 0, result.stderr
