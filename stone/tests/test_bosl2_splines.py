"""Exercise the assembled spline library with public parameters and exported geometry."""
from pathlib import Path

import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("case", [
    """
    p=[[0,0],[2,0],[0,3],[0,0]];
    for(w=[undef,[1,1,1,1]]) {
        a=nurbs_curve(p,2,type="open",weights=w,u=[0,1],deriv=2);
        assert(approx(a,[[-16,12],[8,-24]]),a);
    }
    """,
    """
    p=[[0,0],[1,0],[1,1],[2,1]];
    k=[0,.5,.5+EPSILON/2,1];
    d=nurbs_curve(p,1,knots=k,u=.5+EPSILON/4,deriv=1);
    assert(approx(d*(k[2]-k[1]),[0,1]),d);
    assert(approx(nurbs_curve(select(p,0,2),1,u=.5-EPSILON/2,deriv=1),[2,0]));
    """,
    """
    p=[[0,0],[1,0],[1,1]];
    for(scale=[1e-12,1,1e12]) {
        a=nurbs_curve(p,1,weights=repeat(scale,3),u=.5,deriv=1,two_sided=true);
        assert(approx(a,[[2,0],[0,2]]),a);
    }
    """,
    """
    p=[[0,0],[1,0],[2,0],[2,1],[2,2]];
    for(w=[undef,repeat(1,5)]) {
        d=nurbs_curve(p,2,mult=[1,2,1],weights=w,u=.5,deriv=[1,2]);
        assert(is_nan(d[0]) && is_nan(d[1]),d);
        a=nurbs_curve(p,2,mult=[1,2,1],weights=w,u=.5,deriv=2,two_sided=true);
        assert(approx(a,[[0,0],[0,0]]),a);
    }
    """,
    """
    p=[[0,0],[2,0],[0,3],[0,0]];
    w=[1,1,1,2];
    d=nurbs_curve(p,2,type="open",weights=w,u=[0,1],deriv=[0,1]);
    assert(approx(d[0],[[1,0],[0,1]]),d);
    assert(approx(d[0],nurbs_curve(p,2,type="open",weights=w,u=[0,1])));
    assert(approx(d[1],[[4,0],[0,-16/3]]),d);
    """,
    """
    p=[[0,0],[2,0],[2,2],[0,2]];
    k=[0,1,2,3,4];
    u=[0,.25,.5,.75,1];
    assert(approx(nurbs_curve(p,2,type="closed",knots=k,u=u),
                  nurbs_curve(p,2,type="closed",knots=k*1e-12,u=u)));
    """,
    """
    p=[[0,0],[1,0],[0,0]];
    for(t=[0,1], spec=[["clamped",undef],["open",undef],["open",[0,0,1,2,2]]]){
        d=nurbs_curve(p,1,type=spec[0],knots=spec[1],weights=[1,1,2],u=t,deriv=1,two_sided=true);
        assert(approx(d,[[-1,0],[2,0]]),d);
        assert(is_nan(nurbs_curve(p,1,type=spec[0],knots=spec[1],weights=[1,1,2],u=t,deriv=1)));
    }
    """,
    """
    p=[[0,1],[2,0],[4,3],[4,8],[1,5]];
    for(type=["open","closed","clamped"]){
        u=[1,.2,.5,.125,0,.5];
        ks=type=="open"?[0:7]:type=="closed"?[0:5]:[0:3];
        a=nurbs_curve(p,2,type=type,u=u);
        b=nurbs_curve(p,2,type=type,knots=[for(i=ks) 5+3*i],u=u);
        assert(approx(a,b),[type,a,b]);
    }
    """,
    """
    p=[[0,0],[10,0]];
    for (k=[[0,1],[0,10],[5,15],[0,EPSILON/2]]) {
        assert(approx(nurbs_curve(p,1,knots=k,splinesteps=2),[[0,0],[5,0],[10,0]]));
        assert(approx(nurbs_curve_breaks(p,1,knots=k), [0,1]));
        assert(approx(nurbs_curve(p,1,knots=k,u=[1,.5,0]), [[10,0],[5,0],[0,0]]));
        assert(approx(nurbs_curve(p,1,knots=k,u=.25,deriv=1),[10,0]));
        assert(approx(nurbs_length(p,1,knots=k),10));
        assert(approx(nurbs_cut(2.5,p,1,knots=k),.25,1e-5));
    }
    """,
    """
    p=[[0,0],[10,0]];
    for (k=[undef,[0,1,2,3],[1,2,5,6]], u=[0,.75,1]) {
        d=nurbs_curve(p,1,knots=k,type="open",u=u,deriv=[0,1]);
        assert(approx(d,[[10*u,0],[10,0]]),[k,u,d]);
        assert(approx(nurbs_curve(p,1,knots=k,type="open",u=u),d[0]));
    }
    """,
    """
    p=[[0,0],[1,3],[4,3],[5,0]];
    s=nurbs_interp(p,3);
    assert(approx(nurbs_curve(s,u=s[6]),p));
    hi=nurbs_elevate_degree(s);
    assert(hi[1]==4 && approx(nurbs_curve(hi,u=[0:.05:1]),nurbs_curve(s,u=[0:.05:1])));
    """,
    """
    p=[[0,0],[10,0]];
    assert(approx(nurbs_curve(nurbs_interp(p,1),u=[0,1]),p));
    """,
    """
    patch=[for(y=[3:-1:0]) [for(x=[0:3]) [x*10,y*10,0]]];
    solid=nurbs_sheet([0,-10],patch,3,splinesteps=4);
    assert(approx(abs(vnf_volume(solid)),9000));
    vnf_polyhedron(solid);
    """,
])
def test_spline(tmp_path, openscad, case):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2/nurbs.scad"
    result, _ = render(tmp_path, openscad, f"include <{library}>\n" + case)
    assert result.returncode == 0, result.stderr
