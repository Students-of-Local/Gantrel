"""Check resource limits before sampling a plinth or repeating facade details."""
import json

import manifold3d as m3
import numpy as np
import pytest

from smoothstone import landmark_massing as massing, landmark_style as style
from smoothstone.landmark_refs import LandmarkProblem, load_pack


def test_reject_giant_plinth_before_sampling(monkeypatch):
    square = m3.CrossSection.square([100_000, 100_000])
    footprint = square + square.translate([110_000, 0])

    def oversized(*args, **kwargs):
        pytest.fail("started sampling the oversized footprint")

    monkeypatch.setattr(np, "linspace", oversized)
    monkeypatch.setattr(np, "repeat", oversized)
    with pytest.raises(LandmarkProblem, match="plinth"):
        massing.linked_plinth(footprint)


def test_nearest_edges_link_disjoint_footprints():
    wall = m3.CrossSection.square([80, 10])
    annex = m3.CrossSection.square([4, 4]).translate([38, 16])
    base = massing.linked_plinth(wall + annex)
    assert len(base.decompose()) == 1
    gap = m3.CrossSection.square([80, 6]).translate([0, 10])
    assert (base ^ gap).area() == pytest.approx(6 * 3, abs=.1)


def facade(count, notes):
    outline = m3.CrossSection.square([50, 20])
    return style._west_facade(outline.extrude(20), outline, {"west_portals": {"value": count}}, 1, notes)


@pytest.mark.parametrize("count", [10**9, 0, -1, 2.5, True])
def test_bad_portal_count_stops_before_iteration(monkeypatch, count):
    def bounded(*args):
        if len(args) == 1 and args[0] > 400:
            pytest.fail("entered unbounded portal loop")
        return range(*args)

    monkeypatch.setattr(style, "range", bounded, raising=False)
    with pytest.raises(LandmarkProblem, match="west_portals"):
        facade(count, [])


def test_unprintable_bays_get_one_note():
    notes = []
    facade(30, notes)
    assert sum("west facade portal" in note for note in notes) == 1


@pytest.mark.parametrize("key", ["west_portals", "platform_arcade"])
def test_reference_pack_checks_counts(tmp_path, key):
    pack = tmp_path / "facts.json"
    for count in [3, 10**9]:
        pack.write_text(json.dumps({key: {"value": count, "source": "https://example.invalid/survey"}}))
        if count == 3:
            assert load_pack("fixture", pack)[key]["value"] == 3
        else:
            with pytest.raises(LandmarkProblem, match=key):
                load_pack("fixture", pack)
