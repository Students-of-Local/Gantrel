"""Verify the exported solid when outside and hole chamfers use different heights."""
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize("height", ["", "h=4,", "length=4,"])
def test_chamfered_through_hole(tmp_path, openscad, height):
    import trimesh

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad"
    src = tmp_path / "plate.scad"
    out = tmp_path / "plate.stl"
    src.write_text(f"include <{lib}>\n" + """
        offset_sweep([square(30,center=true),square(6,center=true)],
    """ + height + """
            ends=os_chamfer(height=2),ends_hole=os_chamfer(height=0.5),offset="delta");
    """)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    mesh = trimesh.load(out)
    assert mesh.is_volume and mesh.body_count == 1 and mesh.euler_number == 0
    # Two square frustums minus a 6x6 bore with two half-unit chamfers.
    assert mesh.volume == pytest.approx(2991, abs=.02)
