"""Compare exported partition pieces with analytic areas and cut locations."""
from pathlib import Path
import subprocess

import pytest


def pieces(tmp_path, openscad, body, error=None):
    import trimesh

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "cut.scad", tmp_path / "cut.stl"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/partitions.scad>\n" + body)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=40)
    if error:
        assert "ERROR:" in result.stderr and error in result.stderr, result.stderr
        return
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    mesh = trimesh.load(out)
    assert mesh.is_volume
    return sorted(mesh.split(), key=lambda m: m.volume)


@pytest.mark.parametrize("flip", ["false", "true", '"both"'])
def test_offset_covers_edges(tmp_path, openscad, flip):
    parts = pieces(tmp_path, openscad, f"""
        linear_extrude(1) difference() {{
            square(10,center=true);
            half_mask([10.2,10.2],planar=true,offset=-1,flip={flip},$fn=64);
        }}
    """)
    expected = {"false": [(1,5)], "true": [(-5,-1)], '"both"': [(-5,-1),(1,5)]}
    assert len(parts) == len(expected[flip])
    for mesh, (lo, hi) in zip(sorted(parts, key=lambda m: m.centroid[1]), expected[flip]):
        assert mesh.bounds.ravel() == pytest.approx([-5,lo,0,5,hi,1])
        assert mesh.volume == pytest.approx(40)


@pytest.mark.parametrize("angle", [45, 0, -30])
def test_partition_spin(tmp_path, openscad, angle):
    parts = pieces(tmp_path, openscad, f"""
        partition(size=[100,100,20],spin={angle},cutpath="flat")
            cube([100,100,20],center=true);
    """)
    assert [m.volume for m in parts] == pytest.approx([100000,100000], abs=.1)


@pytest.mark.parametrize("repeat,count", [("odd",3), ("even",4)])
def test_triangle_repetition(tmp_path, openscad, repeat, count):
    cut = f"""
        linear_extrude(1)
            half_of(BACK,planar=true,pattern=[[0,0],[1,1],[2,0]],repeat="{repeat}",
                    cut_width=8,flip="both",spread=4) square(10,center=true);
    """
    parts = pieces(tmp_path, openscad, cut)
    # Each 2 by 1 tooth transfers one square unit from one piece to the other.
    assert [m.volume for m in parts] == pytest.approx([50-count,50+count])
    whole, = pieces(tmp_path, openscad, cut.replace("spread=4", "spread=0"))
    assert whole.volume == pytest.approx(100)


@pytest.mark.parametrize("args,error", [
    ("repeat=2,cut_width=8", "numeric repeat cannot"),
    ('repeat="odd"', "repeat policy requires"),
    ("pattern_size=2,pattern_width=2", "Do not combine"),
])
def test_incompatible_options(tmp_path, openscad, args, error):
    pieces(tmp_path, openscad, f'half_mask(pattern="triangle 2x1",{args});', error)


@pytest.mark.parametrize("flip,lo,hi", [("false",1,5), ("true",-5,-1)])
def test_half_of_offset(tmp_path, openscad, flip, lo, hi):
    part, = pieces(tmp_path, openscad, f"""
        linear_extrude(1)
            half_of(BACK,planar=true,s=10.2,offset=-1,flip={flip}) square(10,center=true);
    """)
    assert part.bounds.ravel() == pytest.approx([-5,lo,0,5,hi,1])
    assert part.volume == pytest.approx(40)


def test_partition_slop_only_at_seam(tmp_path, openscad):
    parts = pieces(tmp_path, openscad, """
        partition(size=[100,100,20],spread=0,cutpath="flat",$slop=.2)
            cube([100,100,20],center=true);
    """)
    front, back = sorted(parts, key=lambda m: m.centroid[1])
    assert front.bounds.ravel() == pytest.approx([-50,-50,-10,50,-.2,10], abs=1e-5)
    assert back.bounds.ravel() == pytest.approx([-50,.2,-10,50,50,10], abs=1e-5)
    assert [m.volume for m in parts] == pytest.approx([100*49.8*20]*2)
