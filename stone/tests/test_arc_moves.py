"""Measure parsed chords independently of the arc center calculation."""
import math

import numpy as np
import pytest

from smoothstone import gcode


@pytest.mark.parametrize("cmd,side", [("G2", 1), ("G03", -1)])
@pytest.mark.parametrize("x,r,degrees", [(20, 10, 180), (10, 10, 60), (10, -10, 300)])
def test_radius_arc(cmd, side, x, r, degrees):
    tp = gcode.load(f"{cmd} X{x} R{r} Z1 E2 F600\n")
    length = np.linalg.norm(tp.p1[:, :2] - tp.p0[:, :2], axis=1).sum()
    assert length == pytest.approx(math.radians(degrees) * abs(r), rel=.001)
    assert np.all(side * tp.p1[:-1, 1] > 0)
    np.testing.assert_allclose(tp.p1[-1], [x, 0, 1, 2])
    assert tp.total_s() >= length / 10
    assert tp.width @ np.linalg.norm(tp.p1[:, :2] - tp.p0[:, :2], axis=1) == pytest.approx(
        2 * math.pi * .875**2 / .2)


def test_relative_inches():
    tp = gcode.load("G20\nG1 X1 Y1\nG91\nG02 Y1 R.5\n")
    np.testing.assert_allclose(tp.p1[-1, :2], [25.4, 50.8])
    assert tp.p1[:, 0].min() == pytest.approx(12.7, abs=.01)


@pytest.mark.parametrize("code", ["G2 X2", "G2 X2 R0", "G3 X3 R1", "G2 R1", "G2 X2 R1 I1",
                                  "G2 X2 I0", "G3 X4 I1", "G2 X2 R1 P0", "G18\nG2 X2 R1"])
def test_invalid_arc(code):
    with pytest.raises(ValueError, match="arc"):
        gcode.parse(code + "\n")


def test_waits_before_between_and_after_moves():
    tp = gcode.load("G4 P500\nG1 X5\nG4 S1\nG1 Y5\nG4 S30\n")
    assert tp.t0[0] == pytest.approx(.5)
    assert tp.t0[1] - tp.t1[0] == pytest.approx(1)
    assert tp.total_s() == pytest.approx(tp.t1[-1] + 30)
    assert gcode.load("G4 S2\nG4 P500\n").total_s() == pytest.approx(2.5)
