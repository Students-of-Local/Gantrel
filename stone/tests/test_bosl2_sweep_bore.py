"""A hole's explicit zero radius must override the part's cut setting."""
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize("kind", ["circle", "teardrop", "smooth"])
def test_straight_bore(tmp_path, openscad, kind):
    import trimesh

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad"
    src, out = tmp_path / "bore.scad", tmp_path / "bore.stl"
    defaults, hole = ("joint=3", "os_smooth(cut=0)") if kind == "smooth" else ("cut=1", f"os_{kind}(r=0)")
    src.write_text(f"""include <{lib}>
        offset_sweep([square(30,center=true), square(6,center=true)],h=4,{defaults},
                     ends=os_chamfer(height=1),ends_hole={hole},offset="delta");
    """)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    mesh = trimesh.load(out)
    assert mesh.is_volume and mesh.euler_number == 0 and mesh.body_count == 1
    outer = 2*30**2 + 2*(30**2 + 30*28 + 28**2)/3
    assert mesh.volume == pytest.approx(outer - 4*6**2, abs=.02)


def test_smooth_bore_volume(tmp_path, openscad):
    import trimesh

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad"
    volumes = []
    for i, profile in enumerate(["outer", "[outer,square(6,center=true)]"]):
        src, out = tmp_path / f"{i}.scad", tmp_path / f"{i}.stl"
        src.write_text(f"""include <{lib}>
            outer=square(30,center=true);
            offset_sweep({profile},h=6,joint=2,ends=os_smooth(joint=1),
                         ends_hole=os_smooth(cut=0),offset="delta");
        """)
        result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                                capture_output=True, text=True, timeout=30)
        assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
        mesh = trimesh.load(out)
        assert mesh.is_volume
        volumes.append(mesh.volume)
    assert volumes[0] - volumes[1] == pytest.approx(6**3, abs=.02)
