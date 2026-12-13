"""stone doctor on real gallery photos, read by a small model: words alone against words plus --looks.

uv run python evals/doctor/photos.py split                 # writes photo_split.jsonl (once; never reshuffle)
uv run python evals/doctor/photos.py prepare dev --batch /path/to/new-folder
uv run python evals/doctor/photos.py knn                   # nearest gallery photos (needs the vision extra)
uv run python evals/doctor/photos.py score dev|heldout [--batch /path/to/folder] [--json] [--show]

The photos are failures/gallery's real ones (no synthetic frames, no healthy prints). photo_split.jsonl
puts every third photo of each failure, sorted by a hash of its file name, in "dev" (plus the owner's K2
photo, which the words were already tuned on) and the rest in "heldout". LOOK_LR and LOOK_FLOOR in
doctor.py, and any word change made after looking at photo replies, may use dev only. heldout is asked
once per skill text and scored as is.

For a local trial, prepare a new folder for one model. Give each .prompt and matching .jpg
to a fresh responder with no access to the gallery or answer files. Save its next command as
plain text in a matching .reply. Score with the same folder. Empty replies count as misses.
The scorer never executes replies. Without --batch it uses recorded replies from photo_runs.jsonl.
"words" drops --looks and "looks" keeps it, so both use the same readings.

knn searches each photo's 40 nearest gallery photos (photo_match.py; the photo and every frame of its print
left out) and records, in photo_knn.jsonl, the ones scoring reads: down to the KNN_K-th that is not a
held-out photo, as [file, cosine to 3 places]; a neighbor's failure is its folder. Scoring needs no model
either; a new KNN_K means running knn again. "knn" ranks by words, --looks and the
neighbors' vote, the way stone doctor --image does; "knn_strict" also drops every held-out photo from the
neighbors, the bound if the gallery held only what tuning saw; dev always scores that way, so no
held-out label reaches the tuning.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import shlex
import sys
from pathlib import Path

from smoothstone import doctor

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GALLERY = ROOT / "failures" / "gallery"
SPLIT = HERE / "photo_split.jsonl"
RUNS = HERE / "photo_runs.jsonl"
KNN = HERE / "photo_knn.jsonl"
SKILL = ROOT / "skill" / "doctor.md"
SAVED = "stone-job/doctor/case/photo.jpg"


def _rows(path: Path) -> list[dict]:
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()] if path.exists() else []


def make_split() -> list[dict]:
    labels = [r for r in _rows(GALLERY / "labels.jsonl") if not r["synthetic"] and r["failure"] != "healthy"]
    by = collections.defaultdict(list)
    for r in labels:
        by[r["failure"]].append(r)
    out = []
    for fid in sorted(by):
        for i, r in enumerate(sorted(by[fid], key=lambda r: hashlib.sha1(r["file"].encode()).hexdigest())):
            split = "dev" if i % 3 == 2 or r["source"].startswith("owner") else "heldout"
            out.append({"file": r["file"], "failure": fid, "also": r["also"], "split": split})
    return out


def prompt(photo: Path) -> str:
    look = doctor.case_next({"state": "look", "image": SAVED})
    return "\n".join([
        "You are the agent in the skill below. Follow it.", "", "<skill>", SKILL.read_text(), "</skill>", "",
        "A person sent a photo of a 3D print and says only that it failed. They are away, so describe it yourself.",
        "You already ran these:", "", "$ stone doctor --image photo.jpg",
        f"Photo saved (EXIF removed, at most {doctor.MAX_PX} px): {SAVED}", doctor.IMAGE_MATCH_ON,
        "Look at it: describe what you see, and pass the ids that match it with --looks (each id and its look: "
        "stone doctor looks). If you cannot see images, ask the person what it looks like.",
        f"NEXT: {look}", "", "$ stone doctor looks", *doctor.looks_lines(),
        'NEXT: stone doctor "<what you see, in these words>" --looks <the ids that match, likeliest first>', "",
        f"The photo is at {photo}. Read it. Then reply with only the next stone doctor command, on one line.",
    ])


def parse(reply: str) -> tuple[str, list[str]]:
    """The words and --looks ids of the stone doctor command in a reply."""
    for line in reversed(reply.strip().strip("`").splitlines()):
        line = line.strip().strip("`").removeprefix("$ ").strip()
        if not line.startswith("stone doctor"):
            continue
        try:
            argv = shlex.split(line)[2:]
        except ValueError:
            argv = line.split()[2:]
        words, looks, i = [], "", 0
        while i < len(argv):
            if argv[i] == "--looks" and i + 1 < len(argv):
                looks, i = argv[i + 1], i + 2
            elif argv[i].startswith("--looks="):
                looks, i = argv[i].split("=", 1)[1], i + 1
            elif argv[i].startswith("--"):
                i += 2
            else:
                words.append(argv[i])
                i += 1
        return " ".join(words), doctor.look_ids(looks)[0]
    return "", []


def tasks(split: str, root: Path):
    for row in _rows(SPLIT):
        if row["split"] != split:
            continue
        name = row["file"]
        source = (GALLERY / name).resolve()
        if not source.is_relative_to(GALLERY.resolve()) or source.suffix != ".jpg":
            raise ValueError("invalid gallery path")
        image = root / (hashlib.sha256(name.encode()).hexdigest()[:20] + ".jpg")
        yield name, image, source.read_bytes(), prompt(Path(image.name))


def prepare(split: str, root: Path) -> None:
    if not SKILL.is_file():
        raise ValueError("prepare needs the bundled skill/doctor.md")
    root.mkdir(parents=True)
    for _, image, raw, text in tasks(split, root):
        with image.open("xb") as stream:
            stream.write(raw)
        with image.with_suffix(".prompt").open("x", encoding="utf-8") as stream:
            stream.write(text)


def batch_runs(split: str, root: Path) -> list[dict]:
    rows = []
    for name, image, raw, text in tasks(split, root):
        instruction = image.with_suffix(".prompt")
        if (image.is_symlink() or instruction.is_symlink() or image.read_bytes() != raw
                or instruction.read_text(encoding="utf-8") != text):
            raise ValueError(f"changed photo or prompt for {image.stem}")
        reply = image.with_suffix(".reply")
        if not reply.is_file() or reply.is_symlink():
            raise ValueError(f"missing local reply for {image.stem}")
        words, looks = parse(reply.read_text(encoding="utf-8"))
        rows.append(dict(file=name, split=split, words=words, looks=looks))
    return rows


def knn() -> None:
    from smoothstone import photo_match

    ok, why = photo_match.available()
    if not ok:
        raise SystemExit(f"image match off: {why}")
    rows = _rows(SPLIT)
    held = {r["file"] for r in rows if r["split"] == "heldout"}
    out = []
    for r in rows:
        near = keep(photo_match.neighbors(GALLERY / r["file"], 40, {r["file"]}), held)
        out.append(json.dumps({"file": r["file"], "near": [[f, round(s, 3)] for f, _, s in near]},
                              separators=(",", ":")) + "\n")
    KNN.write_text("".join(out))
    print(f"neighbors for {len(rows)} photos")


def keep(near: list, held: set[str]) -> list:
    """The neighbors knn and knn_strict read: through the KNN_K-th one outside held, or all of them."""
    outside = 0
    for i, n in enumerate(near):
        outside += n[0] not in held
        if outside == doctor.KNN_K:
            return near[:i + 1]
    return near


def neighbors() -> dict[str, list[tuple[str, str, float]]]:
    """Each photo's recorded neighbors as (file, failure, cosine); the failure is the file's folder."""
    return {r["file"]: [(f, f.split("/")[0], s) for f, s in r["near"]] for r in _rows(KNN)}


def score(split: str, skill: str | None = None, *, replies=None) -> dict:
    """Top-1 and top-3 for each way of ranking, on the latest skill text's replies for the split."""
    truth = {r["file"]: r for r in _rows(SPLIT) if r["split"] == split}
    if replies is None:
        records = [r for r in _rows(RUNS) if r["split"] == split]
        if records and skill is None:
            skill = records[-1]["skill"]
        replies = [r for r in records if r["skill"] == skill]
    runs = {r["file"]: r for r in replies}
    if (not truth or runs.keys() != truth.keys() or len(runs) != len(replies)
            or len({(r.get("skill"), r.get("model")) for r in replies}) != 1
            or any(r["split"] != split for r in replies)):
        raise ValueError("expected exactly one response per photo in this split")
    from smoothstone import photo_match

    near = neighbors()
    held = {r["file"] for r in _rows(SPLIT) if r["split"] == "heldout"}
    out = {}
    for way in ("words", "looks", "looks_only", "knn", "knn_strict"):
        rows, strict = [], split == "dev" or way == "knn_strict"  # tuning on dev sees no held-out label
        for f, r in sorted(runs.items()):
            said = "" if way == "looks_only" else r["words"]
            nb = [n for n in near.get(f, []) if not strict or n[0] not in held]
            votes = photo_match.votes(nb, doctor.KNN_K) if way.startswith("knn") else {}
            d = doctor.diagnose(said, None, None, [] if way == "words" else r["looks"], votes)
            ranked = [fid for fid, _ in d["failures"]][:3]
            want = truth[f]["failure"]
            rows.append({"file": f, "want": want, "got": ranked, "top1": ranked[:1] == [want], "top3": want in ranked})
        n = len(rows)
        out[way] = {"n": len(rows), "top1": round(sum(r["top1"] for r in rows) / n, 4),
                    "top3": round(sum(r["top3"] for r in rows) / n, 4),
                    "passing": sorted(r["file"] for r in rows if r["top1"]),
                    "confusions": collections.Counter(f"{r['want']} -> {r['got'][0] if r['got'] else 'nothing'}"
                                                      for r in rows if not r["top1"]).most_common(),
                    "rows": rows}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=("split", "prepare", "knn", "score"))
    ap.add_argument("split", nargs="?", default="dev", choices=("dev", "heldout"))
    ap.add_argument("--batch", type=Path)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--show", action="store_true", help="every miss, with the reply")
    a = ap.parse_args(argv)
    if a.cmd == "split":
        if SPLIT.exists():
            print(f"{SPLIT.name} exists; the split is fixed")
            return 1
        rows = make_split()
        SPLIT.write_text("".join(json.dumps(r) + "\n" for r in rows))
        print(collections.Counter(r["split"] for r in rows))
        return 0
    if a.cmd == "prepare":
        if a.batch is None:
            ap.error("prepare needs --batch with a new folder")
        prepare(a.split, a.batch)
        return 0
    if a.cmd == "knn":
        knn()
        return 0
    batch = batch_runs(a.split, a.batch) if a.batch else None
    s = score(a.split, replies=batch)
    if a.json:
        print(json.dumps({w: {k: v for k, v in m.items() if k != "rows"} for w, m in s.items()}, indent=1))
        return 0
    for way, m in s.items():
        print(f"{a.split} {way}: n={m['n']} top-1 {m['top1']:.0%} top-3 {m['top3']:.0%}")
    for way in ("looks", "knn"):
        print(f"confusions ({way}):", ", ".join(f"{k} x{v}" for k, v in s[way]["confusions"][:10]))
    if a.show:
        replies = {r["file"]: r for r in (batch or _rows(RUNS))}
        for r in s["knn"]["rows"]:
            if not r["top1"]:
                print(f"{r['file']}: got {r['got']} | looks {replies[r['file']]['looks']} | {replies[r['file']]['words'][:160]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
