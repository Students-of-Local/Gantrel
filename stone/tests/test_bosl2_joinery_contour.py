"""Compare sampled contour bounds and placement to analytic rectangles."""
from pathlib import Path
import subprocess

import pytest


def export(tmp_path, openscad, body):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "sample.scad", tmp_path / "sample.stl"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/isosurface.scad>\n" + body)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    return out


def test_array_grid(tmp_path, openscad):
    export(tmp_path, openscad, """
        a=contour([[0,0],[1,1]], [.5,INF], [[0,0],[10,10]], use_centers=false);
        assert(approx(pointlist_bounds(a[0]),[[5,0],[10,10]]) && approx(region_area(a),50),a);
        centered=contour([[0,0],[1,1]], [.5,INF], 10, use_centers=false);
        assert(approx(a,move([5,5],p=centered)));
        f=[[0,0],[1,1],[2,2]];
        for(exact=[true,false]) {
            b=contour(f,[.5,INF],[[1,2],[9,8]],use_centers=false,exact_bounds=exact);
            c=contour(f,[.5,INF],pixel_size=[4,6],use_centers=false,exact_bounds=exact);
            assert(approx(b,move([5,5],p=c)) && approx(region_area(b),36),b);
        }
        cube(1);
    """)


def test_contour_spin_with_child(tmp_path, openscad):
    import trimesh

    out = export(tmp_path, openscad, """
        linear_extrude(1)
            contour([[0,0],[1,1]], [.5,INF], pixel_size=[8,6], use_centers=false, spin=90)
                translate([6,0]) square(1,center=true);
    """)
    body, child = sorted(trimesh.load(out).split(), key=lambda m: -m.volume)
    assert body.bounds.ravel() == pytest.approx([-3,0,0,3,4,1])
    assert child.centroid == pytest.approx([0,6,.5])
