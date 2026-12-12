"""Check the exported calibration plate independently of its reported dimensions."""
import os
from pathlib import Path
import subprocess

import numpy as np
import pytest
import trimesh


@pytest.mark.parametrize("peg,step,count", [(6, .1, 6), (5, .15, 4)])
def test_printed_clearances(tmp_path, openscad, peg, step, count):
    recipes = Path(__file__).resolve().parents[1] / "recipes"
    out = tmp_path / "coupon.stl"
    subprocess.run([openscad, "--hardwarnings", "-o", out, "-D", f"peg_d={peg}",
                    "-D", f"step={step}", "-D", f"steps={count}",
                    recipes / "fit_coupon/recipe.scad"], check=True, timeout=60,
                   env={**os.environ, "OPENSCADPATH": str(recipes)})
    mesh = trimesh.load(out)
    assert mesh.is_volume and mesh.body_count == 2
    plate, block = sorted(mesh.split(), key=lambda part: part.extents[2])

    def sections(part, z):
        cut = part.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
        return sorted((np.ptp(loop[:, :2], axis=0) for loop in cut.discrete), key=lambda span: span[0])

    # Cut above the bed chamfer and below the engraved labels.
    *holes, outside = sections(plate, 2)
    assert min(outside) > 10
    expected = sorted([peg + 2*i*step for i in range(count)] + [10])
    np.testing.assert_allclose(holes, [[d, d] for d in expected], atol=.001)
    np.testing.assert_allclose(sections(block, 2), [[20, 20]], atol=.001)
    np.testing.assert_allclose(sections(block, 8), [[peg, peg]], atol=.001)
