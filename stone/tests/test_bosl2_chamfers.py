"""Measure the angle of each exported chamfer triangle against its end cap."""
from pathlib import Path
import subprocess

import numpy as np
import pytest


@pytest.mark.parametrize("circum", ["false", "true"])
@pytest.mark.parametrize("shape,angles", [
    ("cyl(r=10", (45, 45)),
    ("tube(or=20,ir=5", (45, 45)),
    ("cyl(r1=10,r2=7,from_end=true,chamfang1=30,chamfang2=55", (30, 55)),
])
def test_face_angles(tmp_path, openscad, shape, angles, circum):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad"
    src, mesh = tmp_path / "part.scad", tmp_path / "part.stl"
    src.write_text(f"include <{library}>\n{shape},h=10,$fn=4,chamfer=2,circum={circum},anchor=BOT);\n")
    result = subprocess.run([openscad, "--hardwarnings", "--export-format", "asciistl", "-o", mesh, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    verts = [tuple(map(float, row.split()[1:])) for row in mesh.read_text().splitlines()
             if row.strip().startswith("vertex ")]
    triangles = np.array(verts).reshape(-1, 3, 3)
    for z, angle in zip([0, 10], angles):
        on_cap = np.isclose(triangles[:, :, 2], z, atol=1e-5)
        bevel = triangles[on_cap.any(axis=1) & ~on_cap.all(axis=1)]
        assert len(bevel) == (16 if shape.startswith("tube") else 8)
        normals = np.cross(bevel[:, 1] - bevel[:, 0], bevel[:, 2] - bevel[:, 0])
        actual = np.degrees(np.arctan2(np.linalg.norm(normals[:, :2], axis=1), abs(normals[:, 2])))
        assert np.allclose(actual, angle, atol=0.002), actual
        if shape == "cyl(r=10":
            radii = np.linalg.norm(bevel[:, :, :2], axis=2)
            expected = 2 if circum == "false" else 2 * np.sqrt(2)
            assert np.ptp(radii) == pytest.approx(expected, abs=2e-5)
        if "from_end=true" in shape:
            # A 2 mm cut along the sloping side, at the corner or facet center.
            assert abs(bevel[:, :, 2] - z).max() == pytest.approx(20 / np.hypot(10, 3), abs=2e-5)
