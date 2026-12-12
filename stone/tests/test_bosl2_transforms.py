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
    """,
    """
    for (s=[1,-1]) {
        angle = s==1 ? atan(1e-10) : 180-atan(1e-10);
        assert(approx(vector_angle([1,0],[s,1e-10]),angle,1e-12));
        assert(approx(vector_angle(RIGHT,[s,1e-10,0]),angle,1e-12));
    }
    """,
    """
    a = [0.5,0.5,sqrt(0.5)];
    e = pow(2,-46);
    for (s=[-1,1]) {
        b = s*a+[e,-e,0];
        axis = vector_axis(a,b);
        assert(abs(axis*a)<1e-12 && abs(axis*b)<1e-12);
        assert(norm(rot(from=a,to=b,p=a)-unit(b))<1e-12);
    }
    """,
    """
    assert(approx(scale(2,p=[1,2,3],cp=[1,2],dir=UP),[1,2,6]));
    for (d=[UP,[1,2,3]]) {
        expected = scale(2,cp=[1,2,0],dir=d);
        assert(approx(scale(2,cp=[1,2],dir=d),expected));
        scale(2,cp=[1,2],dir=d) { assert(approx($transform,expected)); cube(1); }
    }
    """,
    """
    for (d=[1e-10,2e-9]) {
        b = [1,d,0];
        samples = [RIGHT,unit([1,d/2,0]),unit(b)];
        assert(slerp(RIGHT,b,0)==RIGHT && slerp(RIGHT,b,1)==unit(b));
        assert(approx(slerp(RIGHT,b,[0,0.5,1]),samples,1e-14));
        assert(approx(slerpn(RIGHT,b,3),samples,1e-14));
    }
    """,
    """
    for (d=[1e-10,2e-9]) {
        b = [-1,d,0];
        samples = [RIGHT,unit([d/2,1,0]),unit(b)];
        assert(approx(slerp(RIGHT,b,0.5),samples[1],1e-14));
        assert(approx(slerp(RIGHT,b,[0:0.5:1]),samples,1e-14));
        assert(approx(slerpn(RIGHT,b,3),samples,1e-14));
    }
    """,
    """
    a = spherical_random_points(10,3,seed=42);
    assert(a==spherical_random_points(10,3,seed=42));
    assert(a[0]==spherical_random_points(1,3,seed=42)[0]);
    assert(a!=spherical_random_points(10,3,seed=43));
    for (p=a) assert(approx(norm(p),3));
    """,
    """
    plane = [1,2,2,9];
    vertices = [[1,2,2],[3,1,2],[1,3,1]];
    faces = [[2,0,1]];
    flat = project_plane(plane,[vertices,faces]);
    assert(is_matrix(flat[0],3,2) && flat[1]==faces);
    assert(approx(lift_plane(plane,flat),[vertices,faces]));
    assert(project_plane(plane,[[],[]])==[[],[]] && lift_plane(plane,[[],[]])==[[],[]]);
    assert(approx(lift_plane(plane,project_plane(plane,[3,6,6])),[1,2,2]));
    patch = [vertices,[[-1,3,2],[5,0,2],[3,2,1]]];
    projected = project_plane(plane,patch);
    assert(is_matrix(projected[1],3,2));
    assert(approx(lift_plane(plane,projected),patch));
    grid = [[[0,1,0],[1,1,0],[2,1,0]], [[0,0,0],[1,0,0],[2,0,0]]];
    assert(is_matrix(project_plane(plane,grid)[1],3,2));
    """
], ids=["translate-xy", "axis", "from-to", "axis-function", "axis-module", "euler",
        "fixed-point", "normalized", "angles", "oblique", "scale-center",
        "close-samples", "opposed-samples", "seed", "projection"])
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
