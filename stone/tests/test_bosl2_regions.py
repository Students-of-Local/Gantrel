"""Measure saved library behavior for small, narrow and shared-boundary regions."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("case", [
    """
    for (s=[0.1,1,100]) {
        a = square(s*0.02);
        b = right(s*0.05,p=a);
        pieces = union(a,b,eps=s*0.001);
        assert(len(pieces)==2);
        for (p=pieces) assert(approx(polygon_area(p),0.0004*s*s));
        assert(point_in_region(s*[0.01,0.01],pieces)==1);
        assert(point_in_region(s*[0.06,0.01],pieces)==1);
        assert(point_in_region(s*[0.04,0.01],pieces)==-1);
    }
    """,
    """
    for (h=[0.0015,0.003,0.01], winding=[true,false]) {
        rect = [[0,0],[10,0],[10,h],[0,h]];
        for (p=[rect, reverse(rect), left(2,p=rect)]) {
            parts = polygon_parts(p,nonzero=winding,eps=0.001);
            assert(len(parts)==1 && approx(polygon_area(parts[0]),10*h));
        }
    }
    """,
    """
    p = [[0,0],[10,0],[10,0.003],[0,0.003]];
    r = make_region(p,eps=0.001);
    assert(len(r)==1 && approx(polygon_area(r[0]),0.03));
    """,
    """
    a = square([10,0.003]);
    b = back(0.003,p=a);
    joined = union(a,b,eps=0.001);
    assert(len(joined)==1 && approx(polygon_area(joined[0]),0.06));
    assert(intersection(a,b,eps=0.001)==[]);
    assert(approx(polygon_area(difference(a,b,eps=0.001)[0]),0.03));
    """,
    """
    for (eps=[0,1e-3]) {
        assert(_assemble_path_fragments([[[0,0],[1,0],[2,0],[0,0]]],eps=eps)==[]);
    }
    """,
    """
    bow = [[0,0],[2,2],[2,0],[0,2]];
    r = polygon_parts(bow,eps=0.001);
    assert(len(r)==2 && approx(sum([for (p=r) polygon_area(p)]),2));
    """,
    """
    for (size=[[100,0.01],[10,0.003]]) {
        p = [[0,0],size,[size.x,0],[0,size.y]];
        for (q=[p,reverse(p)]) {
            parts = polygon_parts(q,eps=0.001);
            assert(len(parts)==2 && approx(sum([for (r=parts) polygon_area(r)]),size.x*size.y/2));
        }
    }
    """,
    """
    a = square([100,1]);
    b = [[49.99,-1],[50.01,-1],[50.01,2],[49.99,2]];
    for (p=[intersection(a,b,eps=0.001),intersection(b,a,eps=0.001)])
        assert(len(p)==1 && approx(polygon_area(p[0]),0.02));
    """,
    """
    p = [[0,0],[100,0],[50.01,1],[50.01,-1],[49.99,-1],[49.99,1]];
    parts = split_path_at_self_crossings(p,eps=0.001);
    assert(len([for (piece=parts) if (approx(piece,[[49.99,0],[50.01,0]])) 1])==1);
    """
], ids=["small-union", "narrow-parts", "narrow-region", "shared", "degenerate", "crossing",
        "narrow-crossing", "physical", "adjacent"])
def test_region_geometry(tmp_path, openscad, case):
    result, mesh = render(tmp_path, openscad, case)
    assert result.returncode == 0 and mesh.is_file() and mesh.stat().st_size > 0, result.stderr
