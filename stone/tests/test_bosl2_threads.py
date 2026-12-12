"""Measure thread lead and screw dimensions on the exported mesh."""
from pathlib import Path
import subprocess

import numpy as np
import pytest


def export(tmp_path, openscad, body):
    import trimesh

    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "fastener.scad", tmp_path / "fastener.stl"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/screws.scad>\n$fn=48;\n" + body)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=40)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    mesh = trimesh.load(out)
    assert mesh.is_volume and mesh.euler_number == 2 and mesh.body_count == 1
    return mesh


@pytest.mark.parametrize("starts", [1, 2])
@pytest.mark.parametrize("left", [False, True])
def test_helix(tmp_path, openscad, starts, left):
    mesh = export(tmp_path, openscad,
                  f"threaded_rod(d=10,l=12,pitch=1.5,starts={starts},left_handed={str(left).lower()});")
    assert mesh.extents == pytest.approx([10, 10, 12], abs=.001)
    x, y, z = mesh.vertices.T
    crest = (np.abs(z) < 4) & (np.hypot(x, y) > 4.999)
    assert np.ptp(z[crest]) > 7.5
    # A turn advances by starts * pitch. Remove that signed advance and
    # wrap by pitch so all starts fall on the same 1/8-pitch crest.
    turns = np.arctan2(y[crest], x[crest]) / (2*np.pi)
    phase = z[crest] / 1.5 - (-starts if left else starts) * turns
    center = np.angle(np.mean(np.exp(2j*np.pi*phase))) / (2*np.pi)
    offset = (phase - center + .5) % 1 - .5
    assert np.ptp(offset) == pytest.approx(1/8, abs=.001)


def test_m6_hex_screw(tmp_path, openscad):
    mesh = export(tmp_path, openscad, 'screw("M6x0",length=8,head="hex",anchor=BOTTOM);')
    x, y, z = mesh.vertices.T
    assert mesh.bounds[:, 2] == pytest.approx([0, 12], abs=.001)
    assert np.ptp(x[z > 8]) == pytest.approx(10, abs=.001)
    radius = np.hypot(x, y)
    assert max(radius[z < 8]) == pytest.approx(3, abs=.001)
    assert min(z[radius > 3.01]) == pytest.approx(8, abs=.001)


@pytest.mark.parametrize("spec,diameters", [
    ("M1.2", [1.3, 1.4, 1.5]),
    ("M1.4", [1.5, 1.6, 1.8]),
    ("M1.6", [1.7, 1.8, 2.0]),
    ("M1.8", [2.0, 2.1, 2.2]),
    ("M2", [2.2, 2.4, 2.6]),
    ("M2.5", [2.7, 2.9, 3.1]),
    ("M7x1", [7.4, 7.6, 8.0]),
])
def test_iso_clearance(tmp_path, openscad, spec, diameters):
    measured = []
    for fit in ("close", "normal", "loose"):
        mesh = export(tmp_path, openscad, f'screw_hole("{spec}",length=8,tolerance="{fit}");')
        # The opening is limited by the flats of the polygon, not its vertices.
        sides = np.abs(mesh.face_normals[:, 2]) < 1e-6
        distance = np.sum(mesh.face_normals[sides] * mesh.triangles_center[sides], axis=1)
        measured.append(2 * min(distance))
    assert measured == pytest.approx(diameters, abs=.001)
    assert measured[0] < measured[1] < measured[2]


def test_m6_threaded_screw(tmp_path, openscad):
    mesh = export(tmp_path, openscad, 'screw("M6x1",length=12,head="hex",anchor=BOTTOM);')
    assert mesh.bounds[:, 2] == pytest.approx([0, 16], abs=.001)
    x, y, z = mesh.vertices.T
    assert np.ptp(x[z > 12]) == pytest.approx(10, abs=.001)
    r = np.hypot(x, y)
    shaft = (z > 2) & (z < 10)
    assert 5.8 < 2 * max(r[shaft]) < 6
    assert 4.5 < 2 * min(r[shaft]) < 4.9
    crest = shaft & (r > max(r[shaft]) - .0001)
    assert np.ptp(z[crest]) > 7.5
    # A right-hand 1 mm thread has almost constant crest phase across eight turns.
    phase = z[crest] - np.arctan2(y[crest], x[crest]) / (2*np.pi)
    assert abs(np.mean(np.exp(2j*np.pi*phase))) > .85


@pytest.mark.parametrize("option,shaft,head", [
    ("hole_oversize=.2", 6.2, 10.6),
    ("head_oversize=.2", 6.6, 10.2),
    ("oversize=[.3,.4]", 6.3, 10.4),
])
def test_independent_clearances(tmp_path, openscad, option, shaft, head):
    mesh = export(tmp_path, openscad,
                  f'screw_hole("M6",head="socket",length=10,tolerance="normal",{option});')
    sides = np.abs(mesh.face_normals[:, 2]) < 1e-6
    spans = 2*np.sum(mesh.face_normals[sides] * mesh.triangles_center[sides], axis=1)
    assert [min(spans), max(spans)] == pytest.approx([shaft, head], abs=.001)


def test_inherited_flat_head(tmp_path, openscad):
    direct = export(tmp_path, openscad, 'screw("M6",head="flat",length=12);')
    child = export(tmp_path, openscad, 'screw_hole("M6",head="flat",length=12) !screw();')
    assert child.extents == pytest.approx(direct.extents, abs=.001)
    assert child.volume == pytest.approx(direct.volume, rel=.0001)
