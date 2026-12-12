"""Check rejected dimensions and count through-openings in exported parts."""
import json
import os
from pathlib import Path
import subprocess

import pytest
import trimesh


STONE = Path(__file__).resolve().parents[1]


def build(openscad, out, recipe, params):
    defines = [arg for k, v in params.items() for arg in ("-D", f"{k}={json.dumps(v)}")]
    result = subprocess.run(
        [openscad, "--hardwarnings", "-o", out, *defines, STONE / "recipes" / recipe / "recipe.scad"],
        env={**os.environ, "OPENSCADPATH": os.pathsep.join(map(str, (STONE / "recipes", STONE / "vendor")))},
        timeout=90, capture_output=True, text=True,
    )
    return result.stderr


@pytest.mark.parametrize("recipe,params,message", [
    ("panel", {"cutouts": 1, "cut_y": 30}, "plate height"),
    ("panel", {"cutouts": 1, "cut_y": -30}, "plate height"),
    ("panel", {"cut_pitch": 10}, "cutout pitch"),
    ("panel", {"cut_pitch": 17}, "cutout pitch"),
    ("spur_gear", {"style": "spur", "teeth": 16, "hub_d": 40}, "hub"),
    ("product_mount", {"screw": 3.5}, "unsupported screw"),
    ("product_holder", {"mount": "wall", "screw": 3.5}, "unsupported screw"),
])
def test_reject_bad_dimensions(openscad, tmp_path, recipe, params, message):
    log = build(openscad, tmp_path / "check.csg", recipe, params)
    assert "ERROR: Assertion" in log and message in log, log


@pytest.mark.parametrize("recipe,params,openings", [
    ("panel", {"holes": "none", "cutouts": 0, "d": 15}, 0),
    ("panel", {"holes": "none", "cut_pitch": 18}, 2),
    *(("spur_gear", {"style": "spur", "quality": 24, "holes": n}, 1 + n) for n in range(3)),
])
def test_distinct_openings(openscad, tmp_path, recipe, params, openings):
    out = tmp_path / "part.stl"
    log = build(openscad, out, recipe, params)
    assert out.exists() and "ERROR:" not in log, log
    mesh = trimesh.load(out)
    assert mesh.is_volume and mesh.body_count == 1
    cut = mesh.section(plane_origin=[0, 0, 1], plane_normal=[0, 0, 1])
    assert len(cut.discrete) == 1 + openings  # plus the outer contour
