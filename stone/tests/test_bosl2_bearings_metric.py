"""Measure the nut bore and the open Phillips recess on exported metric parts."""
from math import cos, pi, sin, sqrt

import pytest

from test_bosl2_partitions import solid


@pytest.mark.parametrize("size,flats,height", [
    (1.6, 3.2, 1.3), (20, 30, 16), (24, 36, 21.5), (30, 46, 25.6),
    (36, 55, 31), (42, 65, 34), (48, 75, 38), (56, 85, 45), (64, 95, 51),
])
def test_metric_nut(tmp_path, openscad, size, flats, height):
    mesh = solid(tmp_path, openscad, "metric_screws", f"$fn=48; metric_nut(size={size});")
    assert mesh.euler_number == 0
    assert sorted(mesh.extents[:2]) == pytest.approx([flats, flats/cos(pi/6)], abs=.001)
    assert mesh.extents[2] == pytest.approx(height, abs=.001)
    bore = 48/2 * (size/2)**2 * sin(2*pi/48)
    assert mesh.volume == pytest.approx((sqrt(3)/2*flats**2-bore)*height, rel=.0001)


def test_phillips_recess_opens_at_top(tmp_path, openscad):
    mesh = solid(tmp_path, openscad, "metric_screws", """
        $fn=36;
        metric_bolt(headtype="hex", size=10, l=15, phillips="#2");
    """)
    # Immediately below the head surface there must be both a perimeter
    # and an open recess. Below the drive tip only the perimeter remains.
    for depth, loops in [(.05, 2), (5, 1)]:
        section = mesh.section([0, 0, 1], [0, 0, 6.58-depth])
        assert len(section.discrete) == loops


@pytest.mark.parametrize("part,diameter", [
    ("metric_bolt(size=10,l=15,flange=5,anchor=RIGHT)", 26),
    ("metric_nut(size=10,flange=3,anchor=RIGHT)", 23),
    ("metric_nut(size=10,flange=1,anchor=RIGHT)", 17/cos(pi/6)),
])
def test_flange_envelope(tmp_path, openscad, part, diameter):
    mesh = solid(tmp_path, openscad, "metric_screws", f"$fn=48; {part};")
    assert mesh.bounds[:, 0] == pytest.approx([-diameter, 0], abs=.001)


def test_countersunk_flange_top(tmp_path, openscad):
    mesh = solid(tmp_path, openscad, "metric_screws", """
        metric_bolt(headtype="countersunk",size=10,l=15,flange=5,anchor=TOP);
    """)
    assert mesh.bounds[1, 2] == pytest.approx(0, abs=.001)
