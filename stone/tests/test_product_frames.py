"""Check the mating surfaces in the exported part's coordinates."""
import json
import os
from pathlib import Path
import subprocess

import numpy as np
import pytest
import trimesh


def export(tmp_path, openscad, recipe, product, *args):
    recipes = Path(__file__).resolve().parents[1] / "recipes"
    out = tmp_path / "part.stl"
    proc = subprocess.run([openscad, "--hardwarnings", "-o", out, "-D", f'product="{product}"',
                           *args, recipes / recipe / "recipe.scad"], check=True, timeout=60,
                          capture_output=True, text=True, env={**os.environ, "OPENSCADPATH": str(recipes)})
    eng = json.loads(proc.stderr.split("ECHO: stone_eng = ")[1].splitlines()[0])
    return trimesh.load(out), dict(eng)


@pytest.mark.parametrize("screw,back,bore", [(3, 4, 3.4), (4, 4, 4.5), (5, 4.5, 5.5)])
def test_raised_wall_holder(tmp_path, openscad, screw, back, bore):
    mesh, eng = export(tmp_path, openscad, "product_holder", "iphone_17_pro_upright",
                       "-D", 'mount="wall"', "-D", f"screw={screw}")
    plane = eng["frame"][1][3] + 8.75 + .3 + back
    assert mesh.bounds[1, 1] == pytest.approx(plane, abs=.001)
    cut = mesh.section(plane_origin=[0, plane - .05, 0], plane_normal=[0, 1, 0])
    holes = sorted((loop[:, [0, 2]] for loop in cut.discrete if np.ptp(loop[:, 0]) < 12),
                   key=lambda p: p[:, 0].min())
    centers = sorted(dict(h)["at"] for h in dict(eng["attach"])["holes"])
    assert len(holes) == len(centers) == 2
    for loop, (x, y, z) in zip(holes, centers):
        assert y == pytest.approx(plane, abs=.001)
        np.testing.assert_allclose(np.linalg.norm(loop - [x, z], axis=1), bore / 2, atol=.005)


@pytest.mark.parametrize("model,underside", [(4, 0), (5, 1.45)])
def test_board_contacts_standoffs(tmp_path, openscad, model, underside):
    mesh, eng = export(tmp_path, openscad, "board_plate", f"raspberry_pi_{model}")
    gap = eng["frame"][2][3] - mesh.bounds[1, 2]
    assert gap + underside == pytest.approx(10)
    assert dict(eng["clearance"])["-z"] == pytest.approx(gap)


@pytest.mark.parametrize("recipe,product,args,axis,pocket", [
    ("product_mount", "mac_mini_m4_2024", [], 1, 3.8),
    ("product_holder", "apple_tv_4k_3rd_gen", ["-D", 'mount="wall"'], 2, 0),
])
@pytest.mark.parametrize("material,yield_mpa", [("PLA", 50), ("PETG", 47)])
def test_bending_section(tmp_path, openscad, recipe, product, args, axis, pocket, material, yield_mpa):
    sizes = []
    for force in (1, 200):
        mesh, eng = export(tmp_path, openscad, recipe, product, *args,
                           "-D", f"load={force}", "-D", f'material="{material}"')
        section = dict(eng["load"])
        web = section["h"] - pocket
        assert 6 * force * section["arm"] / (section["b"] * web**2) <= yield_mpa / 2
        sizes.append((mesh.extents[axis], section["h"]))
    growth, thickness = np.subtract(*reversed(sizes))
    assert growth > 0
    assert growth == pytest.approx(thickness, abs=.001)
