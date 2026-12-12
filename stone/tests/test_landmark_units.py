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
    result = lm.generate("Windsor Castle", tmp_path, [220]*3, 180, ref_pack=path)
    mesh = trimesh.load(result["stl"])
    assert mesh.is_volume and mesh.body_count == 1
    assert mesh.bounds[0, 2] == pytest.approx(0, abs=.001)
    assert max(mesh.extents) == pytest.approx(180, abs=.5)
    assert mesh.extents[2] == pytest.approx(2 + 39.3 * result["scale"], abs=.01)
    assert "ODbL 1.0" in Path(result["credits"]).read_text()
    assert any("Guessed" in note for note in json.loads(Path(result["refs"]).read_text())["modeling_additions"])
