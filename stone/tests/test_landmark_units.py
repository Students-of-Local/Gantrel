"""Measured heights, level counts and printer dimensions have different units."""
import pytest

from smoothstone import landmark as lm


def test_measured_heights_and_counts():
    assert lm.length("12′ 6″") == pytest.approx(3.81)
    assert lm.length("9" * 400 + " ft 6 in") is None
    assert lm._levels("2.5") == 2.5
    assert lm._levels("3 ft") is None
    assert lm._levels("3 m") is None


@pytest.fixture
def courtyard():
    outer = [[0, 0], [10, 0], [10, 5], [0, 5]]
    inner = [[2, 1], [6, 1], [6, 4], [2, 4]]
    section = lm._section([outer, inner])
    assert section.area() == pytest.approx(38)
    return [section], [{"height": {"metres": 8}}]


def test_fit_converts_bed_values_before_computing_scale(courtyard):
    bed = ["200", "180", "150"]
    target = lm._target({"mode": "fit", "bed": bed}, [220]*3)
    scale = lm._scale(*courtyard, target)
    assert scale*8 + 2 == pytest.approx(150*.98)
    assert bed == ["200", "180", "150"]


@pytest.mark.parametrize("target", [
    {"mode": "fit", "bed": [200, 200, 2.01]},
    {"mode": "fit", "bed": [3, 3, 200]},
    {"mode": "long", "mm": 3},
    {"mode": "max", "mm": 3},
])
def test_fixed_details_cannot_leave_negative_build_space(courtyard, target):
    with pytest.raises(lm.LandmarkProblem, match="space"):
        lm._scale(*courtyard, lm._target(target, [200]*3), reach=4)


@pytest.mark.parametrize("bed", [None, "222", [1, 5], [20, "bad", 30], [25, 40, float("inf")]])
def test_bad_bed_is_a_landmark_error(bed):
    with pytest.raises(lm.LandmarkProblem, match="printer bed"):
        lm._target({"mode": "fit", "bed": bed}, [200]*3)


def test_windsor_export_with_local_reference_pack(monkeypatch, tmp_path):
    import json
    from pathlib import Path
    import trimesh
    from smoothstone import landmark_refs

    path = Path(lm.__file__).parent / "landmarks/windsor-castle.json"
    alignment = json.loads(path.read_text())["reference_alignment"]
    lat, lon, _ = alignment["value"]
    # Supply only the offline location. The pack provides all geometry.
    monkeypatch.setattr(landmark_refs, "resolve", lambda name, root: {
        "latitude": lat, "longitude": lon, "label": name, "height": None,
        "sources": {}, "source": alignment["source"],
    })
    monkeypatch.setattr(landmark_refs, "fetch", lambda *_: pytest.fail("unexpected network lookup"))
    result = lm.generate("Windsor Castle", tmp_path, [220]*3, 180)
    mesh = trimesh.load(result["stl"])
    assert mesh.is_volume and mesh.body_count == 1
    assert mesh.bounds[0, 2] == pytest.approx(0, abs=.001)
    assert max(mesh.extents) == pytest.approx(180, abs=.5)
    assert mesh.extents[2] == pytest.approx(2 + 39.3 * result["scale"], abs=.01)
    assert "ODbL 1.0" in Path(result["credits"]).read_text()
    assert any("Guessed" in note for note in json.loads(Path(result["refs"]).read_text())["modeling_additions"])

    from smoothstone import modelprint
    import manifold3d as m3

    man = modelprint.to_manifold(mesh)
    def occupied(x, y, z):
        k = result["scale"]
        probe = m3.CrossSection.square([.1, .1], True).translate([x * k, y * k])
        return (man.slice(2 + z * k) ^ probe).area() > .005

    assert occupied(-162.8, -26.5, 19)  # St George's Chapel
    assert occupied(4, 4.8, 26) and not occupied(4, -12.65, 23)  # keep and window recess
    assert occupied(29, -48.7, 10) and occupied(24.5, -48.7, 15)
    assert not occupied(24.5, -48.7, 10)  # gate below the arch


def rectangle(x, w, depth=20):
    return [[[x, 0], [x+w, 0], [x+w, depth], [x, depth]]]


def mapped(monkeypatch, outline, parts, height=None, tags=None):
    from smoothstone import landmark_refs

    url = "https://example.org/reference"
    monkeypatch.setattr(landmark_refs, "resolve", lambda name, root: {
        "latitude": 0, "longitude": 0, "label": name, "height": height,
        "source": url, "sources": {"height": url},
    })
    monkeypatch.setattr(landmark_refs, "fetch", lambda *_: {
        "outline": outline, "parts": parts, "source": url, "tags": tags or {}, "linked_towers": [],
    })


def test_fit_respects_exported_orientation(tmp_path, monkeypatch):
    import trimesh

    diamond = [[[0, -50], [50, 0], [0, 50], [-50, 0]]]
    mapped(monkeypatch, diamond, [{"id": 1, "footprint": diamond, "tags": {"height": "12"}}])
    result = lm.generate("Example Hall", tmp_path, [100, 100, 150], {"mode": "fit"}, plain=True)
    x, y, _ = trimesh.load(result["stl"]).extents
    assert 97 < x <= 100 and 97 < y <= 100


@pytest.mark.parametrize("levels", ["3 ft", None, "3"])
def test_only_resolved_levels_count_toward_coverage(tmp_path, monkeypatch, levels):
    import json

    tags = {"building:levels": levels} if levels else {}
    parts = [{"id": i, "footprint": rectangle(i*10, 10), "tags": tags if i else {"height": "12"}}
             for i in range(10)]
    mapped(monkeypatch, rectangle(0, 100), parts)
    if levels == "3":
        lm.generate("Example Hall", tmp_path, [200]*3, 100)
    else:
        with pytest.raises(lm.LandmarkProblem, match="insufficient mapped"):
            lm.generate("Example Hall", tmp_path, [200]*3, 100)
    refs = json.loads((tmp_path / "refs/landmark.json").read_text())
    assert refs["height_source_parts"] == (10 if levels == "3" else 1)
    assert refs["height_source_coverage"] == pytest.approx(1 if levels == "3" else .1)


def test_lattice_uses_the_sourced_summit(tmp_path, monkeypatch):
    import json
    import trimesh

    outline = rectangle(0, 125, 125)
    mapped(monkeypatch, outline, [{"id": 1, "footprint": outline, "tags": {"height": "300"}}], 330)
    pack = tmp_path / "facts.json"
    facts = dict(styles=["steel"], deck_widths_m=[70, 42, 16], deck_heights_m=[57, 115, 276],
                 foot_width_m=25, arch_height_m=39, historic_top_m=312)
    pack.write_text(json.dumps({key: {"value": v, "source": "https://example.org/measure"}
                                for key, v in facts.items()}))
    result = lm.generate("Steel frame", tmp_path, [220]*3, {"mode": "z", "mm": 152}, ref_pack=pack)
    assert trimesh.load(result["stl"]).extents[2] == pytest.approx(152, abs=.1)


def test_inferred_walls_leave_replacement_wing_open(tmp_path, monkeypatch):
    import json
    import manifold3d as m3
    import trimesh
    from smoothstone import modelprint

    parts = [{"id": 1, "footprint": rectangle(0, 70), "tags": {"height": "30"}},
             {"id": 2, "footprint": rectangle(70, 30), "tags": {"height": "15"}}]
    mapped(monkeypatch, rectangle(0, 100), parts, 30, {"height": "10"})
    pack = tmp_path / "wing.json"
    wing = {"kind": "prism", "id": "wing", "rect": [30, 20], "at": [85, 10], "from": 0, "to": 5}
    gate = {"kind": "opening", "id": "gate", "at": [85, 10], "width": 6, "depth": 30, "from": 0, "to": 3}
    pack.write_text(json.dumps({"parts": {"value": [wing, gate], "replace": [2], "origin": [0, 0],
                                         "source": "https://example.org/wing"}}))
    result = lm.generate("Example Hall", tmp_path, [200]*3, 100, ref_pack=pack)
    man = modelprint.to_manifold(trimesh.load(result["stl"]))
    probe = m3.CrossSection.square([1, 1], True).translate([85, 10])
    assert (man.slice(9) ^ probe).is_empty()
    assert not (man.slice(6) ^ probe).is_empty()
    assert (man.slice(4) ^ probe).is_empty()


def test_small_fit_includes_shaft_overlap(tmp_path, monkeypatch):
    import trimesh

    square = rectangle(0, .5, .5)
    mapped(monkeypatch, square, [{"id": 1, "footprint": square, "tags": {"height": ".2"}}])
    result = lm.generate("Example Hall", tmp_path, [100]*3, {"mode": "fit"}, plain=True)
    assert 97 < max(trimesh.load(result["stl"]).extents) <= 100


def test_replacing_last_measured_wing_does_not_erase_other_parts(tmp_path, monkeypatch):
    import json

    parts = [{"id": 1, "footprint": rectangle(0, 60), "tags": {"height": "20"}},
             {"id": 2, "footprint": rectangle(60, 40), "tags": {}}]
    mapped(monkeypatch, rectangle(0, 100), parts)
    pack = tmp_path / "wing.json"
    wing = {"kind": "prism", "id": "wing", "rect": [60, 20], "at": [30, 10], "from": 0, "to": 10}
    pack.write_text(json.dumps({"parts": {"value": [wing], "replace": [1], "origin": [0, 0],
                                         "source": "https://example.org/wing"}}))
    with pytest.raises(lm.LandmarkProblem, match="remaining mapped"):
        lm.generate("Example Hall", tmp_path, [200]*3, 100, ref_pack=pack)


def test_dome_notes_only_describe_features_present():
    from smoothstone import landmark_architecture

    part = {"footprint": rectangle(0, 20), "tags": {"height": "20", "roof:shape": "dome", "roof:height": "8"}}
    records, sections = lm.resolve_parts([part], {})
    notes = []
    landmark_architecture._mughal(list(zip(records, sections)), {"source": "survey", "sources": {}}, {}, notes)
    assert "dome" in " ".join(notes)
    assert not any("canop" in n or "finial" in n for n in notes)
