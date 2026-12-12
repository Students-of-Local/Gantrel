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
    """
    sheet=[[[0,0,0],[1,0,0],[1,1,0],[0,1,0]],[[0,1,2],[0,2,3]]];
    pair=vnf_join([down(1,sheet),sheet]);
    for (closed=[true,false])
        assert(vnf_halfspace([0,0,1,0],pair,closed=closed)==sheet);
    assert(vnf_halfspace([0,0,1,0],pair,boundary=true)==[sheet,[]]);
    mixed=vnf_join([pair,move([3,0,-1],cube(2,center=true))]);
    assert(vnf_halfspace([0,0,1,0],mixed)==sheet);
    """,
    """
    box=cube(2,center=true);
    for (z=[-1,0,1]) {
        section=projection(box,cut=true,z=z);
        assert(len(section)==1 && approx(region_area(section),4));
        assert(approx(pointlist_bounds(section[0]),[[-1,-1],[1,1]]));
    }
    for (z=[-2,2]) assert(projection(box,cut=true,z=z)==[]);
    pair=vnf_join([box,move([4,0,1],box)]);
    assert(approx(region_area(projection(pair,cut=true)),8));
    """,
    """
    box=cube(2,center=true);
    pair=vnf_join([box,move([-1,4,0],box)]);
    cut=vnf_halfspace([1,0,0,0],pair);
    assert(vnf_bounds(cut,true)==vnf_bounds(cut));
    assert(vnf_bend(fwd(2,cut),axis="Z")==vnf_bend(fwd(2,vnf_halfspace([1,0,0,0],box)),axis="Z"));
    b=vnf_halfspace([1,0,0,0],vnf_join([move([-1,4,0],box),box]),boundary=true);
    assert(vnf_bounds(b[0],true)==vnf_bounds(b[0]));
    assert(len(b[1])==1 && approx(polygon_area(select(b[0][0],b[1][0])),4));
    """,
])
def test_halfspace_geometry(tmp_path, openscad, case):
    result, _ = render(tmp_path, openscad, case)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


def test_open_section_does_not_fill_a_triangle(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        sheet=[[[0,0,-1],[1,0,-1],[1,1,-1],[0,0,1],[1,0,1],[1,1,1]],
               [[0,1,4,3],[1,2,5,4]]];
        paths=vnf_halfspace([0,0,1,0],sheet,boundary=true)[1];
        assert(len(paths)==1 && len(paths[0])==3);
        assert(projection(sheet,cut=true)==[]);
        box=right(5,cube(2,center=true));
        assert(approx(region_area(projection(vnf_join([sheet,box]),cut=true)),4));
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


def test_section_loop_touching_open_sheet(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        // The open sheet meets the triangular prism along its first vertical edge.
        base=[[0,0],[4,0],[0,3],[-2,0]];
        verts=[for(z=[-1,1],p=base) [p.x,p.y,z]];
        sides=[[3,7,4,0],[0,4,5,1],[1,5,6,2],[2,6,4,0]];
        for(order=permutations([0,1,2,3],4),rev=[false,true]) {
            faces=[for(i=order) rev ? reverse(sides[i]) : sides[i]];
            section=projection([verts,faces],cut=true);
            assert(len(section)==1 && approx(region_area(section),6),[order,rev,section]);
        }
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
