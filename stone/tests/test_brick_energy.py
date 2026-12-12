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


def test_fallback_reports_the_actual_free_node_residual(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "pyamg", None)
    grid = fea.Grid(np.ones((4, 2, 2), dtype=bool), 1., np.zeros(3))
    model = fea.Model(grid, np.ones(16), fea.stiffness(2400, 1200, .3, 2))
    fixed = np.flatnonzero(model.nodes[:, 0] == 0)
    force = np.zeros_like(model.coords, dtype=float)
    force[-1, 2] = -3.
    u, info = model.solve(fixed, force)
    error = (model.matrix() @ u.ravel()).reshape(force.shape) - force
    error[fixed] = 0  # reactions at the clamp
    relative = np.linalg.norm(error) / np.linalg.norm(force)
    assert info["iterations"] > 1
    assert info["residual"] == pytest.approx(relative, abs=1e-12)
    assert relative < 1e-7
