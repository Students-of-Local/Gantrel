"""Add one photo to the failure gallery: resize, strip metadata, append its label, refresh CREDITS.md.

uv run python tools/gallery_add.py PHOTO --failure stringing --slug benchy-hairs \\
    --license "CC BY 2.0" --author "Jane Doe" --url https://www.flickr.com/photos/... \\
    --title "Stringy benchy" --source "Flickr" --note "fine hairs span the gap between the two towers" \\
    [--also warping ...] [--printer prusa_mk4s] [--material PLA] [--synthetic]

Look at the photo before you label it: keep it only when the failure is plain to see.
"""
import argparse
import json
import re
import sys
import tempfile
from urllib.parse import urlsplit
from pathlib import Path

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gallery_credits import CREDITS, GALLERY, HEALTHY, LABELS, LICENSES, failure_ids, load, render  # noqa: E402

MAX_SIDE = 768
QUALITY = 85


def shrink(src, dst):
    """Upright, RGB, at most MAX_SIDE px, JPEG q85, no EXIF/ICC/XMP (PIL writes none unless asked)."""
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    clean = Image.new("RGB", im.size)
    clean.paste(im)
    dst.parent.mkdir(parents=True, exist_ok=True)
    clean.save(dst, "JPEG", quality=QUALITY, optimize=True)


def add(src, label, write_credits=True):
    failure = label["failure"]
    if failure != HEALTHY and failure not in failure_ids():
        raise SystemExit(f"{failure}: not a taxonomy id (src/smoothstone/failures/taxonomy.json)")
    for a in label.get("also", []):
        if a not in failure_ids():
            raise SystemExit(f"also {a}: not a taxonomy id")
    if label["license"] not in LICENSES:
        raise SystemExit(f"{label['license']}: not on the allowlist {sorted(LICENSES)}")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", label["slug"]):
        raise SystemExit("slug: lowercase words joined by -")
    for key in ("author", "source", "note", "printer", "material"):
        if key in ("printer", "material") and label.get(key) is None:
            continue
        if not isinstance(label.get(key), str) or not label[key].strip():
            raise SystemExit(f"{key} must be nonempty")
    if failure in label.get("also", []):
        raise SystemExit("also must not repeat the primary failure")
    if not isinstance(label.get("synthetic", False), bool):
        raise SystemExit("synthetic must be a boolean")
    if not label.get("synthetic") and label["license"] != "MIT":
        url = urlsplit(label.get("url") or "")
        if url.scheme != "https" or not url.hostname:
            raise SystemExit("a real photo needs an HTTPS source URL")
    rel = f"{failure}/{label['slug']}.jpg"
    dst = GALLERY / rel
    if dst.exists():
        raise SystemExit(f"{rel} already exists")
    row = {"file": rel, "failure": failure, "also": label.get("also", []), "printer": label.get("printer"),
           "material": label.get("material"), "title": label.get("title"), "source": label["source"],
           "license": label["license"], "author": label["author"], "url": label.get("url"),
           "note": label["note"], "synthetic": bool(label.get("synthetic", False))}
    # Serialize additions and prepare all three files before changing the gallery.
    lock = GALLERY / ".adding"
    try:
        lock.mkdir()
    except FileExistsError:
        raise SystemExit("another gallery import is in progress") from None
    try:
        with tempfile.TemporaryDirectory(dir=GALLERY) as scratch:
            stage = Path(scratch)
            rows = load(LABELS)
            if dst.exists() or any(r["file"] == rel for r in rows):
                raise SystemExit(f"{rel} already exists")
            old = LABELS.read_bytes()
            (stage / "previous").hardlink_to(LABELS)
            separator = b"\n" if old and not old.endswith(b"\n") else b""
            (stage / "labels").write_bytes(old + separator + (json.dumps(row, ensure_ascii=False) + "\n").encode())
            if write_credits:
                (stage / "credits").write_text(render([*rows, row]), encoding="utf-8")
            shrink(src, stage / "photo")
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.hardlink_to(stage / "photo")
            try:
                (stage / "labels").replace(LABELS)
                if write_credits:
                    (stage / "credits").replace(CREDITS)
            except OSError:
                if not (stage / "labels").exists():
                    (stage / "previous").replace(LABELS)
                dst.unlink()
                raise
    finally:
        lock.rmdir()
    return rel


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("photo", type=Path)
    for k in ("failure", "slug", "license", "author", "source", "note"):
        p.add_argument(f"--{k}", required=True)
    for k in ("url", "title", "printer", "material"):
        p.add_argument(f"--{k}")
    p.add_argument("--also", nargs="*", default=[])
    p.add_argument("--synthetic", action="store_true")
    a = vars(p.parse_args())
    rel = add(a.pop("photo"), a)
    print(f"added failures/gallery/{rel}")


if __name__ == "__main__":
    main()
