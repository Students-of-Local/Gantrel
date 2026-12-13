"""Calibration must preserve the person's units and the coupon's actual labels."""
import math

import pytest

from smoothstone import fit


@pytest.mark.parametrize("text", [
    "label 2.5", "label 3 label 4", "slide=0.2 square -20.0", "slide=0.2 hole is -9.9",
    "slide=0.2 material=123", "slide=-0.2", "slide=0.2 square=-20.1", "slide=0.2 hole=-9.9", "label 10",
    "slide=0.2 hole=nan", "slide=0.2 slide=0.3", "slide=0.2 square=20oops",
    "slide=0.2 hole=inf", "slide=0.2 hole=", "slide=-.3",
])
def test_invalid_reading_does_not_calibrate(text):
    assert "slide" not in fit.parse_calibration([text], 6, .1)


@pytest.mark.parametrize("text,expected", [
    ("slide=1mm hole=9.8mm", {"slide": 1., "hole": 9.8}),
    ("slide=.25", {"slide": .25}),
    ("slide=2e-1", {"slide": .2}),
    ("slide=0.2 material=PETG-CF", {"slide": .2, "material": "PETG-CF"}),
    ("hole 9.78 square 20.12 slide 3", {"hole": 9.78, "square": 20.12, "slide": .3}),
    ("label 10", {"slide": .5}),
    ("slide=none", {"slide": .6, "none": True}),
])
def test_coupon_values(text, expected):
    steps, step = (12, .05) if text == "label 10" else (6, .1)
    assert fit.parse_calibration([text], steps, step) == expected


@pytest.mark.parametrize("value,bounds", [
    (math.nan, (.1, .2)), (.1, (math.nan, .2)), (.1, (.1, math.inf)), (.1, (.3, .2)),
])
def test_invalid_fit_is_not_a_pass(value, bounds):
    with pytest.raises(ValueError):
        fit.verdict(value, bounds)


@pytest.mark.parametrize("stored", [
    {"slide": math.nan}, {"slide": True}, {"slide": -.2},
    {"slide": .2, "outer_side": math.inf}, {"slide": .2, "hole_side": "bad"},
])
def test_bad_stored_readings_use_typical_printer(monkeypatch, stored):
    monkeypatch.setattr(fit, "printer_model", lambda job: None)
    monkeypatch.setattr(fit, "_stored", lambda job, model: stored)
    assert not fit.printer().calibrated
