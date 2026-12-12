"""Recover both dimensions from one known edge and reject impossible scales."""
import math

import pytest
from PIL import Image, ImageDraw

from smoothstone import measure


@pytest.fixture
def block(tmp_path):
    path = tmp_path / "rectangle.png"
    image = Image.new("RGB", (640, 400), "white")
    ImageDraw.Draw(image).rectangle((120, 100, 519, 299), fill="black")
    image.save(path)
    return path


@pytest.mark.parametrize("length", ["101.6mm", "10.16 cm", "4in"])
def test_known_edge_scales_the_other_axis(block, length):
    result = measure.measure(block, known_mm=measure.parse_known(length))
    assert result["method"] == "known"
    assert result["mm_per_px"] == pytest.approx(.254)
    assert result["object"]["short_mm"] == pytest.approx(50.8)
    assert result["object"]["bbox_mm"] == pytest.approx([101.6, 50.8])


@pytest.mark.parametrize("length", [-1, 0, math.inf, math.nan, True])
def test_bad_scale_cannot_produce_dimensions(block, length):
    with pytest.raises(measure.MeasureProblem):
        measure.measure(block, known_mm=length)


def test_overflow_after_converting_meters():
    with pytest.raises(measure.MeasureProblem):
        measure.parse_known("1" + "0" * 306 + "m")
