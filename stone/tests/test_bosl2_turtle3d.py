"""Exercise the optional 3D turtle against bundled OpenSCAD sources."""
from pathlib import Path

import pytest

from test_bosl2_data import render


@pytest.mark.parametrize(("case", "error"), [
    ('echo(turtle3d(["invalid"],repeat=1.5));', "repeat argument must be a nonnegative integer"),
    ('echo(turtle3d([["arc",10,"left",90,"reverse"]]));', "reverse requires move"),
    ('echo(turtle3d([["arc",10,"zrot",90,"reverse"]]));', "reverse requires move"),
    ('assert(turtle3d([["move",2,"reverse"],"move",1])==[[0,0,0],[-2,0,0],[-3,0,0]]);', None),
    ('assert(turtle3d(["invalid"],repeat=0)==[[0,0,0]]);', None),
    ("""
    $fn=8;
    for (turn=["left","zrot"], sweep=[2880,-2880,630,-630], r=[10,-10], k=[0,32]) {
        n = k==0 ? ceil(8*abs(sweep)/360) : k;
        expected = [for (i=[0:n]) let(a=abs(sweep)*i/n)
            r*[sin(a),sign(sweep)*(1-cos(a)),0]];
        cmd = ["arcsteps",k,str("arc",turn),r,sweep];
        assert(approx(turtle3d(cmd),expected));
        assert(approx(turtle3d(["arcsteps",k,["arc",r,turn,sweep]]),expected));
        assert(approx(turtle3d(["arcsteps",11,["arc",r,turn,sweep,"steps",n]]),expected));
    }
    """, None),
])
def test_turtle3d(tmp_path, openscad, case, error):
    path = Path(__file__).resolve().parents[1] / "vendor/BOSL2/turtle3d.scad"
    result, mesh = render(tmp_path, openscad, f"include <{path}>\n" + case)
    if error:
        assert result.returncode != 0 and error in result.stderr, result.stderr
    else:
        assert result.returncode == 0 and mesh.stat().st_size, result.stderr
