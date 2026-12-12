"""Check the mesh, callback coordinates and placement seen by metaball users."""
from pathlib import Path
import subprocess

import pytest


def run(tmp_path, openscad, body, ext="csg"):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "balls.scad", tmp_path / f"balls.{ext}"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/isosurface.scad>\n" + body)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=40)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    return out, result.stderr


@pytest.mark.parametrize("debug", ["true", "false"])
def test_metaball_child_mesh(tmp_path, openscad, debug):
    _, log = run(tmp_path, openscad, f"debug={debug};" + """
        spec=[IDENT,mb_sphere(3)];
        expected=metaballs(spec,10,1);
        metaballs(spec,10,1,debug=debug) {
            assert(is_vnf($metaball_vnf) && $metaball_vnf==expected);
            echo("mesh checked");
        }
    """)
    assert "mesh checked" in log


@pytest.mark.parametrize("centers", ["true", "false"])
def test_local_2d_points(tmp_path, openscad, centers):
    run(tmp_path, openscad, f"centers={centers};" + """
        field=function(p) assert(len(p)==2) 3/norm(p);
        function scene(ball) = metaballs2d([right(1),ball],14,.5,use_centers=centers);
        assert(scene(field)==scene(mb_circle(3)));
        assert(scene(mb_connector2d([-2,0],[2,0],1))==scene(mb_stadium([6,2])));
        r=metaballs2d([right(1),mb_rect([6,4])],14,.5,use_centers=centers,smoothing=0);
        assert(approx(pointlist_bounds(flatten(r)),[[-2,-2],[4,2]],eps=1e-5));
    """)


def test_metaballs2d_child_spin(tmp_path, openscad):
    import trimesh
    out, _ = run(tmp_path, openscad, """
        linear_extrude(1) metaballs2d([right(3),mb_circle(2)],14,.5,spin=90)
            right(6) square(1,center=true);
    """, "stl")
    parts = sorted(trimesh.load(out).split(), key=lambda p: p.volume)
    assert len(parts) == 2
    for part, y in zip(parts, [6, 3]):
        assert part.centroid == pytest.approx([0, y, .5], abs=.002)


@pytest.mark.parametrize("shape,dim", [("cuboid", 3), ("octahedron", 3), ("rect", 2)])
@pytest.mark.parametrize("influence", [1, 2])
def test_metaball_cutoff(tmp_path, openscad, shape, dim, influence):
    run(tmp_path, openscad, f"""
        for(size=[10,select([10,8,4],0,{dim-1})]) {{
            field = function(c) mb_{shape}(size,squareness=1,cutoff=c,
                                            influence={influence},hide_debug=true)[0];
            p=select([3,4,0],0,{dim-1});
            f=field(6);
            full=field(INF);
            assert(f(2*p)==0 && f(p*1.2)==0);
            assert(full(p)>0 && approx(f(p)/full(p),mb_cutoff(5,6)));
        }}
    """)
