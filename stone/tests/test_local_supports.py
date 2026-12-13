"""Bound simulation allocations and keep independent footprints separate."""
import numpy as np
import pytest

from smoothstone import failsim as fs


def test_sheet_budget_precedes_raster(monkeypatch):
    original = np.zeros

    def guarded(shape, *a, **kw):
        if isinstance(shape, tuple) and np.prod(shape) > 1_000_000:
            pytest.fail("oversized layer reached rasterization")
        return original(shape, *a, **kw)

    monkeypatch.setattr(np, "zeros", guarded)
    with pytest.raises(ValueError, match="resolution"):
        fs.inputs_from_segments([[0, 0]], [[300, 300]], [.4], [0], np.arange(1500) * .2)


def test_repeated_passes_count_toward_raster_budget(monkeypatch):
    monkeypatch.setattr(np, "linspace", lambda *a: pytest.fail("allocated repeated samples"))
    n = 5000
    with pytest.raises(ValueError, match="resolution"):
        fs.inputs_from_segments([[0, 0]] * n, [[300, 0]] * n, [.4] * n, [0] * n, [.2])


def test_tip_starts_at_equilibrium(monkeypatch):
    turn, calls = fs._turn, []

    def guarded(*args):
        calls.append(1)
        assert len(calls) < 200
        return turn(*args)

    monkeypatch.setattr(fs, "_turn", guarded)
    frames = fs.rigid_tip((0, 0), (1, 0), (0, 0, 10))
    np.testing.assert_allclose(frames[0], np.eye(4))
    np.testing.assert_allclose(frames[-1] @ [0, 0, 10, 1], [10, 0, 0, 1], atol=1e-9)
    for kw in ({"fps": 0}, {"push_deg_s": -1}, {"fps": np.inf}, {"push_deg_s": np.nan}):
        with pytest.raises(ValueError):
            fs.rigid_tip((0, 0), (1, 0), (-1, 0, 10), **kw)


@pytest.fixture
def plastic():
    return fs.Material("PLA", 1.24, 60, 0, 2500, ((20, 1), (60, .1)), 30, 1500, .15, None, None, 60, 60, 30, 220)


def test_tower_does_not_borrow_another_footprint(plastic):
    tower = np.zeros((25, 45), bool)
    tower[1:11, 1:11] = True
    pair = tower.copy()
    pair[1:21, 21:41] = True
    joined = pair.copy()
    joined[1:11, 10:22] = True

    def first(masks):
        return fs.predict(fs.Inputs(masks, .5, drag=1., material=plastic, supports=True))[0]

    for masks in ([tower] * 130, [pair] * 130, [pair] * 129 + [joined]):
        event = first(masks)
        assert (event.kind, event.layer) == ("topple", 125)
        assert event.numbers["adhesion_nmm"] == pytest.approx(25)
    assert first([pair] * 10 + [joined] * 120).kind == "none"


@pytest.mark.parametrize("left, right, falls", [(False, False, True), (True, False, True), (True, True, False)])
def test_supports_only_hold_what_they_touch(plastic, left, right, falls):
    first = np.zeros((16, 50), bool)
    first[2:12, 2:12] = True
    top = first.copy()
    for col, supported in ((19, left), (36, right)):
        first[2:12, col:col+10] = supported
        top[2:12, col:col+10] = True
    inp = fs.Inputs([first, top], .5, drag=0., material=plastic, supports=left, local_supports=True)
    islands = [f for f in fs.predict(inp) if f.kind == "supports"]
    assert bool(islands) == falls
    if left and not right:
        assert islands[0].where[0] >= 18


def test_shells_read_one_layer_at_a_time():
    class Layers(list):
        def __array__(self, *args, **kwargs):
            pytest.fail("allocated a second stack")
    masks = Layers([np.ones((40, 40), bool)] * 20)
    share = fs.printed_section(masks, .5)["share"]
    assert share[0] == share[-1] == 1 and share[10] < 1
