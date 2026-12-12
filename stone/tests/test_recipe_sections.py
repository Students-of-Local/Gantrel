"""Check mating surfaces and repeated features in the exported solids."""
import json
import os
from pathlib import Path
import subprocess

import numpy as np
import pytest
import trimesh


def export(tmp_path, openscad, recipe, **params):
    recipes = Path(__file__).resolve().parents[1] / "recipes"
    out = tmp_path / "part.stl"
    args = [arg for k, v in params.items() for arg in ("-D", f"{k}={json.dumps(v)}")]
    subprocess.run([openscad, "--hardwarnings", "-o", out, *args, recipes / recipe / "recipe.scad"],
                   check=True, timeout=60, env={**os.environ, "OPENSCADPATH": str(recipes)})
    mesh = trimesh.load(out)
    assert mesh.is_volume and mesh.bounds[0, 2] == pytest.approx(0)
    return mesh


def section(mesh, z):
    return mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1]).discrete


def test_gridfinity_stack(tmp_path, openscad):
    mesh = export(tmp_path, openscad, "gridfinity_bin")
    assert mesh.body_count == 1
    for z, width in [(.001, 35.6), (.8, 37.2), (1.9, 37.2), (2.6, 37.2),
                     (3.7, 39.4), (4.39, 40.78), (4.3999, 40.8)]:
        feet = section(mesh, z)
        assert len(feet) == 2
        np.testing.assert_allclose([np.ptp(f[:, 1]) for f in feet], width, atol=.005)
        opening = min((np.ptp(f[:, :2], axis=0) for f in section(mesh, 21+z)), key=lambda d: d[0])
        assert np.all(opening - np.ptp(np.vstack(feet)[:, :2], axis=0) >= .095)
    assert min(np.ptp(f[:, 1]) for f in section(mesh, 20.95)) < 35.6


def test_thick_case(tmp_path, openscad):
    mesh = export(tmp_path, openscad, "phone_stand", phone_t=13)
    angle = np.deg2rad(65)
    normal = np.array([np.sin(angle), -np.cos(angle)])
    # Place a 15 mm gauge against the sloping rest, with its lower corner on the floor.
    xy = np.vstack(section(mesh, 10))[:, :2] - mesh.bounds[0, :2]
    rest = min(xy[xy[:, 1] > 16] @ normal)
    lip = xy[(xy[:, 0] < 7) & (xy[:, 1] > 11.99)]
    assert rest - np.array([3, 12]) @ normal - 3 == pytest.approx(13+2, abs=.02)
    corner_x = (rest - 6*normal[1])/normal[0] - 15*normal[0]
    assert corner_x >= max(lip[:, 0])


@pytest.mark.parametrize("base,top", [(100, 60), (60, 100)])
def test_planter_pair(tmp_path, openscad, base, top):
    mesh = export(tmp_path, openscad, "planter", part="both", style="smooth",
                  base_d=base, top_d=top, quality=48)
    assert mesh.body_count == 2
    pot, saucer = sorted(mesh.split(), key=lambda m: m.bounds[0, 0])
    assert saucer.bounds[0, 0] - pot.bounds[1, 0] == pytest.approx(3, abs=.01)


@pytest.mark.parametrize("recipe", ["vase", "planter"])
def test_rib_section(tmp_path, openscad, recipe):
    mesh = export(tmp_path, openscad, recipe, style="ribbed", ribs=48, quality=48,
                  base_d=80, top_d=80, **({"mid_d": 80} if recipe == "vase" else {}))
    outside = max(section(mesh, 12.3), key=lambda loop: np.ptp(loop[:, 0]))
    r = np.linalg.norm(outside[:-1, :2], axis=1)
    assert [r.min(), r.max()] == pytest.approx([38.4, 40], abs=.001)
    assert np.count_nonzero((r > 39.2) & (np.roll(r, 1) <= 39.2)) == 48
