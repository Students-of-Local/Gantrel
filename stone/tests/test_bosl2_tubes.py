"""Measure the walls on OpenSCAD's exported end faces."""
from collections import Counter
from pathlib import Path
import subprocess

import numpy as np
import pytest


def ends(tmp_path, openscad, command):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad"
    src, mesh = tmp_path / "tube.scad", tmp_path / "tube.stl"
    src.write_text(f"include <{library}>\n{command}\n")
    result = subprocess.run([openscad, "--hardwarnings", "--export-format", "asciistl", "-o", mesh, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    verts = [tuple(map(float, row.split()[1:])) for row in mesh.read_text().splitlines()
             if row.strip().startswith("vertex ")]
    edges = Counter((verts[i], verts[i - 2 if i % 3 == 2 else i + 1]) for i in range(len(verts)))
    assert all(edges[a, b] == edges[b, a] == 1 for a, b in edges)
    pts = np.array(sorted(set(verts)))
    for z in [0, 1]:
        yield pts[np.isclose(pts[:, 2], z), :2]


@pytest.mark.parametrize("outer,inner", [(4, 8), (8, 4), (5, 7), (6, 6)])
@pytest.mark.parametrize("align", ["true", "false"])
@pytest.mark.parametrize("fixed", ["ir", "or"])
def test_tube_wall(tmp_path, openscad, outer, inner, align, fixed):
    cmd = f"tube(h=1,{fixed}=10,wall=0.5,$fn={outer},ifn={inner},realign={align},anchor=BOT);"
    for pts in ends(tmp_path, openscad, cmd):
        assert len(pts) == outer + inner
        pts = pts[np.argsort(np.linalg.norm(pts, axis=1))]
        bore, shell = pts[:inner], pts[inner:]
        shell = shell[np.argsort(np.arctan2(shell[:, 1], shell[:, 0]))]
        normals = shell + np.roll(shell, 1, axis=0)
        normals /= np.linalg.norm(normals, axis=1, keepdims=True)
        gaps = np.sum(shell * normals, axis=1) - bore @ normals.T
        assert gaps.min() == pytest.approx(0.5, abs=2e-4)


def test_chamfer_wall(tmp_path, openscad):
    for pts in ends(tmp_path, openscad, "rect_tube(h=1,size=100,wall=5,chamfer=10);"):
        distance = abs(pts).sum(axis=1) / np.sqrt(2)
        assert np.ptp(distance) == pytest.approx(5, abs=2e-4)


@pytest.mark.parametrize("top", [20, 30])
def test_shifted_bore(tmp_path, openscad, top):
    cmd = f"rect_tube(h=1,size1=20,size2={top},wall=0.1,shift=[20,0]);"
    for i, pts in enumerate(ends(tmp_path, openscad, cmd)):
        assert len(pts) == 8
        actual = np.sort(abs(pts - [20 * i, 0]), axis=0)
        half = [20, top][i] / 2
        assert np.allclose(actual[:4], half - 0.1, atol=2e-4)
        assert np.allclose(actual[4:], half, atol=2e-4)


@pytest.mark.parametrize("fixed", ["ir", "or"])
@pytest.mark.parametrize("align", ["true", "false"])
@pytest.mark.parametrize("inner", [4, 8])
def test_default_wall(tmp_path, openscad, fixed, align, inner):
    args = f"h=1,{fixed}=10,$fn=4,ifn={inner},realign={align},anchor=BOT"
    default = list(ends(tmp_path, openscad, f"tube({args});"))
    explicit = list(ends(tmp_path, openscad, f"tube({args},wall=1);"))
    for a, b in zip(default, explicit):
        assert len(a) == inner + 4
        np.testing.assert_allclose(a, b, atol=1e-5)


@pytest.mark.parametrize("args", ["ir=9", "ir1=9,ir2=5", "ir1=5,ir2=9", "wall=8"])
def test_invalid_bore(tmp_path, openscad, args):
    from test_bosl2_data import render
    result, _ = render(tmp_path, openscad, f"tube(h=10,or=10,{args},$fn=4,ifn=8,realign=false);")
    assert result.returncode != 0 and "Invalid bore" in result.stderr


@pytest.mark.parametrize("args", ["or1=40,or2=30,ir1=20,ir2=30,$fn=8",
                                  "or=10,ir=7.4,$fn=4,ifn=8,realign=true"])
def test_contained_profile(tmp_path, openscad, args):
    for points in ends(tmp_path, openscad, f"tube(h=1,{args},anchor=BOT);"):
        assert len(points) >= 8
