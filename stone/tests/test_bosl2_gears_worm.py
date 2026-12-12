"""Measure the worm cutter's circular envelope on the exported wheel."""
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
    from pathlib import Path
    import subprocess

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
