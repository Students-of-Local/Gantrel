"""Measure the exported tooth pattern independently of the gear functions."""
from pathlib import Path
import subprocess

import numpy as np
import pytest

from test_bosl2_partitions import solid


@pytest.mark.parametrize("tag,cut", [("", True), ('tag("keep")', False), ('tag("remove")', True)])
def test_internal_gear_tag(tmp_path, openscad, tag, cut):
    mesh = solid(tmp_path, openscad, "gears", f"""
        linear_extrude(1) diff() {{
            square(30,center=true);
            {tag} spur_gear2d(mod=1, teeth=20, internal=true);
        }}
    """)
    assert mesh.euler_number == (0 if cut else 2)
    if cut:
        assert 500 < mesh.volume < 650
    else:
        assert mesh.volume == pytest.approx(900)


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


@pytest.mark.parametrize("angle", [30, np.degrees(np.arctan(np.pi/5)), 35])
@pytest.mark.parametrize("rounding", ["true", "false"])
def test_rack_root(tmp_path, openscad, angle, rounding):
    args = f"mod=1,teeth=2,pressure_angle={angle},rounding={rounding},backing=3"
    mesh = solid(tmp_path, openscad, "gears", f"""
        p = rack2d({args});
        assert(is_path_simple(p,closed=true));
        assert(is_path_simple(rack2d(mod=1,teeth=10,pressure_angle={angle},
                                     rounding={rounding}),closed=true));
        linear_extrude(1) rack2d({args});
    """)
    depth = min(1.25, np.pi/(4*np.tan(np.radians(angle))))
    assert mesh.bounds[:, 1] == pytest.approx([-3-depth, 1], abs=.001)
    assert mesh.euler_number == 2


def test_closed_valley_worm(tmp_path, openscad):
    mesh = solid(tmp_path, openscad, "gears", """
        $fn=32;
        profile=_worm_thread_profile(PI, 0, 35, .25, 0);
        assert(approx(profile[0].x,-.5) && approx(last(profile).x,.5));
        assert(is_path_simple(profile));
        rack(mod=1, teeth=4, thickness=2, pressure_angle=35);
    """)
    assert mesh.euler_number == 2


def test_driven_geometry(tmp_path, openscad):
    def measure(name, angle, offset):
        mesh = solid(tmp_path, openscad, "gears", f"""
            linear_extrude(1) show_only("{name}") gear_spin({angle})
                spur_gear2d(mod=2,teeth=20)
                    attach_gear(0) tag("pinion") spur_gear2d(teeth=40,gear_spin={offset})
                        attach_gear(90) tag("track") rack2d(teeth=20);
        """)
        if name == "track":
            return mesh.bounds[0, 0]
        # Pitch radii 20 and 40 put the driven axis on X=60. Measure
        # tip phase modulo one tooth, independent of reported motion.
        x, y, _ = mesh.vertices.T
        tips = np.hypot(x-60, y) > 41.99
        return np.mean(np.exp(40j*np.arctan2(y[tips], x[tips]-60)))

    phase = measure("pinion", 0, 0)
    start = measure("track", 0, 0)
    for angle, offset in [(5, 0), (-4, 1)]:
        delta = np.radians(offset-angle/2)
        rotation = np.angle(measure("pinion", angle, offset)/phase)/40
        assert rotation == pytest.approx(delta, abs=.00001)
        travel = measure("track", angle, offset)-start
        assert travel == pytest.approx(-40*delta, abs=.001)


@pytest.mark.parametrize("rack_first", [True, False])
@pytest.mark.parametrize("helix,module,shift", [(0, 1, 1), (23, 2, -.4), (-17, 1.5, .3)])
def test_rack_shift_inverse(tmp_path, openscad, rack_first, helix, module, shift):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "shift.scad", tmp_path / "shift.echo"
    a, b = (0, 20) if rack_first else (20, 0)
    src.write_text(f"""include <{lib}/std.scad>
        include <{lib}/gears.scad>
        desired={module}*(10/cos({helix})+({shift}));
        x=get_profile_shift(desired,{a},{b},{helix},mod={module});
        assert(approx(x,{shift}),x);
        assert(approx(gear_dist({a},{b},{helix},x/3,2*x/3,mod={module}),desired));
        echo(true);
    """)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40, check=True)
    assert out.read_text().strip() == "ECHO: true"


@pytest.mark.parametrize("first", [True, False])
@pytest.mark.parametrize("ring", [10, 20, 60])
def test_ring_inverse_domain(tmp_path, openscad, first, ring):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "internal.scad", tmp_path / "internal.echo"
    a, b = (ring, 20) if first else (20, ring)
    src.write_text(f"""include <{lib}/std.scad>
        include <{lib}/gears.scad>
        function shift(d)=get_profile_shift(d,{a},{b},mod=1,internal{1 if first else 2}=true);
        assert(is_nan(shift(19.5)));
        assert(approx(shift(20),0));
        assert(shift(21)>0);
        echo(true);
    """)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40, check=True)
    result = out.read_text()
    if ring <= 20:
        assert "ERROR: Assertion" in result and "more teeth" in result
    else:
        assert result.strip() == "ECHO: true"
