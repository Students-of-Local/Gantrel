"""Measure the exported tooth pattern independently of the gear functions."""
from pathlib import Path
import subprocess

import numpy as np
import pytest

from test_bosl2_partitions import solid


@pytest.mark.parametrize("teeth,module,helix", [(20, 1, 0), (25, 1.5, 0), (24, 1, 20), (24, 1, -20)])
def test_spur(tmp_path, openscad, teeth, module, helix):
    mesh = solid(tmp_path, openscad, "gears", f"""
        $fn=64;
        spur_gear(teeth={teeth},mod={module},thickness=6,shaft_diam=4,
                  profile_shift=0,helical={helix});
    """)
    assert mesh.euler_number == 0
    x, y, z = mesh.vertices.T
    assert mesh.bounds[:, 2] == pytest.approx([-3, 3], abs=.001)
    r = np.hypot(x, y)
    pitch = teeth*module/(2*np.cos(np.radians(helix)))
    assert min(r) == pytest.approx(2, abs=.001)
    assert max(r) == pytest.approx(pitch+module, abs=.001)
    phases = []
    for end in (-3, 3):
        tips = (abs(z-end) < .001) & (r > pitch+module-.001)
        angles = np.arctan2(y[tips], x[tips])
        gaps = np.diff(np.sort(angles % (2*np.pi)), append=min(angles % (2*np.pi))+2*np.pi)
        assert sum(gaps > np.pi/teeth) == teeth
        phases.append(np.mean(np.exp(1j*angles*teeth)))
    twist = 6*np.tan(np.radians(helix))/pitch
    assert np.angle(phases[1]/phases[0]*np.exp(1j*twist*teeth)) == pytest.approx(0, abs=.001)


@pytest.mark.parametrize("angle", [-20, 20])
@pytest.mark.parametrize("shaft", [0, 4])
def test_herringbone_caps(tmp_path, openscad, angle, shaft):
    mesh = solid(tmp_path, openscad, "gears", f"""
        $fn=16;
        vnf_polyhedron(spur_gear(mod=1, teeth=10, thickness=6, helical={angle},
                                 shaft_diam={shaft}, slices=4, herringbone=true));
    """)
    assert mesh.euler_number == (0 if shaft else 2)
    assert mesh.bounds[:, 2] == pytest.approx([-3, 3], abs=.001)


def test_driven_pair_and_rack(tmp_path, openscad):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "drive.scad", tmp_path / "drive.echo"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/gears.scad>\n" + """
        for (a=[-45,30], offset=[0,12])
            gear_spin(a) spur_gear2d(mod=2,teeth=20)
                attach_gear(0) spur_gear2d(teeth=40,gear_spin=offset) {
                    assert(approx($gear_rotation,-a/2) && approx($gear_ratio,-.5));
                    // Rack travel is the driven pitch radius times its angle in radians.
                    attach_gear(90) rack2d(teeth=20) {
                        assert(approx($gear_travel,40*(-a/2)*PI/180));
                        echo("checked",a,offset);
                    }
                }
    """)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], check=True, timeout=40)
    assert out.read_text().splitlines() == [
        f'ECHO: "checked", {a}, {offset}' for a in (-45, 30) for offset in (0, 12)]


@pytest.mark.parametrize("hidden", [5, 17])
def test_partial_shaft(tmp_path, openscad, hidden):
    mesh = solid(tmp_path, openscad, "gears",
                 f"$fn=40; spur_gear(mod=1, teeth=20, hide={hidden}, shaft_diam=4);")
    assert mesh.euler_number == 2
    x, y, _ = mesh.vertices.T
    assert min(np.hypot(x, y)) == pytest.approx(2, abs=.01)


def test_negative_clearance(tmp_path, openscad):
    mesh = solid(tmp_path, openscad, "gears", """
        spur_gear(mod=5, teeth=7, thickness=3, pressure_angle=55,
                  profile_shift=0, clearance=-2.3);
    """)
    assert mesh.euler_number == 2
    assert mesh.extents[2] == pytest.approx(3)


@pytest.mark.parametrize("vnf", [False, True])
@pytest.mark.parametrize("anchor,helix,mirror", [
    ("TOP", 0, False), ("BOT", 0, False), ("CENTER", 0, False),
    ("RIGHT+BACK", 30, False), ("RIGHT+FRONT", 30, False),
    ("RIGHT+BACK", 30, True), ("RIGHT+FRONT", 30, True),
])
def test_rack_anchor(tmp_path, openscad, vnf, anchor, helix, mirror):
    gear = (f"rack(mod=1,teeth=10,thickness=10,helical={helix},backing=4,"
            f"herringbone={str(mirror).lower()},anchor={anchor})")
    mesh = solid(tmp_path, openscad, "gears", f"vnf_polyhedron({gear});" if vnf else gear+";")
    x, y, z = mesh.vertices.T
    if helix:
        assert max(x[np.isclose(y, 0, atol=.001)]) == pytest.approx(0, abs=.001)
    else:
        low = {"TOP": -6.25, "BOT": 0, "CENTER": -5.25}[anchor]
        assert [min(z), max(z)] == pytest.approx([low, low+6.25], abs=.001)
