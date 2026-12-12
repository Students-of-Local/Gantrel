"""Check nut dimensions and the pitch passed through clearance holes."""
from pathlib import Path
import subprocess

import pytest


def check(tmp_path, openscad, body, ext="csg"):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "nut.scad", tmp_path / f"nut.{ext}"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/screws.scad>\n$fn=24;\n" + body)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    return result.stderr


def test_uts_width_with_custom_thickness(tmp_path, openscad):
    check(tmp_path, openscad, """
        for(pair=[["#8",11/32],["#6",5/16],["#10",3/8],["1/4",7/16]]) {
            n=nut_info(pair[0],thickness=4);
            assert(approx(struct_val(n,"width"),pair[1]*25.4),n);
            assert(approx(struct_val(n,"thickness"),4));
            assert(struct_val(nut_info(pair[0],thickness=4,width=12),"width")==12);
        }
    """)


@pytest.mark.parametrize("options", ["", ",hole_oversize=.2", ",thread=false"])
def test_mating_pitch_through_clearance(tmp_path, openscad, options):
    log = check(tmp_path, openscad, """
        module verify_pitch(p) {
            actual=struct_val($screw_spec,"pitch");
            assert(approx(actual,p),[actual,p]);
            echo("checked pitch");
        }
        fine=screw_info("M6",thread="fine");
        screw_hole(fine,length=12""" + options + """) {
            verify_pitch(0);
            nut() verify_pitch(struct_val(nut_info("M6",thread="fine"),"pitch"));
            screw(length=12) verify_pitch(.75);
            nut(thread=1) verify_pitch(1);
            screw(length=12,thread=false) verify_pitch(0);
        }
    """)
    assert log.count("checked pitch") == 5


def test_tap_mask_keeps_resolved_uts_pitch(tmp_path, openscad):
    log = check(tmp_path, openscad, """
        screw_hole("#8",length=12,thread="fine",tolerance="tap")
            nut(thread=true) {
                assert(approx(struct_val($screw_spec,"pitch"),25.4/36));
                echo("fine UTS");
            }
    """)
    assert "fine UTS" in log


@pytest.mark.parametrize("spec", ['screw_info("M6",thread="fine")', '"M6x0.75"'])
def test_nested_hole_pitch(tmp_path, openscad, spec):
    import numpy as np
    import trimesh

    log = check(tmp_path, openscad, f"""
        module pitch(p) {{
            actual=struct_val($screw_spec,"pitch");
            assert(approx(actual,p),[actual,p]);
            echo("pitch checked");
        }}
        screw_hole({spec},length=12) {{
            right(15) screw_hole(length=8) pitch(0);
            right(30) screw_hole(length=8,thread=true) pitch(.75);
        }}
    """, "stl")
    assert log.count("pitch checked") == 2
    mesh = trimesh.load(tmp_path / "nut.stl")
    assert mesh.is_volume
    parent, smooth, tapped = sorted(mesh.split(), key=lambda m: m.centroid[0])
    assert smooth.extents[:2] == pytest.approx(parent.extents[:2])
    sx, sy, _ = smooth.vertices.T
    radii = np.hypot(sx-15, sy)
    assert np.ptp(radii[radii > .1]) < .0001
    # Each full turn intersects the positive X ray at both edges of a crest.
    x, y, z = tapped.vertices.T
    crests = np.sort(z[(x > x.max()-.0001) & (abs(y)<.0001) & (abs(z)<3)])
    assert len(crests) >= 12
    assert np.diff(crests[::2]) == pytest.approx(.75, abs=.0001)
