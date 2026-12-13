"""Exercise offline landmark selection, fallback and export using measured rectangles."""
import json
from pathlib import Path

import pytest
import trimesh

from smoothstone import landmark, landmark_refs as maps


def rectangle(x, y, w, h):
    return [{"lon": a/111320, "lat": b/111320}
            for a, b in [(x, y), (x+w, y), (x+w, y+h), (x, y+h), (x, y)]]


def building(height):
    return {"id": 1, "type": "way", "tags": {"building": "yes", "height": str(height)},
            "geometry": rectangle(-10, -6, 20, 12)}


@pytest.fixture
def refs(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(maps, "_request", lambda *args: pytest.fail("unexpected request"))
    return {"latitude": 0, "longitude": 0, "label": "Test Hall", "height": None,
            "sources": {}, "source": "https://example.org/hall", "id": "Q1"}


@pytest.mark.parametrize("key,value", [("height", 20), ("building:height", 12), ("building:levels", 3)])
def test_plain_outline_requires_opt_in(tmp_path, monkeypatch, refs, key, value):
    monkeypatch.setattr(maps, "resolve", lambda *args: refs.copy())
    way = dict(building(20), tags={"building": "yes", key: str(value)})
    monkeypatch.setattr(maps, "_request", lambda *args: {"elements": [way]})
    args = ("Test Hall", tmp_path, [200]*3, 100, "low")
    with pytest.raises(maps.PlainShape):
        landmark.generate(*args, plain=False)
    result = landmark.generate(*args, plain=True)
    mesh = trimesh.load(result["stl"])
    assert mesh.is_volume and mesh.body_count == 1
    height = 4 * value if key == "building:levels" else value
    assert mesh.extents[2] == pytest.approx(2 + height * result["scale"], abs=.01)
    assert json.loads(Path(result["refs"]).read_text())["height_source_coverage"] == pytest.approx(1)


def test_incomplete_overpass(tmp_path, monkeypatch, refs):
    requests = []
    partial = {"remark": "runtime error: timeout", "elements": [building(3)]}

    def request(url, data=None):
        requests.append(url)
        if url == maps.OVERPASS:
            return partial.copy()
        way = building(20)
        nodes = [{"type": "node", "id": i, **point} for i, point in enumerate(way.pop("geometry")[:-1])]
        return {"elements": [*nodes, dict(way, nodes=[0, 1, 2, 3, 0])]}

    monkeypatch.setattr(maps, "_request", request)
    for job in ("first", "second"):
        assert maps.fetch(refs, tmp_path / job)["tags"]["height"] == "20"
    assert len(requests) == 2
    raw = tmp_path / "first/refs/overpass-raw.json"
    assert json.loads(raw.read_text())["remark"] == partial["remark"]
    cache, = [
        p for p in (tmp_path / ".cache/smoothstone/osm").glob("*.json") if "-" not in p.name]
    cache.write_text(json.dumps(partial))
    assert maps.fetch(refs, tmp_path / "legacy")["tags"]["height"] == "20"
    assert "remark" not in json.loads(cache.read_text())


def test_multi_outer_keeps_courtyards(refs):
    members, parts = [], []
    for x in (-30, 10):
        members += [{"role": "outer", "geometry": rectangle(x, 0, 20, 10)},
                    {"role": "inner", "geometry": rectangle(x+2, 2, 4, 4)}]
        for offset in (3, 10):
            parts.append({"id": len(parts)+1, "type": "way", "geometry": rectangle(x+offset, 3, 2, 2),
                          "tags": {"building:part": "yes", "height": "10"}})
    relation = {"id": 8, "type": "relation", "tags": {"building": "yes", "type": "multipolygon"}}
    results = []
    for order in (members, members[::-1]):
        data = {"elements": [dict(relation, members=order), *parts]}
        parsed = maps.parse_osm(data, dict(refs, osm_relation=8))
        assert [part["id"] for part in parsed["parts"]] == [2, 4]
        shape = landmark._section(parsed["outline"])
        assert shape.area() == pytest.approx(368)
        assert sorted(landmark._frame(shape, {})[2]) == pytest.approx([10, 60])
        results.append(parsed)
    assert results[0] == results[1]


def test_courtyard_part(refs):
    rings = [{"role": "outer", "geometry": rectangle(-10, -10, 20, 20)},
             {"role": "inner", "geometry": rectangle(-5, -5, 10, 10)}]
    hall = {"id": 8, "type": "relation", "tags": {"building": "yes"}, "members": rings}
    part = dict(hall, id=9, tags={"building:part": "yes", "height": "10"})
    parsed = maps.parse_osm({"elements": [hall, part]}, dict(refs, osm_relation=8))
    assert [p["id"] for p in parsed["parts"]] == [9]


def test_disjoint_castle_reach(tmp_path, monkeypatch, refs):
    members, buildings, calls = [], [], []
    for x in (0, 300):
        members += [{"role": "outer", "geometry": rectangle(x, 0, 20, 10)},
                    {"role": "inner", "geometry": rectangle(x+2, 2, 4, 4)}]
        for dx in (3, 10):
            buildings.append(dict(building(10), id=len(buildings)+1, geometry=rectangle(x+dx, 3, 2, 2)))
    castle = {"id": 8, "type": "relation", "tags": {"historic": "castle"}, "members": members}
    data = {"elements": [castle, *buildings]}
    refs["osm_relation"] = 8
    monkeypatch.setattr(maps, "_request", lambda *args: calls.append(args) or data.copy())
    parsed = maps.fetch(refs, tmp_path)
    assert len(calls) == 2
    assert [p["id"] for p in parsed["parts"]] == [2, 4]
    assert landmark._section(parsed["site"]).area() == pytest.approx(368)
    members.reverse()
    assert maps.parse_osm(data, refs) == parsed
