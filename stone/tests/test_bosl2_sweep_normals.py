"""Closed sweeps use the first profile's texture normals again at the seam."""
import pytest

from test_bosl2_data import render


_RING = """
shape = square([2,3],center=true);
T = [for(a=[0:45:315]) zrot(a)*right(8)*xrot(-90)];
rows = [for(t=T) apply(t,path3d(shape))];
N = surface_normals(rows,col_wrap=true,row_wrap=true);
function ring(n) = sweep(shape,T,closed=true,normals=n,
                         texture=[[1,.5],[.25,.75]],tex_reps=[2,4],tex_depth=.2);
"""


def test_closed_normals(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, _RING + """
        auto = ring(undef);
        explicit = ring(N);
        assert(explicit==auto);
        assert(vnf_boundary(explicit)==[]);
        assert(ring(-N)[0]!=auto[0]);
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


def test_open_normals(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, _RING + """
        open_normals = surface_normals(rows,col_wrap=true);
        function arc(n) = sweep(shape,T,normals=n,
                                texture=[[1,.5],[.25,.75]],tex_reps=[2,4],tex_depth=.2);
        assert(arc(open_normals)==arc(undef));
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


@pytest.mark.parametrize("invalid", [
    "select(N,0,-2)",
    "[each N,N[0]]",
    "[each select(N,0,-2),select(last(N),0,-2)]",
    "[for(row=N) [for(n=row) point2d(n)]]",
])
def test_invalid_normals(tmp_path, openscad, invalid):
    result, _ = render(tmp_path, openscad, _RING + f"echo(ring({invalid}));")
    assert "ERROR: Assertion" in result.stderr and "normals must" in result.stderr


def test_quarter_turn_seam(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        for(twist=[90,-90]) {
            shape=clockwise_polygon(square(2,center=true));
            run=function(t) path_sweep(shape,circle(8,$fn=16),method="manual",
                         normal=UP,relaxed=true,closed=true,symmetry=4,twist=twist,transforms=t,
                         texture=[[1,1],[1,1]],tex_reps=[2,8],tex_depth=.2);
            rows=[for(T=run(true)) apply(T,path3d(shape))];
            v=run(false);
            first=select(v[0],0,3);
            seam=select(v[0],-4,-1);
            k=twist>0 ? 3 : 1;
            assert(approx(first,list_rotate(seam,k)),[first,seam]);
            tangent=rows[1][0]-select(rows,-2)[k];
            normal=unit(cross(tangent,rows[0][1]-rows[0][3]));
            assert(approx(first[0],rows[0][0]+.2*normal));
            assert(vnf_boundary(v)==[]);
        }
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
