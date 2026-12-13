import numpy as np
import pytest
from smoothstone import gcode, failsim as fs, failvideo as fv


def path(rows):
    a = np.array([[x, 2, (i + 1)*.2, 0] for i, x, _ in rows])
    n = len(a)
    return gcode.Toolpath(a, a+[0, 5, 0, .2], np.full(n, 20.), np.ones(n), np.array([i for i, _, _ in rows]),
        np.array([gcode.FEATURES.index(k) for _, _, k in rows]), np.full(n, .4), np.full(n, .2), np.zeros(n),
        np.arange(1, max(i for i, _, _ in rows)+2)*.2, [], [], [], t0=np.arange(n), t1=np.arange(n)+1)


@pytest.mark.parametrize("supports,expected", [([], True), ([10], True), ([10,20], False)])
def test_local(supports, expected):
    tp = path([(0, 1, "outer wall")] + [(0, x, "support interface") for x in supports] +
              [(1, x, "outer wall") for x in (1, 10, 20)])
    inp = fv.inputs(tp)
    events = fs.predict(inp)
    assert any(f.kind == "supports" for f in events) == expected
    if supports == [10]:
        assert next(f for f in events if f.kind == "supports").where[0] > 19


def test_loose_motion_leaves_other_body_in_place():
    tp = path([(i, x, "outer wall") for i in range(20) for x in (2, 20, 20.4, 20.8, 21.2, 21.6)])
    inp = fv.inputs(tp)
    inp.drag = .7
    event = fs.predict(inp)[0]
    assert event.kind in ("detach", "topple") and event.numbers["footprints"] == [1]
    st = fv.Story(tp, inp, event, (1, 1, 1), (30, 30))
    assert np.array_equal(st.ext, tp.p0[:, 0] == 2)
    st.loose(30)
    assert st.part[0][:, 0].max() < 3


def test_bridge_after_topple_loses_the_failed_support():
    tp = path([(i, x, "outer wall") for i in range(5) for x in (2, 20)] + [(3, 2, "bridge")])
    tp.p1[-1, :2] = [20, 2]
    inp = fv.inputs(tp)
    event = fs.Failure("topple", 2, numbers={"footprints": [1]})
    st = fv.Story(tp, inp, event, (1, 1, 1), (30, 30))
    assert st.ext[-1] and st.ext[-3]
    assert not st.ext[-2]


def test_expanded_bed_preflight(monkeypatch):
    tp = path([(0, 100002, "outer wall")])
    tp.p0[:, 1] += 100000
    tp.p1[:, 1] += 100000
    inp = fv.inputs(tp)
    st = fv.Story(tp, inp, fs.Failure("detach", 0), (1, 1, 1), (30, 30))
    st.mats = [np.eye(4)]
    real = np.zeros

    def guard(shape, *args, **kwargs):
        if isinstance(shape, tuple) and np.prod(shape) > 1000000:
            pytest.fail("expanded field allocated")
        return real(shape, *args, **kwargs)

    monkeypatch.setattr(np, "zeros", guard)
    with pytest.raises(ValueError, match="resolution"):
        st.moved()


def test_nonfinite_motion_coordinates():
    tp = path([(0, 2, "outer wall")])
    tp.p1[0, 1] = np.inf
    with pytest.raises(ValueError, match="finite"):
        fv.inputs(tp)
