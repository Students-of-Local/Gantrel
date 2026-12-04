"""gantrel-backplane: Backplane's headless hub and hardware workflow tools in Gantrel.

doctor finds backplane-hub and backplane (the guard CLI) and reports how to get the pinned release;
fetch downloads the pinned release only with --yes and only when its SHA256 matches both pin.py and
the release's SHA256SUMS. Nothing here runs install.sh, uses sudo, starts telemetry, or touches a printer.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import http.client
import json
import os
import platform
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from . import pin

HUB_CLI = "backplane-hub"
GUARD_CLI = "backplane"
VERSION_TIMEOUT = 30
NET_TIMEOUT = 120


class Refused(Exception):
    pass


def emit(data: dict) -> None:
    print(json.dumps(data), flush=True)


def target() -> tuple[str, str]:
    system = platform.system().lower()
    machine = platform.machine().lower()
    machine = {"amd64": "x86_64", "arm64": "aarch64"}.get(machine, machine)
    return system, machine


def data_dir() -> Path:
    return Path.home() / ".local" / "share" / "gantrel" / "backplane" / pin.VERSION


def bin_name(base: str) -> str:
    return f"{base}.exe" if target()[0] == "windows" else base


def version_of(exe: str) -> str | None:
    try:
        p = subprocess.run(
            [exe, "--version"],
            capture_output=True,
            text=True,
            timeout=VERSION_TIMEOUT,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.match(r"backplane-hub\s+v?(\S+)", p.stdout.strip())
    return m.group(1) if p.returncode == 0 and m else None


def find() -> str | None:
    """Locate backplane-hub: GANTREL_BACKPLANE, pinned PATH, Gantrel's managed dir, Backplane's own
    ~/.local/share/backplane/CURRENT, then PATH at any version."""
    env = os.environ.get("GANTREL_BACKPLANE")
    if env:
        return env if Path(env).is_file() else shutil.which(env)
    name = bin_name(HUB_CLI)
    found = shutil.which(HUB_CLI)
    own = data_dir() / name
    bp_current = Path.home() / ".local" / "share" / "backplane" / "CURRENT" / name
    if found and version_of(found) == pin.VERSION:
        return found
    if own.is_file():
        return str(own)
    if bp_current.is_file():
        return str(bp_current)
    return found


def find_guard() -> str | None:
    own = data_dir() / bin_name(GUARD_CLI)
    if own.is_file():
        return str(own)
    bp_guard = Path.home() / ".local" / "share" / "backplane" / bin_name(GUARD_CLI)
    if bp_guard.is_file():
        return str(bp_guard)
    return shutil.which(GUARD_CLI)


def install_steps() -> dict:
    t = target()
    if t not in pin.FILES:
        return {
            "url": f"{pin.RELEASE}/{pin.SUMS}",
            "sha256": None,
            "steps": [f"Backplane {pin.VERSION} has no build Gantrel knows for {t[0]} {t[1]}"],
        }
    name, sha = pin.FILES[t]
    url = f"{pin.RELEASE}/{name}"
    if t[0] in ("linux", "darwin"):
        steps = [
            "gantrel-backplane fetch --yes",
            f"or by hand: download {url}",
            f"check its SHA256 is {sha}",
            f"unpack {HUB_CLI} and {GUARD_CLI} from it into {data_dir()}",
        ]
    else:
        steps = [
            f"download {url}",
            f"check its SHA256 is {sha}",
            f"put {bin_name(HUB_CLI)} and {bin_name(GUARD_CLI)} in {data_dir()}, or set GANTREL_BACKPLANE",
        ]
    return {"url": url, "sha256": sha, "steps": steps}


def doctor(args) -> int:
    exe = find()
    version = version_of(exe) if exe else None
    guard = find_guard()
    kicad_cli = shutil.which("kicad-cli")
    out = {
        "ok": version is not None,
        "path": exe,
        "guard_path": guard,
        "version": version,
        "pinned": version == pin.VERSION,
        "kicad_cli": kicad_cli,
    }
    if version is None:
        out["install"] = install_steps()
    if args.json:
        emit(out)
    elif version:
        note = "" if out["pinned"] else f" (Gantrel is tested with {pin.VERSION})"
        print(f"{HUB_CLI} {version} at {exe}{note}")
        if kicad_cli:
            print(f"kicad-cli at {kicad_cli}")
    else:
        print(f"{HUB_CLI} not found" if not exe else f"{exe} did not answer --version")
        print("\n".join(out["install"]["steps"]))
    return 0 if out["ok"] else 1


def release_base() -> str:
    # Tests point this at a local stub on 127.0.0.1; the pinned SHA256 is checked whatever it serves.
    return os.environ.get("GANTREL_BACKPLANE_RELEASE", pin.RELEASE).rstrip("/")


def download(url: str, dest: Path) -> str:
    h = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=NET_TIMEOUT) as r, dest.open("wb") as f:
        while chunk := r.read(1 << 20):
            h.update(chunk)
            f.write(chunk)
    return h.hexdigest()


def release_sum(name: str) -> str | None:
    with urllib.request.urlopen(f"{release_base()}/{pin.SUMS}", timeout=NET_TIMEOUT) as r:
        text = r.read(1 << 20).decode("utf-8", "replace")
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            return parts[0].lower()
    return None


def _find_member(tf: tarfile.TarFile, binary: str) -> tarfile.TarInfo | None:
    for m in tf:
        if not m.isfile():
            continue
        cleaned = m.name.lstrip("./")
        if cleaned == binary or cleaned.endswith(f"/{binary}"):
            return m
    return None


def unpack_bins(tarball: Path, work: Path) -> tuple[Path, Path]:
    """Extract only backplane-hub and backplane from the verified tarball."""
    with tarfile.open(tarball, "r:gz") as tf:
        paths = []
        for binary in (HUB_CLI, GUARD_CLI):
            member = _find_member(tf, binary)
            if member is None:
                raise Refused(f"the release file has no {binary}")
            src = tf.extractfile(member)
            if src is None:
                raise Refused(f"could not read {binary} from release archive")
            dest = work / binary
            with dest.open("wb") as f:
                shutil.copyfileobj(src, f)
            dest.chmod(0o755)
            paths.append(dest)
    return paths[0], paths[1]


def fetch(args) -> int:
    t = target()
    if t[0] not in ("linux", "darwin") or t not in pin.FILES:
        emit({
            "ok": False,
            "error": f"fetch unpacks the Linux and macOS tarballs only; on {t[0]} install by hand",
            "install": install_steps(),
        })
        return 1
    name, sha = pin.FILES[t]
    if not args.yes:
        emit({
            "ok": False,
            "error": "nothing downloaded: run gantrel-backplane fetch --yes to download it",
            "url": f"{release_base()}/{name}",
            "sha256": sha,
        })
        return 2
    final = data_dir()
    made = [p for p in (final, *final.parents) if not p.exists()]
    work = None
    try:
        final.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=".fetch-", dir=final))
        listed = release_sum(name)
        if listed != sha:
            raise Refused(f"the release's {pin.SUMS} lists {listed} for {name}, not the pinned {sha}")
        got = download(f"{release_base()}/{name}", work / name)
        if got != sha:
            raise Refused(f"{name} has SHA256 {got}, not the pinned {sha}")
        hub_bin, guard_bin = unpack_bins(work / name, work)
        version = version_of(str(hub_bin))
        if version != pin.VERSION:
            raise Refused(f"the unpacked {HUB_CLI} reports version {version}, not {pin.VERSION}")
        os.replace(guard_bin, final / GUARD_CLI)
        os.replace(hub_bin, final / HUB_CLI)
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
    emit({
        "ok": True,
        "path": str(final / HUB_CLI),
        "guard_path": str(final / GUARD_CLI),
        "version": pin.VERSION,
        "sha256": sha,
    })
    return 0


def _safe_out(raw: str) -> tuple[Path, Path]:
    """Validate that raw stays strictly inside cwd with no '..' and no symlink along any segment."""
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        raise Refused("output path is empty or invalid")
    p = Path(raw)
    if ".." in p.parts:
        raise Refused(f"output path {raw!r} uses '..'")
    cwd = Path.cwd().resolve()
    full = p if p.is_absolute() else (cwd / p)
    logical = Path(os.environ.get("PWD") or cwd)
    if not full.is_relative_to(cwd) and logical.is_absolute() and full.is_relative_to(logical):
        try:
            if os.path.samefile(logical, cwd):
                full = cwd / full.relative_to(logical)
        except OSError:
            pass
    if not full.is_relative_to(cwd):
        raise Refused(f"output path {raw!r} is outside the working folder")
    rel = full.relative_to(cwd)
    if not rel.parts:
        raise Refused(f"output path {raw!r} must name a file inside the working folder")
    cur = cwd
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise Refused(f"output path {raw!r} goes through or targets a symlink: {cur}")
    if full.exists() and full.is_dir():
        raise Refused(f"output path {raw!r} is a directory")
    return cwd, rel


def _write_safe_json(raw: str, payload: dict) -> Path:
    """Atomically write JSON inside cwd using O_NOFOLLOW directory-FD traversal."""
    cwd, rel = _safe_out(raw)
    data = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    o_dir = getattr(os, "O_DIRECTORY", 0)
    o_nofollow = getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(cwd, os.O_RDONLY | o_dir)
    try:
        for part in rel.parts[:-1]:
            try:
                os.mkdir(part, 0o755, dir_fd=fd)
            except FileExistsError:
                pass
            try:
                next_fd = os.open(part, os.O_RDONLY | o_dir | o_nofollow, dir_fd=fd)
            except OSError as e:
                if e.errno in (errno.ELOOP, errno.ENOTDIR):
                    raise Refused(f"output path {raw!r} goes through a symlink or non-directory") from None
                raise
            os.close(fd)
            fd = next_fd

        leaf = rel.parts[-1]
        try:
            st = os.lstat(leaf, dir_fd=fd)
        except FileNotFoundError:
            st = None
        if st is not None:
            if stat.S_ISLNK(st.st_mode):
                raise Refused(f"output path {raw!r} targets a symlink")
            if stat.S_ISDIR(st.st_mode):
                raise Refused(f"output path {raw!r} is a directory")

        tmp = f".gantrel-tmp-{secrets.token_hex(6)}"
        wfd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | o_nofollow, 0o644, dir_fd=fd)
        try:
            with os.fdopen(wfd, "wb") as fh:
                fh.write(data)
            os.replace(tmp, leaf, src_dir_fd=fd, dst_dir_fd=fd)
        except Exception:
            try:
                os.unlink(tmp, dir_fd=fd)
            except OSError:
                pass
            raise
    finally:
        os.close(fd)
    return cwd / rel


def cmd_inspect(args) -> int:
    from . import project

    try:
        res = project.inspect_project(Path(args.path))
    except (FileNotFoundError, ValueError, OSError) as e:
        emit({"ok": False, "error": str(e)})
        return 1
    emit(res)
    return 0


def cmd_fab_check(args) -> int:
    from . import project

    target_path = Path(args.path)
    if target_path.is_file():
        res = project.check_fab_file(target_path)
        emit(res)
        return 0 if res["ok"] else 1
    if not target_path.is_dir():
        emit({"ok": False, "error": f"path not found: {args.path}"})
        return 1
    fabs = project.files_under(target_path, "*.fab.json")
    if not fabs:
        emit({"ok": False, "error": f"no *.fab.json files found under {target_path}"})
        return 1
    results = [project.check_fab_file(f, target_path) for f in fabs]
    ok = all(r["ok"] for r in results)
    emit({"ok": ok, "checks": results})
    return 0 if ok else 1


def cmd_enclosure(args) -> int:
    from . import project

    src = Path(args.path)
    if src.is_dir():
        pcbs = project.files_under(src, "*.kicad_pcb")
        if not pcbs:
            emit({"ok": False, "error": f"no .kicad_pcb file found under {src}"})
            return 1
        pcb_path = pcbs[0]
    elif src.is_file():
        pcb_path = src
    else:
        emit({"ok": False, "error": f"path not found: {args.path}"})
        return 1

    try:
        built = project.build_enclosure_design(
            pcb_path,
            clearance_mm=args.clearance,
            wall_mm=args.wall,
            height_mm=args.height,
            boss_height_mm=args.boss_height,
        )
        if args.out:
            out_path = _write_safe_json(args.out, built["design"])
            built["summary"]["design_path"] = str(out_path)
    except Refused as e:
        emit({"ok": False, "error": str(e)})
        return 2
    except (ValueError, OSError) as e:
        emit({"ok": False, "error": str(e)})
        return 1
    emit(built["summary"])
    return 0


def make_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gantrel-backplane",
        description="Backplane hardware workspace integration for Gantrel.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("doctor", help=f"find {HUB_CLI} and report how to get Backplane {pin.VERSION}")
    d.add_argument("--json", action="store_true")
    f = sub.add_parser("fetch", help=f"download Backplane {pin.VERSION} binaries into {data_dir()}")
    f.add_argument("--yes", action="store_true", help="confirm the download")
    ins = sub.add_parser("inspect", help="inspect KiCad PCBs, .fab.json specs, RTL, and firmware in a project")
    ins.add_argument("path", help="hardware project folder")
    fc = sub.add_parser("fab-check", help="validate Backplane .fab.json manufacturing specs (read-only)")
    fc.add_argument("path", help="a .fab.json file or project folder")
    enc = sub.add_parser("enclosure", help="generate a SolidCraft enclosure design.json from a .kicad_pcb")
    enc.add_argument("path", help="a .kicad_pcb file or project folder")
    enc.add_argument("--clearance", type=float, default=0.5, help="board clearance per side in mm (default 0.5)")
    enc.add_argument("--wall", type=float, default=2.4, help="enclosure wall thickness in mm (default 2.4)")
    enc.add_argument("--height", type=float, default=14.0, help="outer enclosure height in mm (default 14.0)")
    enc.add_argument("--boss-height", type=float, default=3.0, help="mounting standoff height in mm (default 3.0)")
    enc.add_argument("--out", default="solid-job/design.json", help="output design JSON inside working folder")
    return p


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    return {
        "doctor": doctor,
        "fetch": fetch,
        "inspect": cmd_inspect,
        "fab-check": cmd_fab_check,
        "enclosure": cmd_enclosure,
    }[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
