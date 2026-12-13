"""Changes to gallery photos invalidate cached matches even when the labels stay put."""
import json

import numpy as np
import pytest

from smoothstone import photo_match as pm


@pytest.fixture
def gallery(tmp_path, monkeypatch):
    photo = tmp_path / "example.jpg"
    photo.write_bytes(b"first")
    (tmp_path / "labels.jsonl").write_text(json.dumps({"file": photo.name, "failure": "stringing"}))
    monkeypatch.setattr(pm, "GALLERY", tmp_path)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    calls = []

    def embed(paths):
        calls.append(paths)
        return np.array([[1., 0.] if p.read_bytes() == b"first" else [0., 1.] for p in paths])

    monkeypatch.setattr(pm, "embed", embed)
    pm.gallery()
    return photo, calls


def test_replaced_photo(gallery):
    photo, calls = gallery
    pm.gallery()
    assert len(calls) == 1
    photo.write_bytes(b"other")
    assert pm.gallery()[1].tolist() == [[0., 1.]]
    assert len(calls) == 2


@pytest.mark.parametrize("bad", [None, np.array([[np.nan, 0.]]), np.ones((2, 2)), np.zeros((1, 2))])
def test_damaged_cache(gallery, bad):
    photo, calls = gallery
    cache = next(photo.parent.rglob("*.npy"))
    if bad is None:
        cache.write_bytes(b"broken")
    else:
        np.save(cache, bad)
    assert pm.gallery()[1].tolist() == [[1., 0.]]
    assert len(calls) == 2


def test_only_positive_similarities_supply_evidence():
    assert pm.votes([("a", "warp", -.8), ("b", "healthy", -.2)], 2) == {}
    assert pm.votes([("a", "warp", .4), ("b", "healthy", .4), ("c", "clog", -.7)], 3) == {"warp": .5}
