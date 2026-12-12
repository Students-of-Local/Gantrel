"""Compare face normals before OpenSCAD can reorient an exported solid."""
import json
from pathlib import Path
import re
import subprocess

import numpy as np
import pytest


@pytest.mark.parametrize("axis", [0, 1])
@pytest.mark.parametrize("reverse", [False, True])
def test_cap_winding(tmp_path, openscad, axis, reverse):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, mesh = tmp_path / "caps.scad", tmp_path / "caps.csg"
    src.write_text(f"include <{library}/std.scad>\ninclude <{library}/nurbs.scad>\naxis={axis}; rev={str(reverse).lower()};" + """
        ring = [for(a=[0:90:270]) [for(z=[-1,1]) [cos(a),sin(a),z]]];
        p = axis==0 ? ring : transpose(ring);
        t = axis==0 ? ["closed","clamped"] : ["clamped","closed"];
        for (ends=[[false,false,false],[false,true,false],[false,false,true],[true,undef,undef]]) {
            vnf_polyhedron(nurbs_vnf(p,1,1,type=t,reverse=rev,caps=ends[0],cap1=ends[1],cap2=ends[2]));
            nurbs_vnf(p,1,1,type=t,reverse=rev,caps=ends[0],cap1=ends[1],cap2=ends[2]);
        }
    """)
    run = subprocess.run([openscad, "--hardwarnings", "-o", mesh, src],
                         capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, run.stderr
    solids = re.findall(r"polyhedron\(points = (\[.*?\]), faces = (\[.*?\]\])", mesh.read_text())
    assert len(solids) == 8, mesh.read_text()[:500]
    for index, (points, faces) in enumerate(solids):
        vertices = np.array(json.loads(points))
        faces = json.loads(faces)
        expected = [[], [-1], [1], [-1, 1]][index // 2]
        assert len(faces) == 8 + len(expected)
        assert sorted(vertices[f, 2].mean() for f in faces if len(f) == 4) == expected
        for face in sorted(faces, key=len):
            a, b, c = vertices[face[:3]]
            assert np.sign(np.cross(b-a, c-a) @ a) == (1 if bool(axis) != reverse else -1)


@pytest.mark.parametrize("axis", [0, 1])
def test_rational_seam_normals(tmp_path, openscad, axis):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src = tmp_path / "seam.scad"
    src.write_text(f"include <{library}/std.scad>\ninclude <{library}/nurbs.scad>\naxis={axis};" + """
        ring = [for (pt=[[0,0],[1,0],[0,1],[0,0]]) [for (z=[0,1]) [each pt,z]]];
        weights = [[1,1],[1,1],[1,1],[2,2]];
        p = axis==0 ? ring : transpose(ring);
        w = axis==0 ? weights : transpose(weights);
        expected = axis==0 ? [[[-1,0,0],[-1,0,0]],[[0,-1,0],[0,-1,0]]]
                           : [[[1,0,0],[0,1,0]],[[1,0,0],[0,1,0]]];
        for (end=[0,1]) {
            u = axis==0 ? end : 0.5;
            v = axis==0 ? 0.5 : end;
            assert(is_nan(nurbs_normals(p,1,u=u,v=v,weights=w)));
            assert(approx(nurbs_normals(p,1,u=u,v=v,weights=w,two_sided=true),expected));
        }
        cube(1);
    """)
    run = subprocess.run([openscad, "--hardwarnings", "-o", tmp_path / "seam.csg", src],
                         capture_output=True, text=True, timeout=30)
    assert run.returncode == 0 and "ERROR:" not in run.stderr, run.stderr
