"""Exercise figure cache boundaries with synthetic geometry and controlled trait results."""
from pathlib import Path

import pytest
import trimesh

from smoothstone import figure


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    photo = tmp_path / "source.png"
    photo.write_bytes(b"input")
    calls = []

    def lift(render, out, seed):
        if not out.exists():
            calls.append((out.name, figure.lift_octree()))
            trimesh.creation.box([1, 2, 1]).export(out)
        return out

    def graft(body, head, crop, out):
        trimesh.creation.box([2, 1, 1]).export(out)
        return {"used": True}

    monkeypatch.setattr(figure, "screen", lambda photos, *a: (photos, {"glasses": False}))
    monkeypatch.setattr(figure, "skin", lambda photos: [])
    monkeypatch.setattr(figure, "face_crop", lambda *a: None)
    monkeypatch.setattr(figure, "style_checked", lambda photos, out, *a, **k: out.write_bytes(b"render"))
    monkeypatch.setattr(figure, "head_crop", lambda *a: {"crop": True})
    monkeypatch.setattr(figure, "lift", lift)
    monkeypatch.setattr(figure, "graft", graft)
    monkeypatch.setenv("STONE_LIFT_OCTREE", "256")
    monkeypatch.setenv("STONE_HEAD_GRAFT", "1")
    return lambda **kw: figure.make([photo], tmp_path / "cache", **kw), calls


def test_cache_fields(pipeline):
    make, _ = pipeline
    assert make(seed=7, extra="1") != make(seed=71, extra="")


def test_graft_switch(pipeline, monkeypatch):
    make, calls = pipeline
    for enabled, width in [("1", 2), ("0", .5), ("1", 2)]:
        monkeypatch.setenv("STONE_HEAD_GRAFT", enabled)
        assert trimesh.load(make()).extents[0] == pytest.approx(width)
    assert len(calls) == 2


def test_resolution(pipeline, monkeypatch):
    make, calls = pipeline
    make()
    monkeypatch.setenv("STONE_LIFT_OCTREE", "384")
    make()
    make()
    assert calls == [(name, grid) for grid in ("256", "384") for name in ("lift.glb", "head.glb")]


def test_interrupted_fallback(pipeline, monkeypatch, tmp_path):
    make, calls = pipeline

    def interrupt(src, dst):
        Path(dst).write_bytes(b"half")
        raise OSError("interrupted")

    monkeypatch.setenv("STONE_HEAD_GRAFT", "0")
    with monkeypatch.context() as m:
        m.setattr(figure.shutil, "copyfile", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            make()
    assert not list(tmp_path.rglob("figure.stl"))
    assert trimesh.load(make()).is_volume and len(calls) == 1


def test_interrupted_mode_change(pipeline, monkeypatch):
    make, _ = pipeline
    monkeypatch.setenv("STONE_HEAD_GRAFT", "0")
    make()
    write = Path.write_text

    def interrupt(path, *args, **kwargs):
        if path.name.startswith("graft."):
            raise OSError("interrupted marker")
        return write(path, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setenv("STONE_HEAD_GRAFT", "1")
        m.setattr(Path, "write_text", interrupt)
        with pytest.raises(OSError, match="marker"):
            make()
    assert trimesh.load(make()).extents[0] == pytest.approx(.5)


def test_keep_open_body(tmp_path, monkeypatch):
    body = trimesh.creation.box([1, 2, .5])
    body.update_faces(range(3, 12))
    fragment = trimesh.creation.box([.25]*3).apply_translation([3, 0, 0])
    src = tmp_path / "lift.glb"
    (body + fragment).export(src)
    monkeypatch.setattr(figure, "_remesh", lambda part: part.convex_hull)
    info = figure.repair(src, tmp_path / "body.stl")
    assert info["watertight"] and info["width"] == pytest.approx(.5)


@pytest.mark.parametrize("recover", [True, False])
def test_face_required(tmp_path, monkeypatch, recover):
    want = dict(face=True, glasses=False, hat=False, beard=False)
    responses = iter([dict(want, face=False), dict(want, face=recover, hat=True), dict(want, face=False)])
    monkeypatch.setattr(figure, "style", lambda photos, out, *a, **k: out.write_text(out.name))
    monkeypatch.setattr(figure, "traits", lambda *a: [next(responses)])
    out = tmp_path / "style.png"
    args = ([tmp_path / "source.png"], out, "chibi", "person", 7, "", want)
    if recover:
        figure.style_checked(*args)
        assert out.read_text() == "style-8.png"
    else:
        with pytest.raises(figure.FigureProblem, match="face"):
            figure.style_checked(*args)
        assert not out.exists()


def test_portrait_priority_and_cache_recovery(tmp_path, monkeypatch):
    supplied, found = tmp_path / "source.jpg", tmp_path / "photo_1.jpg"
    supplied.write_bytes(b"portrait")
    found.write_bytes(b"other")
    monkeypatch.setattr(figure, "traits", lambda photos, *_: [dict(face=True, hat=p == supplied) for p in photos])
    for _ in range(2):
        photos, want = figure.screen([found, supplied], "person", tmp_path)
        assert photos == [supplied] and want["hat"]
        next(tmp_path.glob("screen-*.json")).write_text("{")


def test_no_unchecked_fallback(tmp_path, monkeypatch):
    replies = iter([[{"face": False}], None, None])
    monkeypatch.setattr(figure, "traits", lambda *a: next(replies))
    monkeypatch.setattr(figure, "style", lambda photos, out, *a, **k: out.write_text("image"))
    with pytest.raises(figure.FigureProblem):
        figure.style_checked([], tmp_path / "style.png", "chibi", "person", 7, "", {"face": True})
    assert not (tmp_path / "style.png").exists()
