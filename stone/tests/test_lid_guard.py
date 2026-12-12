"""Check seated lid clearance and the mounting holes in exported fan guards."""
import os
from pathlib import Path
import subprocess

import numpy as np
import pytest
import trimesh


def render(tmp_path, openscad, name, *settings, reject=None):
    recipes = Path(__file__).resolve().parents[1] / "recipes"
    out = tmp_path / "part.off"
    params = [arg for item in settings for arg in ("-D", item)]
    run = subprocess.run([openscad, "--hardwarnings", "-o", out, *params, recipes / name / "recipe.scad"],
                         capture_output=True, text=True, timeout=60,
                         env={**os.environ, "OPENSCADPATH": str(recipes)})
    if reject:
        assert run.returncode != 0 and reject in run.stderr, run.stderr
        return
    assert run.returncode == 0, run.stderr
    # Keep the indexed OFF topology. Welding close vertices can merge separate grille edges.
    mesh = trimesh.load(out, process=False)
    assert mesh.is_volume
    return mesh


def test_deep_lip(tmp_path, openscad):
    render(tmp_path, openscad, "box", "h=10", "floor=6", "lip_h=5", reject="lip_h")


def test_seated_lip(tmp_path, openscad):
    pair = render(tmp_path, openscad, "box", "h=10", "floor=6", "lip_h=4")
    body, lid = sorted(pair.split(), key=lambda part: part.centroid[0])
    # Flip the lid so the plate's inside face sits on the rim.
    def flat_height(mesh):
        upward = mesh.face_normals[:, 2] > .99999
        return min(mesh.triangles_center[upward, 2])

    floor, plate = flat_height(body), flat_height(lid)
    np.testing.assert_allclose([floor, plate], [6, 3], atol=.001)
    seated_tip = body.bounds[1, 2] - (lid.bounds[1, 2] - plate)
    assert floor <= seated_tip < floor + .02


@pytest.mark.parametrize("setting,reason", [
    ("hole_spacing=100", "screw holes"),
    ("corner_r=10", "screw holes"),
    ("hole_spacing=72.5", "screw holes"),
    ("hole_spacing=57", "screw holes"),
    ("spokes=0", "spokes"),
])
def test_disconnected_guard(tmp_path, openscad, setting, reason):
    render(tmp_path, openscad, "fan_guard", "size=80", "quality=32", setting, reject=reason)


@pytest.mark.parametrize("style,spokes", [("rings", 1), ("grid", 0)])
def test_guard_mounts(tmp_path, openscad, style, spokes):
    mesh = render(tmp_path, openscad, "fan_guard", "size=80", "quality=32",
                  f'style="{style}"', f"spokes={spokes}")
    assert mesh.body_count == 1
    for z, diameter in [(.6, 4.3), (1.5, 4.3), (2.9, 5.1)]:
        section = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
        mounts = []
        for loop in section.discrete:
            low, high = loop[:, :2].min(axis=0), loop[:, :2].max(axis=0)
            center = (low + high) / 2
            if min(abs(center)) > 30:
                np.testing.assert_allclose(high - low, diameter, atol=.002)
                mounts.append(tuple(center))
        expected = [(x, y) for x in (-35.75, 35.75) for y in (-35.75, 35.75)]
        np.testing.assert_allclose(sorted(mounts), expected, atol=.002)


@pytest.mark.parametrize("style", ['style="grid"', 'style="honeycomb"'])
def test_large_cells(tmp_path, openscad, style):
    mesh = render(tmp_path, openscad, "fan_guard", style, "cell=30")
    assert mesh.body_count == 1
    render(tmp_path, openscad, "fan_guard", style, "cell=30", "hub_d=10", reject="hub_d")


@pytest.mark.parametrize("height", [25, 47.48])
def test_short_hook(tmp_path, openscad, height):
    render(tmp_path, openscad, "hook", "holes=1", "reach=60", f"back_h={height}", reject="back_h")


def test_hook_bore(tmp_path, openscad):
    mesh = render(tmp_path, openscad, "hook", "holes=1", "reach=60", "back_h=47.49")
    for x, diameter in [(-3.4, 4.2), (0, 4.2), (3.4, 7.78)]:
        cut = mesh.section(plane_origin=[x-33.5, 0, 0], plane_normal=[1, 0, 0])
        bore = min(cut.discrete, key=lambda loop: np.ptp(loop[:, 1]))
        np.testing.assert_allclose([bore[:, 1].min(), bore[:, 1].max()],
                                   [13.745-diameter/2, 13.745+diameter/2], atol=.001)
