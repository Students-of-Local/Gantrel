"""Photo selection and replacement with synthetic vectors and local files."""
import json
import math
from pathlib import Path
from unittest.mock import Mock

import pytest

from smoothstone import faces, find


def test_pairwise_agreement_and_rank():
    bridge = [[1, 0, 0], [.6, .6, math.sqrt(.28)], [0, 1, 0]]
    assert faces.agree(bridge) == [0, 1]
    for score, expected in ((faces.SAME - 1e-8, [0]), (faces.SAME, [0, 1])):
        assert faces.agree([[1, 0], [score, math.sqrt(1 - score**2)]]) == expected
    assert faces.agree([[1, 0], [0, 1], [0, 1], [0, 1]]) == [1, 2, 3]


def test_crops_only_vote_once(monkeypatch):
    titles = ["A.jpg", "A (cropped).png", "A (cropped) (cropped).jpg", "B.jpg", "C.jpg"]
    monkeypatch.setattr(find, "_download", lambda _: [b"a"] * 3 + [b"b"] * 2)
    checker = Mock()
    checker.look.side_effect = lambda raw: faces.Look(one=True, embedding=[1, 0] if raw == b"a" else [0, 1])
    picked, left = find._by_face([(i, {"title": t}) for i, t in enumerate(titles)], checker, 3)
    assert [i for i, _, _ in picked] == [3, 4]
    assert left[1] == left[2] == "copy"


def test_fame_cannot_promote_a_partial_name(monkeypatch):
    def person(name, sites):
        return {"id": name, "labels": {"en": {"value": name}}, "sitelinks": list(range(sites)),
                "claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": find.HUMAN}}}}]}}
    people = {"Q1": person("Ada North", 1), "Q2": person("Ada North East", 100)}
    monkeypatch.setattr(find, "_entities", lambda ids: {k: people[k] for k in ids if k in people})
    monkeypatch.setattr(find, "_wd", lambda **kw: {"search": [{"id": k} for k in people]})
    assert find.resolve("Ada North")["label"] == "Ada North"
    assert find.resolve("ANE")["label"] == "Ada North East"
    people["Q2"]["aliases"] = {"en": [{"value": "A. East"}]}
    assert find.resolve("A East")["label"] == "Ada North East"


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(find, "resolve", lambda q: None)
    monkeypatch.setattr(find, "search", lambda q, entity: [
        dict(url=f"{q}{i}.jpg", title=f"File:{q}{i}", author="A", license="CC0", page="P") for i in range(2)])
    monkeypatch.setattr(find, "_get", lambda url, timeout: url.encode())


@pytest.mark.parametrize("failure", ["ambiguous", "offline", "disk", "publish"])
def test_failure_keeps_previous_files(tmp_path, monkeypatch, offline, failure):
    find.fetch("old", tmp_path)
    (tmp_path / "photo_family.png").write_bytes(b"mine")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    if failure == "ambiguous":
        monkeypatch.setattr(find, "resolve", lambda q: {"ambiguous": True})
    elif failure == "offline":
        monkeypatch.setattr(find, "_get", Mock(side_effect=OSError))
    elif failure == "disk":
        monkeypatch.setattr(Path, "write_text", Mock(side_effect=OSError))
    else:
        replace = Path.replace

        def interrupted(path, target):
            if target == tmp_path / "found.json" and not path.parent.name.startswith(".previous-"):
                raise OSError("publish failed")
            return replace(path, target)

        monkeypatch.setattr(Path, "replace", interrupted)
    with pytest.raises((find.FindProblem, OSError)):
        find.fetch("new", tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_refresh_only_retires_unedited_generated_files(tmp_path, offline):
    family = tmp_path / "photo_1.jpg"
    family.write_bytes(b"mine")
    first, second = [Path(p["file"]) for p in find.fetch("old", tmp_path)]
    first.write_bytes(b"edited")
    result, = find.fetch("new", tmp_path, n=1)
    assert family.read_bytes() == b"mine" and first.read_bytes() == b"edited"
    assert not second.exists() or second == Path(result["file"])
    assert Path(result["file"]).read_bytes() == b"new0.jpg"
    assert json.loads((tmp_path / "found.json").read_text())["photos"] == [result]


@pytest.mark.parametrize("name", ["found.json", "credits.txt"])
def test_user_metadata_is_preserved(tmp_path, offline, name):
    find.fetch("old", tmp_path)
    path = tmp_path / name
    content = path.read_text().replace("old", "my edit")
    path.write_text(content)
    with pytest.raises(find.FindProblem):
        find.fetch("new", tmp_path)
    assert path.read_text() == content


def test_rollback_failure_preserves_backup(tmp_path, offline, monkeypatch):
    find.fetch("old", tmp_path)
    old = (tmp_path / "found.json").read_bytes()
    replace = Path.replace

    def interrupted(path, target):
        if target == tmp_path / "found.json":
            raise OSError("cannot write metadata")
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", interrupted)
    with pytest.raises(find.FindProblem, match="Recover"):
        find.fetch("new", tmp_path)
    assert next(tmp_path.glob(".previous-*/found.json")).read_bytes() == old


def test_simultaneous_cache_writers_verify_private_files(tmp_path, monkeypatch):
    import hashlib
    import io
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    data = b"synthetic cache entry"
    digest = hashlib.sha256(data).hexdigest()
    monkeypatch.setattr(faces, "cache_dir", lambda: tmp_path)
    monkeypatch.setattr(faces, "MODELS", {"test": ("fixture", digest, "test")})
    monkeypatch.setattr(faces, "MIRRORS", ["https://example.invalid/{name}"])
    monkeypatch.setattr(faces.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(data))
    checked, ready, sha = [], Barrier(2), faces._sha

    def verify(path):
        checksum = sha(path)
        checked.append(path)
        ready.wait(timeout=5)
        return checksum

    monkeypatch.setattr(faces, "_sha", verify)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(faces.model, ["test", "test"]))
    assert len(set(checked)) == 2
    assert results == [tmp_path / "fixture"] * 2 and results[0].read_bytes() == data
    assert list(tmp_path.iterdir()) == [results[0]]


def test_only_current_references_reach_a_job(tmp_path, offline):
    from smoothstone.job import Job

    job = Job(tmp_path)
    dest = job.image_dir / "found"
    dest.mkdir(parents=True)
    (dest / "photo_1.jpg").write_bytes(b"private")
    selected = find.fetch("subject", dest)
    assert job.photos() == [Path(row["file"]) for row in selected]


@pytest.mark.parametrize("extensions", [("jpg", "png"), ("png", "jpg")])
def test_source_replacement(tmp_path, extensions, monkeypatch):
    from PIL import Image, ImageDraw
    from smoothstone import image, job

    current = job.Job(tmp_path)
    for ext in extensions:
        src = tmp_path / f"sample.{ext}"
        im = Image.new("RGB", (100, 100), "white")
        ImageDraw.Draw(im).rectangle((30, 20, 70, 80), fill="black")
        im.save(src)
        info = image.process(src, current.image_dir)
        assert current.photos() == [Path(info["source"])]
    before = {p: p.read_bytes() for p in current.image_dir.iterdir() if p.is_file()}
    replace = Path.replace

    def fail_info(path, target):
        if target == current.image_dir / "info.json" and not path.parent.name.startswith(".previous-"):
            raise OSError("metadata interrupted")
        return replace(path, target)

    monkeypatch.setattr(Path, "replace", fail_info)
    with pytest.raises(OSError, match="metadata interrupted"):
        image.process(src, current.image_dir)
    assert all(p.read_bytes() == data for p, data in before.items())
    Image.new("RGB", (100, 100), "white").save(src)
    with pytest.raises(image.ImageProblem):
        image.process(src, current.image_dir)
    assert all(p.read_bytes() == data for p, data in before.items())


def test_interrupted_and_concurrent_search(tmp_path, offline):
    from concurrent.futures import ThreadPoolExecutor
    from smoothstone.job import Job

    job = Job(tmp_path)
    dest = job.image_dir / "found"
    dest.mkdir(parents=True)
    (dest / "photo_private.jpg").write_bytes(b"mine")
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda q: find.fetch(q, dest), ["a", "b"]))
    record = json.loads((dest / "found.json").read_text())
    assert all(find._digest(dest / k) == v for k, v in record["generated"].items())
    (dest / ".previous-test").mkdir()
    (dest / "found.json").unlink()
    assert not job.found_photos()


def test_owned_subject_before_figure():
    assert find.subject_from_request("my dog Max figurine") is None
    assert find.subject_from_request("my dog figurine") is None
    assert find.subject_from_request("my favorite astronaut Neil Armstrong figurine") == "Neil Armstrong"
