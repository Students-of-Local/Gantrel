"""Check the physical load, supports and footprint used by strength and heat."""
import hashlib
from unittest.mock import Mock

import numpy as np
import pytest
import trimesh

from smoothstone import fea, heat, strength
from smoothstone.job import Job, read_json


@pytest.fixture
def part(tmp_path):
    path = tmp_path / "part.stl"
    trimesh.creation.box((4, 8, 40)).export(path)
    return path


@pytest.mark.parametrize("key", ["force", "weight", "load"])
def test_heat_rejects_zero_load(part, monkeypatch, key):
    monkeypatch.setattr(strength, "solve", lambda *a: pytest.fail("zero load reached solver"))
    out = Mock()
    heat.report(Job(part.parent), [str(part), "where=30C", f"{key}=0"], out)
    assert "load" in out.fix.call_args.args[0]


@pytest.mark.parametrize("command", [heat, strength])
def test_inverted_mesh_never_solved(part, monkeypatch, command):
    mesh = trimesh.load(part)
    mesh.invert()
    mesh.export(part)
    monkeypatch.setattr(strength, "solve", lambda *a: pytest.fail("inverted part reached solver"))
    out = Mock()
    command.report(Job(part.parent), [str(part), "load=1"] + (["where=30C"] if command is heat else []), out)
    assert "closed shape" in str(out.method_calls)


def test_heat_reuses_only_same_mesh(part, monkeypatch):
    grid = fea.Grid(np.ones((4, 8, 40), bool), 1., np.array([-2., -4., -20.]))
    monkeypatch.setattr(fea, "voxelize", lambda *a: grid)
    monkeypatch.setattr(strength, "advise", lambda *a: [])
    job = Job(part.parent / "job")
    job.create("plate")
    job.build_dir.mkdir()
    part = part.rename(job.build_dir / "part.stl")
    strength.report(job, [str(part), "load=2", "material=PETG", "voxels=5000"], Mock())
    prev = read_json(part.parent / "strength.json")
    assert prev["sha256"] == hashlib.sha256(part.read_bytes()).hexdigest()
    solve = Mock(return_value=(Mock(problem="no support"), None))
    monkeypatch.setattr(strength, "solve", solve)
    for expected in ("PETG", "PLA"):
        heat.report(job, [str(part), "where=30C"], Mock(), plan_material="PLA")
        assert read_json(part.parent / "heat.json")["material"] == expected
        trimesh.creation.box((6, 10, 20)).export(part)
    assert solve.call_count == 1


def test_heat_warp_uses_build_axis(part, monkeypatch):
    monkeypatch.setattr(strength, "solve", lambda *a: (Mock(problem="no support"), None))
    heat.report(Job(part.parent), [str(part), "where=30C", "orient=x", "load=2", "enclosed=no"], Mock())
    risk = read_json(part.parent / "heat.json")["warp_risk"]
    reference = heat.warp("PLA", trimesh.creation.box((40, 8, 4)), False, None)
    assert all(risk[k] == v for k, v in reference.items())


def test_sealed_void_is_not_a_mount():
    cells = np.ones((16, 16, 16), bool)
    cells[5:11, 5:11, 5:11] = False
    grid = fea.Grid(cells, 1., np.zeros(3))
    assert not strength.hole_cells(grid).any()
    cells[5:11, 5:11, :5] = False
    assert strength.hole_cells(grid)[7, 7, 8]


def column(monkeypatch, at, extra=False):
    cells = np.zeros((20, 10, 40), bool)
    cells[:4, :4, :] = True
    if extra == "base":
        cells[:, :, 0] = True
    if extra:
        cells[10:, :, :] = True
    grid = fea.Grid(cells, 1., np.zeros(3))
    monkeypatch.setattr(fea, "voxelize", lambda *a: grid)
    mesh = trimesh.creation.box((4, 4, 40)).apply_translation((2, 2, 20))
    case = strength.Case(load=10, at=at, infill=100)
    props = strength.material("PLA")
    return strength.setup(mesh, case, props), props, case


def test_load_on_hold_does_not_move_to_free_nodes(monkeypatch):
    assert "held place" in column(monkeypatch, "bottom")[0].problem
    near = column(monkeypatch, "0,2,1")[0]
    assert not near.problem and near.force[:, 2].sum() == pytest.approx(-10)


def test_unloaded_column_cannot_resist_buckling(monkeypatch):
    alone, together = [strength.buckling(*column(monkeypatch, "2,2,40", extra)) for extra in (False, True)]
    assert alone == pytest.approx(np.pi**2 * strength.material("PLA").e_z * (4**4 / 12) / (4 * 40**2 * 10))
    assert together == pytest.approx(alone)
    # A single stiff bottom layer changes the root, not the 39 free layers.
    assert strength.buckling(*column(monkeypatch, "2,2,40", "base")) == pytest.approx(alone, rel=.06)


@pytest.mark.parametrize("voxels", [5000, 100000])
def test_sheet_rejected_before_allocation(monkeypatch, voxels):
    monkeypatch.setattr(fea, "voxelize", lambda *a: pytest.fail("oversized grid reached voxelization"))
    mesh = trimesh.creation.box((200, 200, .1))
    st, result = strength.solve(mesh, strength.Case(load=1), strength.material("PLA"), voxels)
    assert result is None and "resolution" in st.problem
