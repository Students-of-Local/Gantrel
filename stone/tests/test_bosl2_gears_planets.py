"""Check rolling contact in the rotating carrier frame."""
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize("family", ["planetary_gears", "stepped_planetary"])
@pytest.mark.parametrize("mode,simple,stepped", [
    ("sun_carrier", 4, 5), ("carrier_sun", .25, .2),
    ("ring_carrier", 4/3, 1.25), ("carrier_ring", .75, .8),
    ("sun_ring", -3, -4), ("ring_sun", -1/3, -.25),
])
def test_drive(tmp_path, openscad, family, mode, simple, stepped):
    ratio = simple if family == "planetary_gears" else stepped
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "drive.scad", tmp_path / "drive.echo"
    members = ["sun", "ring", "carrier"]
    source, output = map(members.index, mode.split("_"))
    fixed = 3-source-output
    src.write_text(f"""include <{lib}/std.scad>
        include <{lib}/gears.scad>
        function train(t) = {family}(n=3,max_teeth=60,mod=1,uniform=true,
                                     {mode}={ratio},gear_spin=t);
        zero = train(0);
        s = zero[0][1];
        r = zero[1][1];
        pair = zero[2][1];
        p = is_list(pair) ? pair[0] : pair;
        q = is_list(pair) ? pair[1] : pair;
        assert(max([s,r,p,q])<=60 && min([s,r,p,q])>0);
        if (!is_list(pair)) assert(r==s+2*p);
        else assert(p!=q);
        assert(approx(zero[3][1],abs({ratio})));
        for(t=[-72, 115]) {{
            a = train(t);
            sun = a[0][3]-zero[0][3];
            ring = a[1][3]-zero[1][3];
            carrier = a[2][5][0]-zero[2][5][0];
            drive = [sun,ring,carrier];
            assert(approx(drive[{source}], t) && approx(drive[{fixed}], 0));
            assert(approx(drive[{output}], t/{ratio}));
            assert(len(a[2][4])==3);
            for(i=[0:2]) {{
                spin = a[2][3][i]-zero[2][3][i];
                assert(approx(s*(sun-carrier), -p*(spin-carrier)));
                assert(approx(r*(ring-carrier), q*(spin-carrier)));
                center = a[2][4][i];
                angle = carrier+i*120;
                assert(approx(center,norm(zero[2][4][0])*[cos(angle),sin(angle)]));
                assert(norm(center-a[2][4][(i+1)%3]) > max(p,q));
            }}
            echo(t);
        }}
    """)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40, check=True)
    assert out.read_text().splitlines() == ["ECHO: -72", "ECHO: 115"]
