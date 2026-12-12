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
