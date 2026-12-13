"""The bridge deck has collinear spans as well as real bends."""
from smoothstone import landmark_parts, landmark_refs


def test_golden_gate_deck_has_solid_joints():
    facts = landmark_refs.load_pack("Golden Gate Bridge")
    lat, lon = facts["parts"]["origin"]
    records, _, _ = landmark_parts.read(facts, {"latitude": lat, "longitude": lon})
    deck = next(r for r in records if r["id"] == "deck-with-stiffening-truss")
    solids = deck["_build"](.5, [])
    assert solids and all(s.volume() > 0 for s in solids)


def test_only_bends_need_an_elbow():
    for end, count in [([0, 20, 0], 2), ([10, 10, 0], 3)]:
        build, *_ = landmark_parts._beam({"path": [[0, 0, 0], [0, 10, 0], end], "size": [2, 2]})
        assert len(build(0, [])) == count
