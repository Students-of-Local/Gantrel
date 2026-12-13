"""An unsuccessful gallery import must leave the previous evidence intact."""
from pathlib import Path

import pytest
from PIL import Image


@pytest.fixture
def gallery(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "tools"))
    import gallery_add as tool

    for name, path in (("GALLERY", tmp_path), ("LABELS", tmp_path / "labels.jsonl"),
                       ("CREDITS", tmp_path / "CREDITS.md")):
        monkeypatch.setattr(tool, name, path)
    tool.LABELS.write_text("")
    tool.CREDITS.write_text(tool.render([]))
    label = dict(failure="stringing", slug="fine-lines", author="Example", license="CC BY 4.0",
                 source="Test", url="https://example.org/photo", note="Fine lines")
    src = Path(__file__).parents[1] / "examples/images/tree.png"
    return tool, label, src


@pytest.mark.parametrize("bad", [
    {"note": " "}, {"author": ""}, {"source": " "}, {"url": None}, {"url": "https://"},
    {"also": ["stringing"]}, {"printer": "  "}, {"synthetic": "false"},
])
def test_invalid_credit(gallery, bad):
    tool, label, src = gallery
    with pytest.raises(SystemExit):
        tool.add(src, {**label, **bad})
    assert not tool.LABELS.read_bytes() and not list(tool.GALLERY.rglob("*.jpg"))


def test_failed_credits_leave_no_orphan(gallery, monkeypatch):
    tool, label, src = gallery
    before = tool.CREDITS.read_bytes()
    def fail(rows):
        raise ValueError("cannot render")
    monkeypatch.setattr(tool, "render", fail)
    with pytest.raises(ValueError):
        tool.add(src, label)
    assert tool.CREDITS.read_bytes() == before and not tool.LABELS.read_bytes()
    assert not list(tool.GALLERY.rglob("*.jpg"))


def test_repeated_add_preserves_first_entry(gallery):
    tool, label, src = gallery
    name = tool.add(src, label)
    with pytest.raises(SystemExit):
        tool.add(src, label)
    rows = tool.load(tool.LABELS)
    assert len(rows) == 1 and rows[0]["file"] == name
    assert tool.CREDITS.read_text() == tool.render(rows)
    with Image.open(tool.GALLERY / name) as im:
        assert im.format == "JPEG" and max(im.size) <= 768 and not im.getexif()


@pytest.mark.parametrize("target", ["LABELS", "CREDITS"])
def test_publish_failure_preserves_previous_gallery(gallery, monkeypatch, target):
    tool, label, src = gallery
    tool.add(src, label)
    before = {p: p.read_bytes() for p in tool.GALLERY.rglob("*") if p.is_file()}
    replace = Path.replace

    def fail(path, destination):
        if destination == getattr(tool, target):
            raise OSError("publication failed")
        return replace(path, destination)

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(OSError, match="publication failed"):
        tool.add(src, {**label, "slug": "second-photo"})
    assert before == {p: p.read_bytes() for p in tool.GALLERY.rglob("*") if p.is_file()}
    assert not (tool.GALLERY / ".adding").exists()
