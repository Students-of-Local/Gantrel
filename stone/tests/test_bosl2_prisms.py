"""Measure the taper perpendicular to a side face, directly from mesh vertices."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("call", ["r1=10,h=7", "r2=10,h=7", "r1=10,r2=7", "r1=7,r2=10"])
def test_face_angle(tmp_path, openscad, call):
    result, _ = render(tmp_path, openscad, """
    for (n=[4,5,9], a=[45,70,110,135], align=[true,false]) {
        v = regular_prism(n,ANG_ARGS,ang=a,realign=align)[0];
        z = column(v,2);
        h = max(z)-min(z);
        normal = polar_to_xy(1,align ? 0 : 180/n);
        d = [for(t=[min(z),max(z)]) max([for(p=v) if(approx(p.z,t)) point2d(p)*normal])];
        taper = atan2(h,d[0]-d[1]);
        assert(h>0 && (approx(taper,a) || (INVERSE && approx(180-taper,a))),[n,a,h,taper]);
    }
    """.replace("ANG_ARGS", call).replace("INVERSE", "false" if "h=" in call else "true"))
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("args", ["r=10,r2=7", "d=20,d2=14", "side=15,side2=10"])
def test_conflicting_taper(tmp_path, openscad, args):
    result, _ = render(tmp_path, openscad, f"regular_prism(4,h=7,{args},ang=45);")
    assert result.returncode != 0 and "Cannot give ang" in result.stderr
