"""Exercise the bundled BOSL2 transform code with real OpenSCAD renders."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("case", [
    """
    for (d=[[5,0,0],[0,5,0]]) {
        m = move(d)*zscale(2);
        for (t=[m, [m[0],m[1],m[2]], -2*m])
            assert(apply(t,[1,2])==[1,2]+point2d(d));
    }
    """,
    """
    for (d=[5e-7,2e-6,1e-10]) {
        assert(approx(vector_axis(RIGHT,[1,d,0]),UP));
        assert(approx(vector_axis(RIGHT,[-1,d,0]),UP));
    }
    assert(approx(vector_axis(RIGHT,LEFT),FWD));
    assert(approx(vector_axis(UP,UP),BACK));
    """,
    """
    for (d=[5e-7,2e-6,1e-8,1e-10], s=[-1,1]) {
        target = unit([0,d,s]);
        assert(approx(rot(from=UP,to=target,p=UP),target,1e-12));
    }
    """,
    "assert(approx(rot(45,v=[1,0]),rot(45,v=[1,0,0])));",
    "rotate(45,[1,0]) { assert(approx($transform,rot(45,v=RIGHT))); cube(1); }",
    """
    assert(approx(rot([30,45]),rot([30,45,0])));
    assert(approx(rot([30]),rot([30,0,0])));
    """,
    """
    assert(!is_rotation(affine2d_translate([5,0])));
    assert(!is_rotation(move([1,2,3])));
    assert(!is_rotation(zrot(30)*move([0,0,1])));
    assert(is_rotation(IDENT,centered=true) && !is_rotation(xscale(-1)));
    assert(approx(rot_inverse(move([1,2,3])),move([-1,-2,-3])));
    assert(is_rotation(affine2d_translate([5,0])*affine2d_zrot(90)));
    for (angle=[45,180]) {
        m = rot(angle,v=[1,2,3],cp=[4,5,6]);
        screw = move([1,2,3])*m;
        assert(is_rotation(m) && !is_rotation(m,centered=true));
        assert(!is_rotation(screw));
        assert(approx(rot_inverse(screw)*screw,IDENT));
    }
    """,
    """
    assert(apply(2*affine2d_translate([1,2]),[2,3])==[3,5]);
    assert(apply(-2*IDENT,[1,2])==[1,2]);
    triangle = [[[0,0,0],RIGHT,BACK],[[0,1,2]]];
    assert(apply(-2*IDENT,triangle)==triangle);
    assert(apply(-2*xscale(-1),triangle)[1]==[[2,1,0]]);
    assert(approx(slerpn(RIGHT,BACK,3),[RIGHT,unit(RIGHT+BACK),BACK]));
    assert(approx(slerpn(RIGHT,BACK,2,false),[RIGHT,unit(RIGHT+BACK)]));
    """
], ids=["translate-xy", "axis", "from-to", "axis-function", "axis-module", "euler",
        "fixed-point", "normalized"])
def test_transforms(tmp_path, openscad, case):
    result, mesh = render(tmp_path, openscad, case)
    assert result.returncode == 0 and mesh.is_file() and mesh.stat().st_size > 0, result.stderr


@pytest.mark.parametrize(("case", "reason"), [
    ("echo(apply(zscale(2),[1,2]));", "acts on Z"),
    ("echo(apply(2*zscale(2),[1,2]));", "acts on Z"),
    ("echo(apply([[1,0,0],[0,1,0],[0,0,0]],[2,3]));", "homogeneous row"),
    ("echo(apply([[1,0,0],[0,1,0],[0,0,INF]],[2,3]));", "Invalid transformation matrix"),
    ("echo(apply([[1,0,0],[0,1,0],[1,0,1]],[2,3]));", "homogeneous row"),
    ("echo(apply([IDENT[0],IDENT[1],IDENT[2],[0,0,1,1]],"
     "[[[0,0,0],RIGHT,BACK],[[0,1,2]]]));", "homogeneous row"),
    ("echo(slerp([1,1,0],[-1,-1,0],0.5));", "180° apart"),
    ("echo(slerpn([1,1,0],[-1,-1,0],3));", "180° apart"),
])
def test_rejects_invalid_transforms(tmp_path, openscad, case, reason):
    result, _ = render(tmp_path, openscad, case)
    assert result.returncode != 0 and reason in result.stderr, result.stderr
