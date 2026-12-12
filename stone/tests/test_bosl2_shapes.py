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


@pytest.mark.parametrize("end,anchor", [(1, "cap_fwd"), (2, "cap_back")])
@pytest.mark.parametrize("cut", [-1, 1])
def test_chamfer_anchor(tmp_path, openscad, end, anchor, cut):
    import trimesh

    args = f'h=10,r=5,cap_h=6,chamfer{end}={cut},anchor="{anchor}",$fn=32'
    result, mesh = render(tmp_path, openscad, f"""
        pts=teardrop({args})[0];
        assert(approx(max([for(p=pts) if(approx(p.y,0)) p.z]),0));
        right(20) teardrop({args});
    """)
    assert result.returncode == 0, result.stderr
    vertices = trimesh.load(mesh).vertices
    edge = [z for x, y, z in vertices if x > 10 and abs(y) < 1e-6]
    assert max(edge) == pytest.approx(0, abs=1e-6)


def test_taper_inner_arcs(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        pts=cylindrical_heightfield([[1,2,3],[4,5,6],[7,8,9]],l=20,r1=30,r2=20,base=1,$fn=64)[0];
        n=len(pts)/3;
        assert(n>5);
        for (row=[0:2], j=[0:n-1]) {
            p=pts[row*n+j];
            assert(approx(p.z,10*row-10));
            if (j==0 || j>=4) assert(approx(norm([p.x,p.y]),29-5*row));
        }
    """)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("extent", ["arclength=[0:5*PI:20*PI]", "angle=[0:90:360]"])
def test_full_revolution(tmp_path, openscad, extent):
    result, _ = render(tmp_path, openscad, f"""
        vnf=plot_revolution(function(a,z) 0, {extent}, z=[0,10], r=10);
        assert(len(vnf[0])==8 && len(vnf[1])==10);
        for(p=vnf[0]) assert(approx(norm([p.x,p.y]),10));
        for(face=vnf[1]) assert(polygon_area([for(i=face) vnf[0][i]])>0);
    """)
    assert result.returncode == 0, result.stderr


def test_mixed_revolution(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        plot_revolution(function(a,z) 0,arclength=[0:5*PI:20*PI],z=[0,10],r1=10,r2=15);
    """)
    assert result.returncode != 0 and "full turn" in result.stderr
