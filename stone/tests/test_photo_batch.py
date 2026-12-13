"""The photo scorer replays local replies without calling a model."""
import importlib.util
from pathlib import Path

import pytest


@pytest.fixture
def photos(tmp_path, monkeypatch):
    source = Path(__file__).resolve().parents[1] / "evals/doctor/photos.py"
    spec = importlib.util.spec_from_file_location("photo_batch", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    skill = tmp_path / "doctor.md"
    skill.write_text("Check the print.")
    monkeypatch.setattr(module, "SKILL", skill)
    return module


def test_local_batch(photos, tmp_path):
    root = tmp_path / "batch"
    photos.prepare("dev", root)
    images = sorted(root.glob("*.jpg"))
    assert len(images) == 41
    assert all(len(p.stem) == 20 and p.with_suffix(".prompt").is_file() for p in images)
    with pytest.raises(FileExistsError):
        photos.prepare("dev", root)
    with pytest.raises(ValueError, match="missing"):
        photos.batch_runs("dev", root)
    for p in images:
        p.with_suffix(".reply").write_text('stone doctor "thin hairs" --looks stringing')
    replies = photos.batch_runs("dev", root)
    assert len(replies) == 41 and all(r["looks"] == ["stringing"] for r in replies)
    assert photos.score("dev", replies=replies)["looks"]["n"] == 41
    for p in images:
        p.with_suffix(".reply").write_text("")
    missing = photos.score("dev", replies=photos.batch_runs("dev", root))
    assert all(m["n"] == 41 and m["top1"] == m["top3"] == 0 for m in missing.values())
    images[0].write_bytes(b"wrong photo")
    with pytest.raises(ValueError, match="changed"):
        photos.batch_runs("dev", root)


def test_missing_and_mixed_runs_cannot_inflate_scores(photos):
    with pytest.raises(ValueError):
        photos.score("dev", skill="unknown")
    with pytest.raises(ValueError):
        photos.score("dev", replies=[])
    rows = photos._rows(photos.RUNS)
    with pytest.raises(ValueError):
        photos.score("dev", replies=rows)
    latest = [r for r in rows if r["split"] == "dev" and r["skill"] == rows[-1]["skill"]]
    latest[0] = dict(latest[0], model="different")
    with pytest.raises(ValueError):
        photos.score("dev", replies=latest)
