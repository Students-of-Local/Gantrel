"""gantrel-forma: Forma's pure-Rust / WASM headless 3D engine in Gantrel.

doctor finds native forma or the pinned forma-3d WASM runtime; fetch downloads the pinned MIT npm tarball
only with --yes and only when its SHA256 matches the pin; spec prints the compact Forma-Pipe reference or
GBNF grammar for constrained decoding. Nothing here installs system software or touches a printer.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import platform
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from . import pin

CLI = "forma"
VERSION_TIMEOUT = 30
NET_TIMEOUT = 60
MAX_DOWNLOAD_BYTES = 10 * 1024 * 1024
MAX_UNPACK_BYTES = 16 * 1024 * 1024


class Refused(Exception):
    pass


def emit(data: dict) -> None:
    print(json.dumps(data), flush=True)


def data_dir() -> Path:
    return Path.home() / ".local" / "share" / "gantrel" / "forma" / pin.VERSION


def cli_name() -> str:
    return f"{CLI}.exe" if platform.system().lower() == "windows" else CLI


def wasm_entry(root: Path | None = None) -> Path:
    return (root or data_dir()) / "pkg" / "bin" / "forma.mjs"


def find() -> tuple[list[str], str] | None:
    """Resolve Forma's command prefix and runtime kind ('native' or 'wasm')."""
    env = os.environ.get("GANTREL_FORMA")
    if env:
        resolved = env if Path(env).is_file() else shutil.which(env)
        if not resolved:
            return None
        if resolved.endswith(".mjs"):
            node = shutil.which("node")
            return ([node, resolved], "wasm") if node else None
        return ([resolved], "native")

    found = shutil.which(CLI)
    if found and version_of([found]) == pin.VERSION:
        return ([found], "native")
    own_native = data_dir() / cli_name()
    if own_native.is_file():
        return ([str(own_native)], "native")
    entry = wasm_entry()
    if entry.is_file():
        node = shutil.which("node")
        if node:
            return ([node, str(entry)], "wasm")
    return ([found], "native") if found else None


def version_of(cmd: list[str]) -> str | None:
    try:
        p = subprocess.run([*cmd, "--version"], capture_output=True, text=True, timeout=VERSION_TIMEOUT,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.match(r"forma (\S+)", p.stdout.strip())
    return m.group(1) if p.returncode == 0 and m else None


def install_steps() -> dict:
    url = f"{pin.REGISTRY}/{pin.TARBALL}"
    return {
        "url": url,
        "sha256": pin.SHA256,
        "steps": [
            "gantrel-forma fetch --yes",
            f"or by hand: download {url}",
            f"check its SHA256 is {pin.SHA256}",
            f"unpack package/ into {data_dir() / 'pkg'} (requires Node >= 18 on PATH)",
            f"or build native forma from {pin.REPO} @ {pin.COMMIT[:12]} and set GANTREL_FORMA",
        ],
    }


def doctor(args) -> int:
    found = find()
    cmd, runtime = found if found else (None, None)
    path = cmd[-1] if cmd else None
    version = version_of(cmd) if cmd else None
    out: dict = {"ok": version is not None, "runtime": runtime if version else None,
                 "path": path, "version": version, "pinned": version == pin.VERSION}
    if version is None:
        out["node"] = shutil.which("node") is not None
        out["install"] = install_steps()
    if args.json:
        emit(out)
    elif version:
        note = "" if out["pinned"] else f" (Gantrel is tested with {pin.VERSION})"
        print(f"{CLI} {version} ({runtime}) at {path}{note}")
    else:
        print(f"{CLI} not found" if not path else f"{path} did not answer --version")
        print("\n".join(out["install"]["steps"]))
    return 0 if out["ok"] else 1


def _check_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme == "https":
        return url
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1"):
        return url
    raise Refused(f"refusing non-HTTPS download URL: {url}")


def release_base() -> str:
    return _check_url(os.environ.get("GANTREL_FORMA_RELEASE", pin.REGISTRY).rstrip("/"))


def download(url: str, dest: Path) -> str:
    _check_url(url)
    h, total = hashlib.sha256(), 0
    with urllib.request.urlopen(url, timeout=NET_TIMEOUT) as r, dest.open("wb") as f:
        _check_url(r.geturl())
        cl = r.headers.get("Content-Length")
        expected = int(cl) if cl and cl.isdigit() else None
        if expected is not None and expected > MAX_DOWNLOAD_BYTES:
            raise Refused(f"download size {expected} exceeds {MAX_DOWNLOAD_BYTES} bytes")
        while chunk := r.read(1 << 16):
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise Refused(f"download exceeded {MAX_DOWNLOAD_BYTES} bytes")
            h.update(chunk)
            f.write(chunk)
    if expected is not None and total != expected:
        raise Refused(f"truncated download: got {total} of {expected} bytes")
    return h.hexdigest()


def _safe_member_rel(name: str) -> str:
    if "\x00" in name or "\\" in name:
        raise Refused(f"tarball member has illegal characters: {name}")
    norm = posixpath.normpath(name.lstrip("./"))
    if norm == "package":
        return ""
    if not norm.startswith("package/"):
        raise Refused(f"tarball member outside package/: {name}")
    rel = norm[len("package/"):]
    if not rel or rel.startswith("/") or ".." in rel.split("/"):
        raise Refused(f"tarball member escapes package/: {name}")
    return rel


def unpack_pkg(tarball: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    unpacked, seen = 0, set()
    with tarfile.open(tarball, "r:gz") as tf:
        for m in tf.getmembers():
            if m.issym() or m.islnk() or not (m.isfile() or m.isdir()):
                raise Refused(f"tarball contains disallowed entry type: {m.name}")
            rel = _safe_member_rel(m.name)
            if not rel or m.isdir():
                continue
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(m)
            if src is None:
                raise Refused(f"could not read tarball member {m.name}")
            with src, target.open("wb") as out:
                while chunk := src.read(1 << 16):
                    unpacked += len(chunk)
                    if unpacked > MAX_UNPACK_BYTES:
                        raise Refused(f"unpacked tarball exceeds {MAX_UNPACK_BYTES} bytes")
                    out.write(chunk)
            seen.add(rel)
    missing = [f for f in pin.REQUIRED_FILES if f not in seen]
    if missing:
        raise Refused(f"the forma-3d tarball is missing: {', '.join(missing)}")


def _swap_dir(new_dir: Path, final_dir: Path, backup_dir: Path) -> None:
    had_old = final_dir.exists()
    if had_old:
        os.replace(final_dir, backup_dir)
    try:
        os.replace(new_dir, final_dir)
    except OSError:
        if had_old and backup_dir.exists() and not final_dir.exists():
            os.replace(backup_dir, final_dir)
        raise


def fetch(args) -> int:
    try:
        url = f"{release_base()}/{pin.TARBALL}"
    except Refused as e:
        emit({"ok": False, "error": str(e)})
        return 1
    if not args.yes:
        emit({"ok": False, "error": "nothing downloaded: run gantrel-forma fetch --yes to download it",
              "url": url, "sha256": pin.SHA256})
        return 2
    node = shutil.which("node")
    if not node:
        emit({"ok": False, "error": "node (>= 18) is not on PATH; forma-3d's WASM CLI needs Node.js",
              "install": install_steps()})
        return 1
    final = data_dir()
    made = [p for p in (final, *final.parents) if not p.exists()]
    work = None
    try:
        final.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=".fetch-", dir=final))
        tarball = work / pin.TARBALL
        got = download(url, tarball)
        if got != pin.SHA256:
            raise Refused(f"{pin.TARBALL} has SHA256 {got}, not the pinned {pin.SHA256}")
        staged = work / "pkg"
        unpack_pkg(tarball, staged)
        if (ver := version_of([node, str(staged / "bin" / "forma.mjs")])) != pin.VERSION:
            raise Refused(f"the unpacked forma-3d reports version {ver}, not {pin.VERSION}")
        _swap_dir(staged, final / "pkg", work / "old-pkg")
    except (Refused, OSError, tarfile.TarError, http.client.HTTPException, ValueError) as e:
        emit({"ok": False, "error": str(e)})
        return 1
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)
        for p in made:
            try:
                p.rmdir()
            except OSError:
                break
    emit({"ok": True, "runtime": "wasm", "path": str(wasm_entry(final)), "version": pin.VERSION,
          "sha256": pin.SHA256})
    return 0


def spec(args) -> int:
    found = find()
    if not found:
        msg = f"{CLI} is not installed; run gantrel-forma doctor"
        emit({"ok": False, "error": msg}) if args.json else print(msg, file=sys.stderr)
        return 1
    argv = [*found[0], "spec", "--dialect", args.dialect, *(["--gbnf"] if args.gbnf else [])]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=VERSION_TIMEOUT, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        msg = f"forma spec failed: {e}"
        emit({"ok": False, "error": msg}) if args.json else print(msg, file=sys.stderr)
        return 1
    if p.returncode != 0:
        msg = p.stderr.strip() or f"forma spec exited {p.returncode}"
        emit({"ok": False, "error": msg}) if args.json else print(msg, file=sys.stderr)
        return 1
    if args.json:
        emit({"ok": True, "dialect": args.dialect, "gbnf": args.gbnf, "text": p.stdout})
    else:
        sys.stdout.write(p.stdout)
    return 0


def make_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gantrel-forma",
                                description="Fast pure-Rust / WASM 3D parts, zero-GPU previews, and GBNF grammar.")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("doctor", help=f"find {CLI} or pinned forma-3d {pin.VERSION}")
    d.add_argument("--json", action="store_true")
    f = sub.add_parser("fetch", help=f"download pinned forma-3d {pin.VERSION} WASM runtime into {data_dir()}")
    f.add_argument("--yes", action="store_true", help="the person agreed to the download")
    s = sub.add_parser("spec", help="print the compact Forma-Pipe reference or GBNF grammar")
    s.add_argument("--dialect", choices=("pipe", "compact"), default="pipe")
    s.add_argument("--gbnf", action="store_true", help="print the formal GBNF grammar for constrained decoding")
    s.add_argument("--json", action="store_true")
    b = sub.add_parser("build", help="build a millimeter Forma-Pipe design into the job folder and check it prints")
    b.add_argument("design", nargs="?", help="design script (default <job>/design.forma)")
    b.add_argument("--job", default="./forma-job", help="job folder inside the working folder (default ./forma-job)")
    b.add_argument("--size", type=int, default=512, help="4-view preview PNG size in pixels (128..1024)")
    m = sub.add_parser("measure", help="bounding box (mm), volume, and genus of a .forma script or STL")
    m.add_argument("file")
    pr = sub.add_parser("preview", help="render a zero-GPU 4-view PNG and optional millimeter SVG blueprint")
    pr.add_argument("file", help=".forma script (or .stl/.glb/.obj with native forma)")
    pr.add_argument("--out", required=True, help="output 4-view preview PNG path")
    pr.add_argument("--draw", help="optional output millimeter SVG blueprint path")
    pr.add_argument("--size", type=int, default=512, help="PNG size in pixels (128..1024)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    if args.cmd in ("build", "measure", "preview"):
        from . import build
        return getattr(build, args.cmd)(args)
    return {"doctor": doctor, "fetch": fetch, "spec": spec}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
