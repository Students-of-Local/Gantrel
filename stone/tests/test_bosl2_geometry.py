"""Geometry regressions run against the bundled OpenSCAD sources."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("case", [
    """
    t = [[-1000,-0.002],[1000,-0.002],[0,0.008]];
    for (p=[t,reverse(t),path3d(t)]) {
        o = [0*p[0]];
        assert(convex_collision(p,o) && convex_collision(o,p));
        assert(!convex_collision(p,[len(p[0])==2 ? [0,0.016] : [0,0.016,0]]));
    }
    """,
    """
    t = [[-1000,-0.002],[1000,-0.002],[0,0.008]];
    for (p=[t,reverse(t),path3d(t)]) {
        o = [0*p[0]];
        assert(convex_distance(p,o)<1e-9 && convex_distance(o,p)<1e-9);
        assert(approx(convex_distance(p,[len(p[0])==2 ? [0,0.016] : [0,0.016,0]]),0.008));
    }
    """,
    """
    for (a=[35,42,113], h=[0,0.5,2]) {
        p = rot(a,v=[1,2,3],p=[[-1000,-0.002,h],[1000,-0.002,h],[0,0.008,h]]);
        assert(convex_collision(p,[[0,0,0]])==(h==0));
        assert(approx(convex_distance(p,[[0,0,0]]),h));
    }
    """,
    """
    p = [[0,0],[1e-5,0],[0,1e-5]];
    for (obj=[p,[p],[p,right(2,p=p)]])
        assert(approx(centroid(obj,eps=1e-12),[1e-5,1e-5]/3+(len(obj)==2?[1,0]:[0,0])));
    """,
    """
    tri = [[0,0,0],[1e-5,0,0],[0,1e-5,0]];
    assert(approx(centroid(tri,eps=1e-12),[1e-5,1e-5,0]/3,1e-15));
    assert(is_coplanar(tri,eps=1e-12));
    assert(is_undef(plane3pt(tri,eps=1e-5)));
    assert(approx(plane3pt(tri,eps=1e-12),[0,0,-1,0]));
    """,
    """
    gap = 5e-10;
    for (p=[[[1,0],[1,1],[0,1],[0,0]],[[1,1],[1,0],[0,0],[0,1]]]) {
        region = [p,[for (v=p) [2+gap-v.x,v.y]]];
        assert(approx(centroid(region,eps=1e-12),[1+gap/2,0.5],1e-12));
    }
    """,
    """
    p = [[-1000,-0.02,0.02],[1000,-0.02,0.02],[0,0.08,0.02],[0,0,-0.02]];
    o = [[0,0,0]];
    for (pair=[[p,o],[o,p]]) {
        assert(convex_distance(pair[0],pair[1],eps=0.001)==0);
        assert(convex_collision(pair[0],pair[1],eps=0.001));
    }
    """,
    """
    assert(is_polygon_convex([[0,0,0],[1,0,0],[0,1,0]],eps=0));
    """,
    """
    for (a=[-0.001,0.001,-1e-7,1e-7,37,179.99999,180], v=[UP,[1,2,3]], long=[true,false]) {
        m = move([4,-5,6])*rot(a,v=v);
        d = rot_decode(m,long=long);
        restored = move(d[3])*rot(d[0],v=d[1],cp=d[2]);
        assert(approx(submatrix(restored,[0:2],[0:2]),submatrix(m,[0:2],[0:2]),1e-12));
        // Translation subtracts two coordinates of the distant rotation center.
        assert(approx(restored,m,1e-12+2e-15*norm(d[2])));
        assert(abs(d[0]-(long ? 360-abs(a) : abs(a))) < 1e-10);
    }
    assert(rot_decode(move([1,2,3]))==[0,UP,[0,0,0],[1,2,3]]);
    """
], ids=["collision", "distance", "rotated", "region", "tiny3d", "gap", "tetrahedron", "planar", "rotation"])
def test_bosl2_geometry(tmp_path, openscad, case):
    result, mesh = render(tmp_path, openscad, case)
    assert result.returncode == 0 and mesh.is_file() and mesh.stat().st_size > 0, result.stderr


def test_bosl2_rejects_nonplanar_polygon(tmp_path, openscad):
    case = "echo(is_polygon_convex([[0,0,0],[1,0,0],[1,1,1],[0,1,0]],eps=0));"
    result, _ = render(tmp_path, openscad, case)
    assert result.returncode != 0 and "not coplanar" in result.stderr, result.stderr
