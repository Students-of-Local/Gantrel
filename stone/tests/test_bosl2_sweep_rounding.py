"""Verify the exported solid when outside and hole chamfers use different heights."""
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize("params,zmin,zmax,volume", [
    *[(h + "ends=os_chamfer(height=2),ends_hole=os_chamfer(height=.5)",
       0, 5 if h else 4, 3855 if h else 2991)
      for h in ["", "h=5,", "length=5,", "height=5,", "l=5,"]],
    # Matching chamfers consume all four units of nominal height.
    ("ends=os_chamfer(height=2)", 0, 4, 2880),
    ("h=5,extra=.25", -.25, 5.25, 5.5*(30**2 - 6**2)),
    # Each extra unit adds a 26x26 plate minus the 7x7 bore opening.
    ("h=5,ends=os_chamfer(height=2,extra=1),ends_hole=os_chamfer(height=.5)",
     -1, 6, 3855 + 2*627),
    ("h=5,bot=os_chamfer(height=2,extra=1.25),top=os_chamfer(height=2,extra=.5),"
     "ends_hole=os_chamfer(height=.5,extra=0)", -1.25, 5.5, 3855 + 1.75*627),
])
def test_chamfered_through_hole(tmp_path, openscad, params, zmin, zmax, volume):
    import trimesh

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad"
    src = tmp_path / "plate.scad"
    out = tmp_path / "plate.stl"
    src.write_text(f"include <{lib}>\n" + """
        offset_sweep([square(30,center=true),square(6,center=true)],
    """ + params + """,offset="delta");
    """)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    mesh = trimesh.load(out)
    assert mesh.is_volume and mesh.body_count == 1 and mesh.euler_number == 0
    assert mesh.bounds[:, 2] == pytest.approx([zmin, zmax])
    assert mesh.volume == pytest.approx(volume, abs=.02)


def test_join_on_plane(tmp_path, openscad):
    from test_bosl2_data import render
    result, _ = render(tmp_path, openscad, """
        v=join_prism(circle(r=15,$fn=24),base="plane",length=18,fillet=3,n=12);
        assert(approx(max(column(v[0],2)),18));
        assert(vnf_boundary(v)==[] && vnf_volume(v)>0);
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


def test_inside_prism_clears_entrance(tmp_path, openscad):
    import trimesh

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad"
    src = tmp_path / "slot.scad"
    out = tmp_path / "slot.stl"
    src.write_text(f"include <{lib}>\n" + """
        diff()
            linear_sweep(rect([20,10]), h=12)
                attach_prism(rect([4,2]), FWD, inside=true, l=12,
                             fillet=0, overlap=1, smooth_normals=false);
    """)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    mesh = trimesh.load(out)
    assert mesh.volume == pytest.approx(20*10*12 - 4*2*10)
    assert mesh.is_volume and mesh.body_count == 1 and mesh.euler_number == 0
