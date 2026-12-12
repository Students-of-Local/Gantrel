"""Measure the exported tooth pattern independently of the gear functions."""
import numpy as np
import pytest

from test_bosl2_partitions import solid


@pytest.mark.parametrize("teeth,module,helix", [(20, 1, 0), (25, 1.5, 0), (24, 1, 20), (24, 1, -20)])
def test_spur(tmp_path, openscad, teeth, module, helix):
    mesh = solid(tmp_path, openscad, "gears", f"""
        $fn=64;
        spur_gear(teeth={teeth},mod={module},thickness=6,shaft_diam=4,
                  profile_shift=0,helical={helix});
    """)
    assert mesh.euler_number == 0
    x, y, z = mesh.vertices.T
    assert mesh.bounds[:, 2] == pytest.approx([-3, 3], abs=.001)
    r = np.hypot(x, y)
    pitch = teeth*module/(2*np.cos(np.radians(helix)))
    assert min(r) == pytest.approx(2, abs=.001)
    assert max(r) == pytest.approx(pitch+module, abs=.001)
    phases = []
    for end in (-3, 3):
        tips = (abs(z-end) < .001) & (r > pitch+module-.001)
        angles = np.arctan2(y[tips], x[tips])
        gaps = np.diff(np.sort(angles % (2*np.pi)), append=min(angles % (2*np.pi))+2*np.pi)
        assert sum(gaps > np.pi/teeth) == teeth
        phases.append(np.mean(np.exp(1j*angles*teeth)))
    twist = 6*np.tan(np.radians(helix))/pitch
    assert np.angle(phases[1]/phases[0]*np.exp(1j*twist*teeth)) == pytest.approx(0, abs=.001)
