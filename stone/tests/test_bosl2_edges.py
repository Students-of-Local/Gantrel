"""Check global tangents after solving surface patches in local coordinates."""
from pathlib import Path

import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("axis", [0, 1])
def test_segment_tangents(tmp_path, openscad, axis):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2/nurbs.scad"
    result, _ = render(tmp_path, openscad, f"include <{library}>\naxis={axis};" + """
        grid=[for(x=[0:5]) [for(y=[0:2]) [x,y,0]]];
        a=[1,0,0]; b=[0,0,0.5];
        s=axis==0 ? nurbs_interp_surface(grid,2,row_edges=2,first_row_deriv=a,last_row_deriv=b)
                  : nurbs_interp_surface(transpose(grid),2,col_edges=2,first_col_deriv=a,last_col_deriv=b);
        pts=axis==0 ? transpose(s[2]) : s[2];
        for (p=pts) {
            d=nurbs_curve(p,2,knots=s[3][axis],u=[0,1],deriv=1);
            assert(approx(d,[5*a,5*b]),d);
        }
    """)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("case", [
    """
    pts=[[0,0],[1,0],[1,1],[0,1]];
    c=nurbs_interp(pts,2,closed=true);
    assert(approx(nurbs_curve(c,u=c[6]),pts),c);
    """,
    *[f"""
    grid=[for(z=[0:2]) [for(p=[[0,0],[1,0],[1,1],[0,.001]]) [each p,z]]];
    s=nurbs_interp_surface(grid,2,col_wrap=true,method="length",extra_pts=[0,{extra}]);
    uv=s[6];
    assert(min(uv[1])>=0 && max(uv[1])<=1,uv);
    assert(approx(nurbs_patch_points(s,u=uv[0],v=uv[1]),grid,1e-6),uv);
    """ for extra in [0,1]],
])
def test_periodic_parameters(tmp_path, openscad, case):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2/nurbs.scad"
    result, _ = render(tmp_path, openscad, f"include <{library}>\n" + case)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("degree", [1, 2, 3, 4])
def test_periodic_round_trip(tmp_path, openscad, degree):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2/nurbs.scad"
    result, _ = render(tmp_path, openscad, f"include <{library}>\nd={degree};" + """
        for(n=[5,6,8], method=["length","centripetal"]) {
            pts=[for(i=[0:n-1]) [cos(360*i/n),sin(360*i/n)*(1+i/n)]];
            c=nurbs_interp(pts,d,closed=true,method=method);
            assert(approx(nurbs_curve(c,u=c[6]),pts,1e-6),[n,d,c[6]]);
            grid=[for(z=[0:4]) [for(p=pts) [each p,z]]];
            s=nurbs_interp_surface(grid,[2,d],col_wrap=true,method=method);
            assert(approx(nurbs_patch_points(s,u=s[6][0],v=s[6][1]),grid,1e-6),[n,d,s[6]]);
        }
    """)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("extra,constrained", [(1, False), (0, True), (1, True)])
def test_closed_constraints(tmp_path, openscad, extra, constrained):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2/nurbs.scad"
    result, _ = render(tmp_path, openscad, f"include <{library}>\ne={extra}; use_d={str(constrained).lower()};" + """
        for (h=[1,.001]) {
            pts=[[0,0],[1,0],[1,1],[0,h]];
            ds=use_d ? [[1,0],undef,undef,undef] : undef;
            c=nurbs_interp(pts,2,method="length",closed=true,extra_pts=e,deriv=ds);
            assert(min(c[6])>=0 && max(c[6])<=1,c[6]);
            assert(approx(nurbs_curve(c,u=c[6]),pts,1e-6),c[6]);
            if(use_d) {
                d=nurbs_curve(c,u=c[6][0],deriv=1);
                assert(approx(d,[path_length(pts,closed=true),0],1e-6),d);
            }
        }
    """)
    assert result.returncode == 0, result.stderr
