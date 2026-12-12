"""Check ring boundaries and mounting-cutout dimensions in OpenSCAD."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("case", [
    """
    for (n=[2,3,9], a=[90,-90]) {
        p = ring(n=n,r1=5,r2=7,angle=a,cp=[1,2]);
        assert(len(p)==2*n && is_polygon_clockwise(p));
        for (i=[0:n-1]) {
            t = max(a,0)-i*90/(n-1);
            assert(approx(p[i],[1,2]+7*[cos(t),sin(t)]));
            assert(approx(p[2*n-1-i],[1,2]+5*[cos(t),sin(t)]));
        }
    }
    """,
    """
    p = ring(r1=5,r2=7,angle=1,$fn=12);
    assert(approx(p,[[7*cos(1),7*sin(1)],[7,0],[5,0],[5*cos(1),5*sin(1)]]));
    q = ring(r1=1,r2=100,angle=30,$fa=2,$fs=3,$fn=0);
    assert(len(q)>4 && is_polygon_clockwise(q));
    assert(approx(q,ring(r1=100,r2=1,angle=30,$fa=2,$fs=3,$fn=0)));
    """,
    """
    cp = [11,-5];
    p = ring(n=4,cp=cp,points=[[14,-5],[11,-2]],ring_width=1,long=true,full=false);
    assert(approx(p,[[15,-5],[11,-9],[7,-5],[11,-1],[11,-2],[8,-5],[11,-8],[14,-5]]));
    assert(approx(p,ring(n=4,cp=cp,angle=-270,r=4,ring_width=-1)));
    assert(approx(p,ring(n=4,cp=cp,angle=-270,d1=6,d2=8)));
    """,
    """
    corner = [[0,10],[0,0],[10,0]];
    for (full=[true,false], w=[1,-1]) {
        ring1 = ring(corner=corner,r=3,ring_width=w,n=32,full=full);
        p = full ? flatten(ring1) : ring1;
        for (i=[0:63])
            assert(approx(norm(p[i]-[3,3]),3+(i<32 ? max(w,0) : min(w,0))));
    }
    """,
    """
    corner = [[0,10],[0,0],[10,0]];
    for (full=[true,false], r=[2,3]) {
        ring1 = ring(corner=corner,r1=r,r2=5-r,n=8,full=full);
        p = full ? flatten(ring1) : ring1;
        for (i=[0:15]) assert(approx(norm(p[i]-[3,3]),i<8 ? 3 : 2));
    }
    """,
    """
    for (a=[360,-360,[20,380],[20,-340]])
        assert(ring(n=8,r1=5,r2=7,angle=a)==ring(n=8,r1=5,r2=7));
    for (a=[179,180,270,-270]) {
        n = a==179 ? 2 : 3;
        p = ring(n=n,r1=5,r2=7,angle=a);
        assert(len(p)==2*n && is_polygon_clockwise(p));
        assert(approx(p[1],7*[cos(max(a,0)-abs(a)/(n-1)),sin(max(a,0)-abs(a)/(n-1))]));
    }
    """,
    """
    $fn=0; $fa=12; $fs=2;
    for (a=[180,-270],w=[0.02,-0.02]) {
        p = ring(angle=a,r=w>0 ? 5.08 : 5.10,ring_width=w);
        assert(len(p)%2==0 && len(p)>=20);
        for(i=[0:len(p)/2-1]) assert(approx(p[i]/5.10,p[len(p)-1-i]/5.08));
    }
    for (s=[ring(r1=5.08,r2=5.1),ring(cp=[0,0],points=[[5.08,0]],r=5.1),
            ring(points=[[5.1,0],[0,5.1],[-5.1,0]],r=5.08),
            ring(corner=[[0,10],[0,0],[10,0]],r=5.08,ring_width=0.02)]) {
        assert(len(s[0])==17 && len(s[1])==17);
        for (p=s[1]) assert(point_in_polygon(p,s[0])==1);
    }
    """,
    """
    assert(approx(keyhole(),keyhole(l=15,r1=2.5,r2=5)));
    assert(approx(keyhole(d2=14),keyhole(r1=2.5,r2=7)));
    assert(approx(keyhole(d1=6),keyhole(r1=3,r2=5)));
    """
], ids=["facets", "automatic", "long-arc", "corner-width", "corner-radii", "sweeps", "thin", "keyhole"])
def test_bosl2_rings(tmp_path, openscad, case):
    result, mesh = render(tmp_path, openscad, case)
    assert result.returncode == 0 and mesh.is_file() and mesh.stat().st_size > 0, result.stderr


@pytest.mark.parametrize("args", [
    "n=2,r=7,angle=180", "n=2,r=7,angle=-270", "n=2,r=7,angle=[20,290]",
    "n=9,r=7,angle=361", "n=9,r=7,angle=[0,-361]", "n=2,r=7,angle=360",
    "n=2,cp=[0,0],points=[[5,0],[0,5]],long=true,full=false",
])
def test_bad_ring(tmp_path, openscad, args):
    result, _ = render(tmp_path, openscad, f"echo(ring(ring_width=-1,{args}));")
    assert result.returncode != 0 and "degrees" in result.stderr, result.stderr
