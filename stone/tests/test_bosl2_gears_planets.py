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


@pytest.mark.parametrize("n,limit,low,high,s,p,q", [
    (3, 28, 2.7, 2.8, 9, 9, 10),
    (1, 29, 1, 2.61, 10, 9, 10),
])
@pytest.mark.parametrize("reverse", [False, True])
def test_interval_endpoint(tmp_path, openscad, n, limit, low, high, s, p, q, reverse):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "endpoint.scad", tmp_path / "endpoint.echo"
    bounds = [high, low] if reverse else [low, high]
    src.write_text(f"""include <{lib}/std.scad>
        include <{lib}/gears.scad>
        a = stepped_planetary({n},{limit},mod=1,min_teeth=9,uniform={str(n > 1).lower()},
                              sun_ring={bounds});
        assert([a[0][1],a[2][1],a[1][1]]==[{s},[{p},{q}],{limit}]);
        assert(approx(a[3][1],{high}));
        echo(true);
    """)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40, check=True)
    assert out.read_text().strip() == "ECHO: true"


def test_initial_mesh(tmp_path, openscad):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "phase.scad", tmp_path / "phase.echo"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/gears.scad>\n" + """
        uneven = stepped_planetary(4,28,mod=1,min_teeth=9,sun_ring=2.8,exact=true);
        assert(!approx(uneven[2][5][1],90));
        for (a=[planetary_gears(3,60,mod=1,sun_ring=-3,uniform=true),
                stepped_planetary(3,60,mod=1,sun_ring=-4,uniform=true), uneven]) {
            s=a[0]; r=a[1]; planets=a[2];
            pair=planets[1]; p=is_list(pair)?pair[0]:pair; q=is_list(pair)?pair[1]:pair;
            for (i=idx(planets[4])) {
                c=planets[4][i]; spin=planets[3][i];
                bearing=atan2(c.y,c.x)-90;  // Tooth zero points along +Y.
                external=s[1]*(bearing-s[3])+p*(bearing+180-spin);
                internal=r[1]*(bearing-r[3])-q*(bearing-spin);
                assert(approx(cos(external),-1) && approx(cos(internal),1));
            }
        }
        echo(true);
    """)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40, check=True)
    assert out.read_text().strip() == "ECHO: true"


@pytest.mark.parametrize("limit,k,width", [
    (2704, 2704*901/(900*903), 0),
    (2704, 2704*901/(900*903), 1e-12),
    (4096, 3.002, 0),
])
def test_large_interval(tmp_path, openscad, limit, k, width):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "large.scad", tmp_path / "large.echo"
    src.write_text(f"""include <{lib}/std.scad>
        include <{lib}/gears.scad>
        k={k};
        a=stepped_planetary(1,{limit},mod=1,sun_ring=[k,k+{width}]);
        assert(a[3][1]>=k && a[3][1]<=k+{width});
        assert(a[1][1]*a[2][1][0]/(a[0][1]*a[2][1][1])==k);
        echo(true);
    """)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40, check=True)
    assert out.read_text().strip() == "ECHO: true"


def test_fraction_window(tmp_path, openscad):
    from fractions import Fraction
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "window.scad", tmp_path / "window.echo"
    checks = []
    for lo, hi in [(1, 1), (.5, 2), (.01, .2), (3, 31), (2.75, 2.8)]:
        fs = sorted({Fraction(a, b) for a in range(1, 32) for b in range(1, 32)
                     if lo <= a/b <= hi})
        pairs = [[f.numerator, f.denominator] for f in fs]
        checks.append(f"assert(_stepped_planetary_window({lo},{hi},31)=={pairs});")
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/gears.scad>\n"
                   + "\n".join(checks) + "\necho(true);")
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40, check=True)
    assert out.read_text().strip() == "ECHO: true"
