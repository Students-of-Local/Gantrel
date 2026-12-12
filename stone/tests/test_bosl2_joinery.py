"""Measure exported parts against simple cross sections and a planar field."""
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize("library,body,size,volume", [
    ("joiners", 'dovetail("male",width=15,height=6,slide=20,slope=6,extra=0);',
     [15,20,6], (15+13)*6*20/2),
    ("hinges", """
        difference() {
            translate([-5,-5,0]) cube([10,10,3]);
            living_hinge_mask(l=12,thick=3,layerheight=.2,foldangle=90,hingegap=.4);
        }
    """, [10,10,3], 300-10*2.6*(.4+2.6)),
    ("isosurface", """
        isosurface(function(x,y,z) x, [-INF,1.25], [[-2,-3,-4],[2,3,4]],
                   voxel_size=1,exact_bounds=true);
    """, [3.25,6,8], 3.25*6*8),
    ("isosurface", """
        isosurface(function(x,y,z) 1e-6*x, [-.25e-6,1.25e-6], [[-2,-3,-4],[2,3,4]],
                   voxel_size=1,exact_bounds=true);
    """, [1.5,6,8], 72),
    ("isosurface", """
        // Simulate feature discovery on stock OpenSCAD. This request needs VNF transforms.
        $_SUPPORTED_FEATURE = true;
        function supported_feature(name) = name=="levelset";
        module levelset(f,bounds,isovalue,edge) { assert(false,"lost transform"); }
        isosurface(function(x,y,z) x, [-INF,1.25], [[-2,-3,-4],[2,3,4]],
                   voxel_size=1,exact_bounds=true,spin=90);
    """, [6,3.25,8], 156),
])
def test_solid(tmp_path, openscad, library, body, size, volume):
    import trimesh

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "part.scad", tmp_path / "part.stl"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/{library}.scad>\n" + body)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=40)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    mesh = trimesh.load(out)
    assert mesh.is_volume and mesh.euler_number == 2
    assert mesh.extents == pytest.approx(size, abs=.002)
    assert mesh.volume == pytest.approx(volume, abs=.02)


def test_triangle_stats(tmp_path, openscad):
    import re

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src = tmp_path / "stats.scad"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/isosurface.scad>\n" + """
        mesh=isosurface(function(x,y,z) x, [-INF,1.25], 4, 1, show_stats=true);
        echo(faces=len(mesh[1]));
    """)
    out = tmp_path / "stats.echo"
    subprocess.run([openscad, "--hardwarnings", "-o", out, src], check=True, timeout=30)
    log = out.read_text()
    faces = int(re.search(r"faces = (\d+)", log)[1])
    assert faces > 0 and int(re.search(r"Triangles = (\d+)", log)[1]) == faces
