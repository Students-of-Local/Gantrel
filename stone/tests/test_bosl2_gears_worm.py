"""Measure the worm cutter's circular envelope on the exported wheel."""
from pathlib import Path
import subprocess

import numpy as np
import pytest

from test_bosl2_partitions import solid


def test_worm_gear_root_clearance(tmp_path, openscad):
    mesh = solid(tmp_path, openscad, "gears", """
        $gear_steps=6;
        worm_gear(mod=1,teeth=24,worm_diam=16,worm_starts=2,thickness=6,
                  clearance=.4,profile_shift=0,slices=4,search_steps=12);
    """)
    x, y, z = mesh.vertices.T
    r = np.hypot(x, y)
    # Project the wheel's pitch radius by the worm lead angle.
    centers = 8 + 12/np.sqrt(1-(2/16)**2)
    # Root points lie one worm radius, addendum and clearance from its axis.
    for level in [-3, 0, 3]:
        root = min(r[np.isclose(z, level, atol=.0001) & (r > .001)])
        assert np.hypot(centers-root, level) == pytest.approx(8+1+.4, abs=.001)


@pytest.mark.parametrize("diameter", ["100", "2*(12/sqrt(1-1/256)-1.25)"])
def test_worm_bore_reaches_root(tmp_path, openscad, diameter):

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "bore.scad", tmp_path / "bore.stl"
    src.write_text(f"""include <{lib}/std.scad>
        include <{lib}/gears.scad>
        $gear_steps=6;
        worm_gear(mod=1,teeth=24,worm_diam=16,profile_shift=0,shaft_diam={diameter},
                  thickness=6,slices=4,search_steps=12);
    """)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=40)
    assert "ERROR: Assertion" in result.stderr and "below the tooth roots" in result.stderr
    assert not out.exists()


@pytest.mark.parametrize("wheel", [
    "worm_gear(mod=1,teeth=24,worm_diam=16,thickness=6,shaft_diam=20,slices=4,search_steps=12)",
    "globoid_worm_gear(mod=3,teeth=20,worm_diam=30,worm_length=25,thickness=6,shaft_diam=20,mesh_tol=.3)",
])
def test_worm_wheel_bore(tmp_path, openscad, wheel):
    mesh = solid(tmp_path, openscad, "gears", f"$fn=32; $gear_steps=6; {wheel};")
    assert mesh.euler_number == 0
    assert mesh.extents[2] == pytest.approx(6, abs=.001)
    assert min(np.hypot(*mesh.vertices[:, :2].T)) == pytest.approx(10, abs=.001)


def test_globoid_chamfer_setback(tmp_path, openscad):
    from trimesh.intersections import mesh_plane

    def wheel(width, chamfer=0):
        return solid(tmp_path, openscad, "gears", f"""
            globoid_worm_gear(mod=3,teeth=20,worm_diam=30,worm_length=25,
                              thickness={width},mesh_tol=.3,chamfer={chamfer});
        """)

    def rim(mesh, level):
        x, y, z = mesh.vertices.T
        return max(np.hypot(x, y)[np.isclose(z, level)], default=0)

    def section(mesh, level):
        segments = mesh_plane(mesh, [0, 0, 1], [0, 0, level])
        return np.linalg.norm(segments[:, :, :2], axis=2).max()

    full, trimmed, reference = wheel(6), wheel(6, .1), wheel(5.8)
    for side in [-1, 1]:
        assert rim(trimmed, 3*side) == pytest.approx(rim(full, 3*side)-.1, abs=.001)
        assert section(trimmed, 2.89*side) == pytest.approx(section(reference, 2.89*side), abs=.001)
        assert rim(trimmed, 2.9*side) == pytest.approx(rim(reference, 2.9*side), abs=.001)


def test_globoid_root_chords(tmp_path, openscad):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "chords.scad", tmp_path / "chords.echo"
    src.write_text(f"""include <{lib}/std.scad>
        include <{lib}/gears.scad>
        globoid_worm_gear(mod=3,teeth=20,worm_diam=30,worm_length=25,
                          thickness=6,mesh_tol=.3,shaft_diam=52.801);
    """)
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=40, check=True)
    assert "below the sampled tooth roots" in out.read_text()
