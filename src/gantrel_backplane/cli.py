"""gantrel-backplane: Backplane's headless hub and hardware workflow tools in Gantrel.

doctor finds backplane-hub and backplane (the guard CLI) and reports how to get the pinned release;
fetch downloads the pinned release only with --yes and only when its SHA256 matches both pin.py and
the release's SHA256SUMS; gate verifies a Backplane/KiCad hardware checkpoint JSON report before
Gerber/STEP release. Nothing here runs install.sh, uses sudo, starts telemetry, or touches a printer.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import math
import os
import platform
import re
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


MAX_GATE_BYTES = 1 << 20
STAGE_ORDER = (
    "schematic",
    "erc",
    "placement",
    "copper_zones",
    "routing",
    "drc",
    "enclosure_3d",
)


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"non-standard JSON constant not allowed: {token}")


def _read_regular_json(path: Path) -> dict:
    try:
        if path.is_symlink():
            raise Refused(f"checkpoint path must not be a symlink: {path}")
    except OSError as exc:
        raise Refused(f"cannot inspect checkpoint path {path}: {exc}") from exc
    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_NOFOLLOW", 0)
    )
    fd = -1
    try:
        try:
            fd = os.open(str(path), flags)
        except OSError as exc:
            raise Refused(f"cannot open checkpoint file {path}: {exc}") from exc
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise Refused(f"checkpoint path must be a regular file: {path}")
            if st.st_size > MAX_GATE_BYTES:
                raise Refused(f"checkpoint file exceeds {MAX_GATE_BYTES} bytes: {path}")
            with os.fdopen(fd, "rb") as fh:
                fd = -1
                raw = fh.read(MAX_GATE_BYTES + 1)
        except OSError as exc:
            raise Refused(f"cannot read checkpoint file {path}: {exc}") from exc
    finally:
        if fd >= 0:
            os.close(fd)
    if len(raw) > MAX_GATE_BYTES:
        raise Refused(f"checkpoint file exceeds {MAX_GATE_BYTES} bytes: {path}")
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=_reject_json_constant)
    except (UnicodeDecodeError, ValueError) as exc:
        raise Refused(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise Refused("checkpoint JSON root must be an object")
    return data


def _nonneg_int(data: dict, key: str, failures: list[str]) -> int | None:
    if key not in data:
        failures.append(f"missing required integer field '{key}'")
        return None
    val = data[key]
    if isinstance(val, bool) or not isinstance(val, int) or val < 0:
        failures.append(f"'{key}' must be a non-negative integer")
        return None
    return val


def _finite_num(data: dict, key: str, failures: list[str], label: str | None = None) -> float | None:
    if key not in data:
        return None
    name = label or key
    val = data[key]
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        failures.append(f"'{name}' must be a finite number")
        return None
    try:
        fval = float(val)
    except OverflowError:
        failures.append(f"'{name}' must be a finite number")
        return None
    if not math.isfinite(fval):
        failures.append(f"'{name}' must be a finite number")
        return None
    return fval


def evaluate_gate(data: dict) -> dict:
    """Audit a Backplane/KiCad hardware checkpoint report before fabrication handoff."""
    failures: list[str] = []
    checks: dict[str, dict] = {}

    erc = _nonneg_int(data, "erc_errors", failures)
    if erc is not None:
        checks["erc"] = {"errors": erc, "ok": erc == 0}
        if erc != 0:
            failures.append(f"ERC must be 0 before layout/release (got {erc})")

    drc = _nonneg_int(data, "drc_errors", failures)
    if drc is not None:
        checks["drc"] = {"errors": drc, "ok": drc == 0}
        if drc != 0:
            failures.append(f"DRC must be 0 before Gerber export (got {drc})")

    open_links = _nonneg_int(data, "open_links", failures)
    if open_links is not None:
        checks["open_links"] = {"count": open_links, "ok": open_links == 0}
        if open_links != 0:
            failures.append(f"unrouted open links / ratsnest nets must be 0 (got {open_links})")

    zones = data.get("copper_zones_filled")
    if not isinstance(zones, bool):
        failures.append("'copper_zones_filled' must be a boolean")
    else:
        checks["copper_zones"] = {"filled": zones, "ok": zones}
        if not zones:
            failures.append("copper pours / GND zones must be refilled before final DRC")

    # Optional mechanical clearance check against SolidCraft / STEP enclosure
    has_min_clr = "min_clearance_mm" in data
    clearance = _finite_num(data, "enclosure_clearance_mm", failures)
    min_clearance = _finite_num(data, "min_clearance_mm", failures)
    min_clr_valid = True
    if has_min_clr and (min_clearance is None or min_clearance < 0):
        min_clr_valid = False
        if min_clearance is not None and min_clearance < 0:
            failures.append("'min_clearance_mm' must be >= 0")
    if clearance is not None and min_clr_valid:
        req = 0.5 if min_clearance is None else min_clearance
        ok_clr = clearance >= req
        checks["enclosure_3d"] = {
            "clearance_mm": clearance,
            "min_clearance_mm": req,
            "ok": ok_clr,
        }
        if not ok_clr:
            failures.append(
                f"3D enclosure clearance {clearance:.3f} mm is below required {req:.3f} mm"
            )

    # Optional .fab.json shop minimums check (standard 2/4-layer defaults: 0.127 mm trace/space, 0.30 mm drill/edge)
    if "fab" in data:
        fab = data["fab"]
        if not isinstance(fab, dict):
            failures.append("'fab' must be an object when present")
        else:
            fab_limits = (
                ("trace_mm", 0.127),
                ("space_mm", 0.127),
                ("via_drill_mm", 0.30),
                ("copper_to_edge_mm", 0.30),
            )
            fab_ok = True
            fab_out: dict[str, float] = {}
            for key, floor in fab_limits:
                val = _finite_num(fab, key, failures, label=f"fab.{key}")
                if val is None:
                    if key not in fab:
                        failures.append(f"fab.{key} is required when 'fab' is provided")
                    fab_ok = False
                    continue
                fab_out[key] = val
                if val < floor:
                    fab_ok = False
                    failures.append(f"fab.{key} ({val} mm) is below standard minimum {floor} mm")
            checks["fab"] = {"values": fab_out, "ok": fab_ok}

    return {
        "ok": len(failures) == 0,
        "verdict": "PASS" if len(failures) == 0 else "FAIL",
        "stages": list(STAGE_ORDER),
        "checks": checks,
        "failures": failures,
    }


def gate(args) -> int:
    try:
        data = _read_regular_json(Path(args.checkpoint))
    except Refused as exc:
        emit({"ok": False, "verdict": "FAIL", "error": str(exc)})
        return 1
    result = evaluate_gate(data)
    emit(result)
    return 0 if result["ok"] else 1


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
    g = sub.add_parser("gate", help="verify a Backplane/KiCad hardware checkpoint JSON before Gerber/STEP release")
    g.add_argument("checkpoint", help="path to hardware checkpoint JSON report")
    return p


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    return {"doctor": doctor, "fetch": fetch, "gate": gate}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
