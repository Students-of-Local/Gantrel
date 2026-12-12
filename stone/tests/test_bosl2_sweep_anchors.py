"""Check the same endpoint positions on path_sweep solids and vertex lists."""
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize("anchor,offset", [
    ("start", [0, 0, 0]),
    ("end", [10, 0, 0]),
    ("start-centroid", [0, 4, 6]),
    ("end-centroid", [10, 8, 2]),
])
def test_sweep_anchor(tmp_path, openscad, anchor, offset):
    # The triangle's centroid is (2,2). Its axes map to world Y and Z.
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad"
    src = tmp_path / "anchor.scad"
    out = tmp_path / "anchor.stl"
    src.write_text(f'include <{lib}>\na="{anchor}"; offset={offset};\n' + """
        shape=[[1,1],[4,1],[1,4]];
        path=[[5,6,7],[15,6,7]];
        scales=[[2,3],[4,1]];
        v=path_sweep(shape,path,scale=scales,anchor=a);
        expected=[[0,2,3],[0,8,3],[0,2,12],[10,4,1],[10,16,1],[10,4,4]];
        assert(approx(sort(v[0]),sort([for(p=expected) p-offset])),v[0]);
        path_sweep(shape,path,scale=scales,anchor=a);
    """)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    import trimesh
    mesh = trimesh.load(out)
    assert mesh.is_volume
    assert (mesh.bounds + offset).tolist() == [[0, 2, 1], [10, 16, 12]]
