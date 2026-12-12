"""Cross-check halfspace clipping against analytic box and prism geometry."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("case", [
    """
    box=cube([2,4,6],center=true);
    for (scale=[1e-10,1,1e10]) {
        cut=vnf_halfspace(scale*[1,0,0,.25],box);
        assert(approx(vnf_bounds(cut),[[.25,-2,-3],[1,2,3]]));
        assert(approx(vnf_volume(cut),.75*4*6));
        assert(approx(vnf_area(cut),2*(.75*4+.75*6+4*6)));
    }
    """,
    """
    box=cube(2,center=true);
    for (side=[-1,1]) {
        cut=vnf_halfspace(side*[1,1,0,0],box);
        assert(approx(vnf_volume(cut),4));
        assert(approx(vnf_area(cut),12+4*sqrt(2)));
        assert(vnf_boundary(cut)==[]);
    }
    """,
    """
    box=cube(2,center=true);
    p=[1,1,0,0];
    open=vnf_halfspace(p,box,closed=false);
    b=vnf_halfspace(p,box,boundary=true);
    assert(b[0]==open && approx(vnf_area(open),12));
    assert(len(b[1])==1);
    ring=select(open[0],b[1][0]);
    assert(approx(polygon_area(ring),4*sqrt(2)));
    assert(all([for(v=ring) approx(v.x+v.y,0)]));
    """,
    """
    box=cube(2,center=true);
    for (p=[[1,0,0,1],[1,1,0,2],[1,1,1,3]]) {
        assert(vnf_halfspace(-p,box)==box);
        assert(vnf_halfspace(p,box)==[[],[]]);
        assert(vnf_halfspace(p,box,boundary=true)==[[[],[]],[]]);
    }
    sheet=[[[0,0,0],[1,0,0],[1,1,0],[0,1,0]],[[0,1,2,3]]];
    assert(vnf_halfspace([0,0,1,0],sheet)==sheet);
    """,
    """
    box=cube(2,center=true);
    pair=vnf_join([box,move([-1,4,0],box)]);
    cut=vnf_halfspace([1,0,0,0],pair);
    assert(approx(vnf_bounds(cut),[[0,-1,-1],[1,1,1]]));
    assert(approx(vnf_area(cut),16) && approx(vnf_volume(cut),4));
    assert(len(vnf_halfspace([1,0,0,0],pair,boundary=true)[1])==1);
    """,
    """
    sheet=[[[0,0,0],[1,0,0],[1,1,0],[0,1,0]],[[0,1,2,3]]];
    b=vnf_halfspace([1,0,0,.5],sheet,boundary=true);
    assert(approx(vnf_area(b[0]),.5));
    assert(len(b[1])==1 && len(b[1][0])==2);
    assert(approx(sort(select(b[0][0],b[1][0])),[[.5,0,0],[.5,1,0]]));
    """,
])
def test_halfspace_geometry(tmp_path, openscad, case):
    result, _ = render(tmp_path, openscad, case)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
