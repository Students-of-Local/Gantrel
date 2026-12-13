"""Download a Hugging Face repo with many parallel range requests.

python tools/figure/fetch.py <repo_id> <dest_dir> [--conn 48]

Some links cap each connection at a few hundred KB/s; many ranges at once fill the line.
Each file is checked against the size the Hub reports. Files already complete are skipped.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CHUNK = 16 * 1024 * 1024
AGENT = "smoothstone-fetch/0.1"
REPO_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


def validate_repo(repo: str) -> str:
    if not REPO_RE.fullmatch(repo) or ".." in repo.split("/"):
        raise ValueError(f"invalid Hugging Face repo id: {repo!r}")
    return repo


def safe_dest(dest: Path, rel: str) -> Path:
    if not rel or "\\" in rel or rel.startswith("/"):
        raise ValueError(f"unsafe remote path: {rel!r}")
    p = Path(rel)
    if p.is_absolute() or any(part in ("", ".", "..") for part in p.parts):
        raise ValueError(f"unsafe remote path: {rel!r}")
    root = dest.resolve()
    cur = root
    for part in p.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"refusing symlink path inside destination: {rel!r}")
    out = cur.resolve()
    if not out.is_relative_to(root) or out == root:
        raise ValueError(f"remote path escapes destination: {rel!r}")
    return out


def files(repo: str) -> list[tuple[str, int]]:
    repo = validate_repo(repo)
    url = f"https://huggingface.co/api/models/{repo}/tree/main?recursive=true"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as r:
        return [(f["path"], int(f["size"])) for f in json.load(r) if f["type"] == "file"]


def get_range(url: str, start: int, end: int, tries: int = 8) -> bytes:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Range": f"bytes={start}-{end}"})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            if len(data) == end - start + 1:
                return data
        except Exception:
            pass
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"range {start}-{end} of {url} failed")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("dest")
    ap.add_argument("--conn", type=int, default=48)
    a = ap.parse_args()
    repo = validate_repo(a.repo)
    dest = Path(a.dest)
    dest.mkdir(parents=True, exist_ok=True)
    todo = []
    for p, s in files(repo):
        out = safe_dest(dest, p)
        if not (out.exists() and out.stat().st_size == s):
            todo.append((p, out, s))
    total = sum(s for _, _, s in todo)
    done = [0]
    lock = threading.Lock()
    t0 = time.time()
    with ThreadPoolExecutor(a.conn) as pool:
        for path, out, size in todo:
            quoted = urllib.parse.quote(path, safe="/")
            url = f"https://huggingface.co/{repo}/resolve/main/{quoted}"
            out.parent.mkdir(parents=True, exist_ok=True)
            part = out.with_name(out.name + ".part")
            if part.is_symlink():
                raise ValueError(f"refusing symlink part file: {part}")
            with open(part, "wb") as f:
                f.truncate(size)

            def job(start, url=url, part=part, size=size):
                end = min(start + CHUNK, size) - 1
                data = get_range(url, start, end)
                fd = os.open(part, os.O_WRONLY)
                try:
                    os.pwrite(fd, data, start)
                finally:
                    os.close(fd)
                with lock:
                    done[0] += len(data)
                    mb = done[0] / 1e6
                    print(f"\r{mb:,.0f} / {total / 1e6:,.0f} MB  {mb / (time.time() - t0):.1f} MB/s",
                          end="", file=sys.stderr, flush=True)

            list(pool.map(job, range(0, max(size, 1), CHUNK))) if size else None
            part.rename(out)
    print(f"\ndone: {len(todo)} files, {total / 1e9:.2f} GB in {time.time() - t0:.0f} s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
