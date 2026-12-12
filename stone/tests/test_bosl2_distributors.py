"""Compare BOSL2 copy locations against independent coordinates in OpenSCAD."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize(("case", "children"), [
    ("""
    for (step=[4,5,12], rev=[false,true]) {
        a=rev ? [10,0] : [0,0];
        b=rev ? [0,0] : [10,0];
        xs=step==4 ? [1,5,9] : step==5 ? [0,5,10] : [5];
        want=[for(x=xs) [rev ? 10-x : x,0,0]];
        assert(line_copies(step,p1=a,p2=b,p=O)==want);
        line_copies(step,p1=a,p2=b) check(want);
    }
    assert(approx(line_copies(4,p1=[1,2],p2=[1,8,8],p=O),
                  [[1,2.6,0.8],[1,5,4],[1,7.4,7.2]]));
    assert(line_copies(1,p1=[0,0],p2=[0.9999999,0],p=O)==[[0.9999999/2,0,0]]);
    """, 14),
    ("""
    want=[[10,20,2],[10,20,5]];
    assert(zcopies([2,5],sp=[10,20],p=O)==want);
    zcopies([2,5],sp=[10,20]) check(want);
    """, 2),
    ("""
    for (step=[10,12,50]) {
        want=step==10 ? box : step==12 ? [[0,0],[10,2],[6,10]] : [[0,0]];
        assert(approx(path_copies(box,spacing=step,closed=true,p=O),path3d(want)));
        path_copies(box,spacing=step,closed=true) check(want);
    }
    """, 8),
    ("""
    for(start=[undef,0]) {
        assert(path_copies(box,n=4,sp=start,closed=true,p=O)==path3d(box));
        assert(path_copies(box,spacing=10,sp=start,closed=true,p=O)==path3d(box));
        path_copies(box,n=4,sp=start,closed=true) check(box);
        path_copies(box,spacing=10,sp=start,closed=true) check(box);
    }
    mid=[[5,0],[10,5],[5,10],[0,5]];
    assert(path_copies([box],n=4,spacing=10,p=O)==path3d(mid));
    path_copies([box],n=4,spacing=10) check(mid);
    path_copies([box],n=4,spacing=10,sp=0) check(box);
    assert(path_copies([box],dist=[0,40],p=O)==[O,O]);
    """, 24),
    ("""
    for(pair=[[10,10.1],[2.2,2.3]],total=[undef,2]) {
        p=[[0,0],[pair[1],0]];
        want=[[pair[0],0],[pair[1],0]];
        assert(approx(path_copies(p,sp=pair[0],spacing=0.1,n=total,p=O),path3d(want)));
        path_copies(p,sp=pair[0],spacing=0.1,n=total) check(want);
    }
    """, 8),
    ("""
    want=[[2,0],[0,2]];
    assert(approx(path_copies([box],n=2,spacing=4,p=O),path3d(want)));
    path_copies([box],n=2,spacing=4) check(want);
    assert(approx(path_copies(line,spacing=4,p=O),[[1,0,0],[5,0,0],[9,0,0]]));
    assert(approx(path_copies(line,n=2,sp=1,spacing=4,p=O),[[1,0,0],[5,0,0]]));
    assert(path_copies(line,n=1,p=O)==[[5,0,0]]);
    assert(path_copies([box],n=1,p=O)==[O]);
    assert(path_copies(line,n=1,sp=3,p=O)==[[3,0,0]]);
    short=[[0,0],[0.3,0]];
    marks=[[0,0,0],[0.1,0,0],[0.2,0,0],[0.3,0,0]];
    assert(approx(path_copies(short,spacing=0.1,p=O),marks));
    assert(approx(path_copies(short,n=4,spacing=0.1,p=O),marks));
    assert(approx(path_copies(short,sp=0,spacing=0.1,p=O),marks));
    """, 2),
    ("""
    ds=[8,2,8,0];
    want=[for(d=ds) [d,0]];
    path_copies(line,dist=ds,rotate_children=false) check(want);
    mats=path_copies(line,dist=ds,rotate_children=false);
    desc_copies(mats) check(want,descriptor=true);
    assert(path_copies(line,dist=ds,rotate_children=false,p=O)==path3d(want));
    """, 8),
    ("""
    for(scale=[1,10,1e-11]) {
        dir=scale*[3,4,0];
        want=[[-3,-4,0],[3,4,0]];
        distribute(spacing=10,dir=dir) {check(want); check(want);}
        distribute(l=10,dir=dir) {check(want); check(want);}
        distribute(spacing=7,sizes=[2,4],dir=dir) {check(want); check(want);}
    }
    """, 18)
], ids=["center", "axis", "closed", "seam", "near-end", "explicit", "order", "direction"])
def test_copy_coordinates(tmp_path, openscad, case, children):
    setup = """
    O=[0,0,0]; line=[[0,0],[10,0]]; box=[[0,0],[10,0],[10,10],[0,10]];
    module check(want,descriptor=false) {
        if (!descriptor) assert(approx($pos,want[$idx]));
        assert(approx(apply($transform,O),point3d(want[$idx])));
        echo("copy checked");
    }
    """
    result, _ = render(tmp_path, openscad, setup + case)
    assert result.returncode == 0 and "WARNING:" not in result.stderr, result.stderr
    assert result.stderr.count("copy checked") == children, result.stderr


@pytest.mark.parametrize(("case", "reason"), [
    ("distribute(dir=[0,0,0]) { cube(1); cube(2); }", "nonzero direction"),
    ("echo(path_copies([[0,0],[10,0]],dist=[10.00000001]));", "Cannot fit"),
    ("echo(path_copies([[0,0],[10,0]],spacing=0));", "positive spacing"),
    ("echo(path_copies([[0,0],[10,0]],n=3,spacing=5.00000001));", "Cannot fit"),
    ("echo(path_copies(square(10),n=5,spacing=10,closed=true));", "Cannot fit"),
    ("path_copies(square(10),n=5,spacing=10,closed=true,sp=0) cube(1);", "Cannot fit"),
    ("path_copies(square(10),n=5,spacing=11,closed=true) cube(1);", "Cannot fit"),
    ("echo(path_copies(square(0.225),n=4,spacing=0.3,sp=0,closed=true));", "Cannot fit"),
    ("echo(path_copies(square(10),n=2,sp=40,closed=true));", "Cannot fit"),
    ("echo(path_copies([[0,0],[10.1,0]],sp=10,n=2,spacing=0.10000001));", "Cannot fit"),
])
def test_invalid_distribution(tmp_path, openscad, case, reason):
    result, _ = render(tmp_path, openscad, case)
    assert result.returncode != 0 and reason in result.stderr, result.stderr
