"""Measure both ring contacts in a compound planetary assembly."""
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize("mode,ratio", [
    ("sun_ring", -60.75), ("sun_ring", 60), ("ring_sun", 1/60), ("carrier_ring", 12),
    ("ring_carrier", 1/12),
])
def test_wolfrom(tmp_path, openscad, mode, ratio):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "wolfrom.scad", tmp_path / "wolfrom.echo"
    size = "mod2" if mode == "ring_carrier" else "mod1"
    source, target = map(["sun", "ring", "carrier"].index, mode.split("_"))
    src.write_text(f"""include <{lib}/std.scad>
        include <{lib}/gears.scad>
        function train(t) = wolfrom_planetary(3,36,{size}=1,min_teeth=8,
                                             {mode}={ratio},exact=true,gear_spin=t);
        z = train(0);
        assert(approx(z[3][1], {ratio}));
        assert(approx(z[4][1][{int(size == "mod2")}],1));
        for(t=[0,-120,73]) {{
            a=train(t); sun=a[0]; rings=a[1]; planets=a[2]; carrier=a[5][2];
            drive = [sun[3],rings[3][1]-z[1][3][1],carrier];
            assert(approx(drive[{source}],t));
            assert(approx(drive[{target}],t/{ratio}));
            assert(approx(rings[3][0],z[1][3][0]));
            assert(len(planets[4])==3);
            for(i=[0:2]) {{
                c=planets[4][i]; spin=planets[3][i];
                bearing=atan2(c.y,c.x)-90;  // Tooth zero points along +Y.
                external=sun[1]*(bearing-sun[3])+planets[1][0]*(bearing+180-spin);
                assert(approx(cos(external),-1));
                delta=planets[3][i]-z[2][3][i];
                assert(approx(planets[4][i],rot(carrier,p=z[2][4][i])));
                assert(approx(sun[1]*(sun[3]-carrier),-planets[1][0]*(delta-carrier)));
                for(j=[0,1]) {{
                    internal=rings[1][j]*(bearing-rings[3][j])-planets[1][j]*(bearing-spin);
                    assert(approx(cos(internal),1));
                    travel=rings[3][j]-z[1][3][j];
                    assert(approx(rings[1][j]*(travel-carrier),planets[1][j]*(delta-carrier)));
                }}
            }}
            echo(t);
        }}
    """)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40, check=True)
    assert out.read_text().splitlines() == ["ECHO: 0", "ECHO: -120", "ECHO: 73"]


def evaluate(tmp_path, openscad, expression):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "bounds.scad", tmp_path / "bounds.echo"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/gears.scad>\n" + expression)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40, check=True)
    return out.read_text()


@pytest.mark.parametrize("mode,interval", [
    ("sun_carrier", [2, 7]), ("carrier_sun", [.5, 1/7]),
])
def test_carrier_interval(tmp_path, openscad, mode, interval):
    result = evaluate(tmp_path, openscad, f"""
        a=wolfrom_planetary(3,36,mod1=1,{mode}={interval},gear_spin=90);
        c=a[5][2]; s=a[0][3]; k=(a[0][1]+a[1][1][0])/a[0][1];
        assert(k>2 && k<=7 && approx(s,c*k));
        assert(approx({"s" if mode == "sun_carrier" else "c"},90));
        assert(approx(a[3][1],{"k" if mode == "sun_carrier" else "1/k"}));
        for(i=[0:2]) assert(norm(a[2][4][i]-a[2][4][(i+1)%3])>a[2][1][0]);
        echo(true);
    """)
    assert result.strip() == "ECHO: true"


@pytest.mark.parametrize("request_arg", [
    "sun_carrier=2", "carrier_sun=.5", "sun_carrier=[1,2]", "carrier_sun=[.5,.6]",
])
def test_unreachable_carrier(tmp_path, openscad, request_arg):
    result = evaluate(tmp_path, openscad, f"echo(wolfrom_planetary(3,36,mod1=1,{request_arg}));")
    assert "ERROR: Assertion" in result and "sun/carrier ratio" in result


def test_impossible_exact_ratio(tmp_path, openscad):
    result = evaluate(tmp_path, openscad,
                      "echo(wolfrom_planetary(3,36,mod1=1,sun_ring=20000,exact=true));")
    assert "ERROR: Assertion" in result and "No exact-ratio" in result
