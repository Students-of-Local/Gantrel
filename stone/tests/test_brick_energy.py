"""A uniform strain field has a known energy independent of node numbering."""
import numpy as np
import pytest

from smoothstone import fea


@pytest.mark.parametrize("build", [0, 1, 2])
@pytest.mark.parametrize("h", [1., 2.5])
def test_uniform_strain_energy(build, h):
    matrix = fea.element_matrix(fea.stiffness(2400, 1200, 0., build), h)
    xyz = fea.CORNERS * h
    # A rigid translation and rotation store no strain energy.
    rigid = np.cross(xyz, [.2, -.1, .3]) + [1., 3., -2.]
    np.testing.assert_allclose(matrix @ rigid.ravel(), 0, atol=1e-9)
    for axis in range(3):
        u = np.zeros_like(xyz)
        u[:, axis] = .01 * xyz[:, axis]
        energy = .5 * u.ravel() @ matrix @ u.ravel()
        modulus = 1200 if axis == build else 2400
        assert energy == pytest.approx(.5 * modulus * .01**2 * h**3)
