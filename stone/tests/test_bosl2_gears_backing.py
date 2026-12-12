"""A conical bevel gear backing must stop before the shaft axis."""
from pathlib import Path
import subprocess

import numpy as np
import pytest

from test_bosl2_partitions import solid


_GEAR = "mod=1,teeth=20,mate_teeth=40,spiral=0,cutter_radius=0"


@pytest.mark.parametrize("backing", ["limit", "10"])
def test_invalid_conical_backing(tmp_path, openscad, backing):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "cone.scad", tmp_path / "cone.stl"
    src.write_text(f"""include <{lib}/std.scad>
        include <{lib}/gears.scad>
        v=bevel_gear({_GEAR},backing=1,cone_backing=false)[0];
        low=min(column(v,2));
        // The 20:40 pair loses two radial units per unit of backing.
        limit=max([for(p=v) if(approx(p.z,low)) norm(point2d(p))])/2;
        bevel_gear({_GEAR},backing={backing});
    """)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=40)
    assert "ERROR: Assertion" in result.stderr and "backing reaches" in result.stderr
    assert not out.exists()


def test_backing_radii(tmp_path, openscad):
    def radius(params):
        mesh = solid(tmp_path, openscad, "gears", f"bevel_gear({_GEAR},{params});")
        x, y, z = mesh.vertices.T
        return max(np.hypot(x, y)[np.isclose(z, min(z))])

    cylinder = radius("backing=10,cone_backing=false")
    assert radius("backing=4") == pytest.approx(cylinder-8, abs=.001)


@pytest.mark.parametrize("body,reason", [
    ("spur_gear2d(mod=1,teeth=20,shaft_diam=30);", "shaft reaches"),
    ("spur_gear2d(mod=1,teeth=20,shaft_diam=18);", "shaft reaches"),
    (f"bevel_gear({_GEAR},backing=1,thickness=10);", "only one"),
    (f"bevel_gear({_GEAR},bottom=2,backing=1);", "only one"),
])
def test_conflicting_dimensions(tmp_path, openscad, body, reason):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "dims.scad", tmp_path / "dims.echo"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/gears.scad>\n" + body)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40)
    assert "ERROR: Assertion" in out.read_text() and reason in out.read_text()
