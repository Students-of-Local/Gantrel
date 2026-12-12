"""Exercise the OpenSCAD module as well as the turtle's path and final heading."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("degrees", [360, -360, 720, -720, 450, -450, 45, 0])
def test_turtle_sweep(tmp_path, openscad, degrees):
    case = f"degrees={degrees};" + """
    for (side=[1,-1], r=[10,-10]) {
        cmd = side==1 ? "arcleft" : "arcright";
        s = turtle(["arcsteps",32,cmd,r,degrees], full_state=true);
        assert(len(s[0])==(degrees==0 ? 1 : 33));
        for (i=idx(s[0])) {
            a = abs(degrees)*i/32;
            assert(approx(s[0][i], [10*sin(a),side*r*sign(degrees)*(1-cos(a))]));
        }
        assert(approx(s[1],[cos(degrees),side*sin(degrees)]));
    }
    """
    result, _ = render(tmp_path, openscad, case)
    assert result.returncode == 0, result.stderr


def test_auto_steps_continue_from_rotated_state(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        $fn=8;
        s = turtle(["setdir",90,"length",3,"arcright",2,720],state=[6,-3],full_state=true);
        assert(len(s[0])==17 && approx(s[0][2],[8,-1]) && approx(s[0][10],[8,-1]));
        assert(approx(last(turtle(["move"],state=s)), [6,0]));
    """)
    assert result.returncode == 0, result.stderr


def test_triangular_wedge(tmp_path, openscad):
    result, mesh = render(tmp_path, openscad, "")
    assert result.returncode == 0, result.stderr
    cube_size = mesh.stat().st_size
    result, mesh = render(tmp_path, openscad, """
        assert(approx(arc(n=2,r=10,angle=90,wedge=true),[[0,0],[10,0],[0,10]]));
        translate([30,0,0]) linear_extrude(2) arc(n=2,r=10,angle=90,wedge=true);
    """)
    assert result.returncode == 0 and mesh.stat().st_size > cube_size, result.stderr


def test_two_points_need_wedge(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, "linear_extrude(2) arc(n=2,r=10,angle=90);")
    assert result.returncode != 0 and "n parameter must be at least 3" in result.stderr
