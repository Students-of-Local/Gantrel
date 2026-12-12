"""Measure the worm cutter's circular envelope on the exported wheel."""
import numpy as np
import pytest

from test_bosl2_partitions import solid


def test_worm_gear_root_clearance(tmp_path, openscad):
    mesh = solid(tmp_path, openscad, "gears", """
        $gear_steps=6;
        worm_gear(mod=1,teeth=24,worm_diam=16,worm_starts=2,thickness=6,
                  clearance=.4,profile_shift=0,slices=4,search_steps=12);
    """)
    x, y, z = mesh.vertices.T
    r = np.hypot(x, y)
    # Project the wheel's pitch radius by the worm lead angle.
    centers = 8 + 12/np.sqrt(1-(2/16)**2)
    # Root points lie one worm radius, addendum and clearance from its axis.
    for level in [-3, 0, 3]:
        root = min(r[np.isclose(z, level, atol=.0001) & (r > .001)])
        assert np.hypot(centers-root, level) == pytest.approx(8+1+.4, abs=.001)
