"""Measure exported parts against simple cross sections and a planar field."""
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize("library,body,size,volume", [
    ("isosurface", "isosurface(function(x,y,z) max(0,x), [-INF,0], 4, 1);", [2,4,4], 32),
    ("isosurface", "isosurface(function(x,y,z) min(0,x), [0,INF], 4, 1);", [2,4,4], 32),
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


@pytest.mark.parametrize("module,extra", [("snap_pin", ",thickness=1.8"), ("snap_pin_socket", "")])
def test_custom_pin_matches_standard(tmp_path, openscad, module, extra):
    import trimesh

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    # Older OpenSCAD releases use CGAL without a backend switch.
    help_text = subprocess.run([openscad, "--help"], capture_output=True, text=True, timeout=10)
    backend = ["--backend=CGAL"] if "--backend" in help_text.stdout + help_text.stderr else []

    def render(args):
        src, out = tmp_path / "pin.scad", tmp_path / "pin.stl"
        src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/joiners.scad>\n{module}({args});")
        result = subprocess.run([openscad, *backend, "--hardwarnings", "-o", out, src],
                                capture_output=True, text=True, timeout=40)
        assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
        mesh = trimesh.load(out)
        assert mesh.is_volume
        return mesh

    custom = render("r=3.5,l=10.8,nub_depth=1.8,snap=.5" + extra)
    standard = render('"standard"')
    assert custom.bounds.ravel() == pytest.approx(standard.bounds.ravel())
    assert custom.volume == pytest.approx(standard.volume)
