"""Measure section cuts, through holes and strut geometry in the exported solids."""
from math import pi, sin
from pathlib import Path
import subprocess

import pytest


def solid(tmp_path, openscad, library, body):
    import trimesh

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "sample.scad", tmp_path / "sample.stl"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/{library}.scad>\n" + body)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=40)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    mesh = trimesh.load(out)
    assert mesh.is_volume and mesh.body_count == 1
    return mesh


@pytest.mark.parametrize("library,body,bounds,volume", [
    ("partitions", "left_half(x=2) cube([10,6,4],center=true);", [-5,-3,-2,2,3,2], 168),
    ("partitions", "right_half(x=2) cube([10,6,4],center=true);", [2,-3,-2,5,3,2], 72),
    ("masks", """difference() {
        cube([10,10,4]);
        chamfer_edge_mask(l=10,chamfer=2);
    }""", [0,0,0,10,10,4], 392),
    ("walls", "narrowing_strut(w=8,l=20,wall=3,ang=45);", [-4,-10,0,4,10,7], 800),
])
def test_section(tmp_path, openscad, library, body, bounds, volume):
    mesh = solid(tmp_path, openscad, library, body)
    assert mesh.euler_number == 2
    assert mesh.bounds.ravel() == pytest.approx(bounds, abs=.002)
    assert mesh.volume == pytest.approx(volume, abs=.2)


def test_ring_bore(tmp_path, openscad):
    def hook(radius):
        mesh = solid(tmp_path, openscad, "hooks",
                     f"$fn=64; ring_hook([16,4],hole_z=10,or=6,ir={radius});")
        assert mesh.euler_number == 0
        assert mesh.extents == pytest.approx([16,4,16], abs=.01)
        return mesh.volume

    # The volume difference is the 64-sided annulus times the thickness.
    assert hook(2) - hook(3) == pytest.approx(4*32*sin(2*pi/64)*(3**2-2**2), abs=.01)


@pytest.mark.parametrize("diagonal", ["true", "false"])
def test_tall_triangle(tmp_path, openscad, diagonal):
    mesh = solid(tmp_path, openscad, "walls",
                 f"thinning_triangle(h=100,l=20,thick=5,wall=3,diagonly={diagonal},center=true);")
    _, y, z = mesh.vertices.T
    assert mesh.extents == pytest.approx([5, 20, 100], abs=.01)
    # The entire mesh must lie below the diagonal through (-10,50) and (10,-50).
    assert max(z + 5*y) == pytest.approx(0, abs=.001)


def test_impossible_hook_wall(tmp_path, openscad):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "invalid.scad", tmp_path / "invalid.echo"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/hooks.scad>\n"
                   "ring_hook([16,4],hole_z=10,or=6,wall=7);")
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], timeout=30)
    assert "Hole doesn't fit" in out.read_text()


@pytest.mark.parametrize("body,size", [
    ("linear_extrude(1) sparse_wall2d([50,100]);", [50,100,1]),
    ("sparse_wall();", [4,100,50]),
])
def test_sparse_wall_bounds(tmp_path, openscad, body, size):
    mesh = solid(tmp_path, openscad, "walls", body)
    assert mesh.extents == pytest.approx(size, abs=.001)
    assert mesh.euler_number < 0
