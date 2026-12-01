"""gantrel-solid build and measure: one SolidCraft design into a job folder, checked for printing.

build runs the design headless into the job's build folder, in the layout Gantrel Studio follows, and runs
smoothstone's print checks (stone check) and the 220 mm plate check; measure gives a part's size and volume.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import stat
import subprocess
from pathlib import Path

from gantrel_printer.plan import mesh as meshes
from gantrel_printer.slicing import run_slicer

from .cli import CLI, Refused, emit, find

RUN_TIMEOUT = 120
CHECK_TIMEOUT = 120
PLATE_MM = 220.0
PARTS = ("part.step", "part.stl", "part.3mf")
OUT = "build"              # the job's output folder
PART = "part.stl"          # the mesh in it that print and molding checks read
STAMP = "design.json"      # the design build ran, as stamp() writes it
DESIGN = "design.json"     # the design build reads from the job folder when --design names no other
# Only commands that model the open design; SolidCraft's file, document, app and plugin commands are refused.
MODELING = ("sketch.", "solid.", "construct.", "face.", "surface.", "body.", "parameters.change", "material.",
            "appearance.", "plastic.")
REACHES_FILES = re.compile(r"insert|import|export|save|open|load")


def job_dir(arg: str) -> Path:
    """The job folder, inside the working folder, reached through no '..' and no symlink."""
    raw = Path(arg)
    if ".." in raw.parts:
        raise Refused(f"--job {arg} uses '..'; give a folder inside the working folder")
    cwd = Path.cwd().resolve()
    full = raw if raw.is_absolute() else cwd / raw
    logical = Path(os.environ.get("PWD") or cwd)
    if not full.is_relative_to(cwd) and logical.is_absolute() and full.is_relative_to(logical):
        try:
            if os.path.samefile(logical, cwd):
                full = cwd / full.relative_to(logical)
        except OSError:
            pass
    if not full.is_relative_to(cwd):
        raise Refused(f"--job {arg} is outside the working folder {cwd}")
    p = cwd
    for part in (*full.relative_to(cwd).parts, "build"):
        p = p / part
        if p.is_symlink():
            raise Refused(f"--job {arg} goes through the symlink {p}")
    return full


def read_design(path: Path) -> dict:
    try:
        data = json.loads(path.read_bytes())   # from bytes, as product export reads it, so both agree
    except (OSError, ValueError) as e:
        raise Refused(f"cannot read the design {path}: {e}") from None
    return parse_design(data)


def parse_design(data: object) -> dict:
    """The design as build runs it, from its parsed JSON: the commands, and the sources when they are a list."""
    cmds = data.get("commands") if isinstance(data, dict) else data
    if not isinstance(cmds, list) or not cmds:
        raise Refused('the design must be {"commands": [{"command": ..., "params": {...}}, ...]}')
    for i, c in enumerate(cmds):
        if not isinstance(c, dict) or not isinstance(c.get("command"), str) or not isinstance(c.get("params", {}), dict):
            raise Refused(f'commands[{i}] must be {{"command": "<id>", "params": {{...}}}}')
        cid = c["command"]
        if not cid.startswith(MODELING) or REACHES_FILES.search(cid):
            raise Refused(f"commands[{i}] {cid} reaches outside the design; build exports the files itself")
    sources = data.get("sources") if isinstance(data, dict) else None
    return {"sources": sources, "commands": cmds} if isinstance(sources, list) else {"commands": cmds}


def stamp(design: dict) -> str:
    """The text of the design build runs and leaves in its output folder: read_design's result, not the file."""
    return json.dumps(design, indent=1) + "\n"


def stone_checks(stl: Path) -> list[dict]:
    """smoothstone's print checks (watertight, one piece, flat base, walls, overhangs, size) on the STL."""
    stone = shutil.which("stone")
    if not stone:
        raise Refused("stone is not installed; the print checks are smoothstone's (see the README's plugin section)")
    try:
        code, out, err = run_slicer([stone, "check", str(stl)], CHECK_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Refused(f"stone check took longer than {CHECK_TIMEOUT} s") from None
    results, unread = [], []
    for line in out.splitlines():
        if m := re.match(r"PASS (\w+): (.*)", line):
            results.append({"name": m[1], "ok": True, "detail": m[2], "advice": ""})
        elif m := re.match(r"FIX: (\w+) (.*?); (.*)", line):
            results.append({"name": m[1], "ok": False, "detail": m[2], "advice": m[3]})
        elif line.startswith("FIX"):
            unread.append(line)
    failed = any(not r["ok"] for r in results)
    if code not in (0, 1) or not results or unread or failed != (code == 1):
        raise Refused(f"stone check failed: {(err or out).strip()[:300]}")
    return results


def plate_check(size: list[float]) -> dict:
    ok = size[0] <= PLATE_MM and size[1] <= PLATE_MM
    return {"name": "plate", "ok": ok, "detail": f"{size[0]:g} x {size[1]:g} mm on a {PLATE_MM:g} mm plate",
            "advice": "" if ok else f"make the part fit within {PLATE_MM:g} x {PLATE_MM:g} mm"}


def clear(out: Path) -> None:
    """Remove an earlier build's check.json first, then its design and parts, inside the checked build folder."""
    try:
        fd = os.open(out, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return
    try:
        for f in ("check.json", "design.json", *PARTS):
            try:
                os.unlink(f, dir_fd=fd)
            except FileNotFoundError:
                pass
    finally:
        os.close(fd)


def write_in(dir_fd: int, name: str, text: str) -> None:
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dir_fd)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)


def read_in(dir_fd: int, name: str, limit: int) -> tuple[bytes, os.stat_result]:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as fh:
        st = os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise OSError(f"{name} is not a file")
        if st.st_size > limit:
            raise meshes.MeshError(f"{name} is over Gantrel's {limit // (1024 * 1024)} MB limit")
        return fh.read(), st


def is_file_in(dir_fd: int, name: str) -> bool:
    try:
        return stat.S_ISREG(os.stat(name, dir_fd=dir_fd, follow_symlinks=False).st_mode)
    except FileNotFoundError:
        return False


def build(args) -> int:
    try:
        job = job_dir(args.job)
        out = job / OUT
        try:
            design = read_design(Path(args.design) if args.design else job / DESIGN)
        finally:
            clear(out)
        exe = find()
        if not exe:
            raise Refused(f"{CLI} is not installed; run gantrel-solid doctor")
        if not shutil.which("stone"):
            raise Refused("stone is not installed; the print checks are smoothstone's (see the README's plugin section)")
    except Refused as e:
        emit({"ok": False, "error": str(e)})
        return 2
    except OSError as e:
        emit({"ok": False, "files": [], "error": f"cannot use the job folder {args.job}: {e}"})
        return 1
    try:
        out.mkdir(parents=True, exist_ok=True)
        out_fd = os.open(out, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as e:
        emit({"ok": False, "files": [], "error": f"cannot use the job folder {args.job}: {e}"})
        return 1
    try:
        name = f".solid-{secrets.token_hex(6)}"
        os.mkdir(name, 0o700, dir_fd=out_fd)
        try:
            work_fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=out_fd)
            try:
                return _build(exe, design, out / name, work_fd, out, out_fd)
            finally:
                os.close(work_fd)
        finally:
            shutil.rmtree(name, dir_fd=out_fd, ignore_errors=True)
    except OSError as e:
        emit({"ok": False, "files": [], "error": f"could not write the parts into {out}: {e}"})
        return 1
    finally:
        os.close(out_fd)


def _build(exe: str, design: dict, work: Path, work_fd: int, out: Path, out_fd: int) -> int:
    write_in(work_fd, STAMP, stamp(design))
    argv = [exe, "run", str(work / "design.json"), "--quiet", "--results", "--json-out", str(work / "results.json")]
    for f in PARTS:
        argv += ["--out", str(work / f)]
    try:
        code, _, err = run_slicer(argv, RUN_TIMEOUT)
    except subprocess.TimeoutExpired:
        emit({"ok": False, "error": f"SolidCraft took longer than {RUN_TIMEOUT} s and was stopped", "files": []})
        return 1
    if code != 0:
        failed = {}
        try:
            failed = json.loads(read_in(work_fd, "results.json", 1 << 20)[0]).get("error") or {}
        except (OSError, ValueError, AttributeError, meshes.MeshError):
            pass
        if not isinstance(failed, dict):
            err = f"{failed} {err}"
            failed = {}
        if isinstance(failed.get("step"), int) and failed["step"] > 0:
            i = failed["step"] - 1
            emit({"ok": False, "index": i, "command": failed.get("command"), "files": [],
                  "error": f"commands[{i}] {failed.get('command')}: {failed.get('error')}"})
        else:
            emit({"ok": False, "files": [], "error": f"SolidCraft failed: {err.strip()[-300:]}"})
        return 1
    missing = [f for f in PARTS if not is_file_in(work_fd, f)]
    if missing:
        emit({"ok": False, "files": [], "error": f"SolidCraft wrote no {', '.join(missing)}"})
        return 1
    try:
        data, st = read_in(work_fd, "part.stl", meshes.MAX_BYTES)
        size = [round(float(v), 3) for v in meshes.read_stl(data).size]
        checks = stone_checks(work / "part.stl") + [plate_check(size)]
        seen = os.stat(work / "part.stl")
        if (seen.st_dev, seen.st_ino) != (st.st_dev, st.st_ino):
            raise Refused(f"the build folder {out} changed during the run; nothing was written")
    except (Refused, meshes.MeshError) as e:
        emit({"ok": False, "files": [], "error": str(e)})
        return 1
    ok = all(c["ok"] for c in checks)
    write_in(work_fd, "check.json", json.dumps({"results": checks, "size_mm": size, "passed": ok}, indent=1) + "\n")
    for f in ("design.json", *PARTS, "check.json"):
        os.replace(f, f, src_dir_fd=work_fd, dst_dir_fd=out_fd)
    fixes = [f"{c['name']}: {c['detail']}; {c['advice']}" for c in checks if not c["ok"]]
    emit({"ok": ok, "files": [str(out / f) for f in PARTS], "size_mm": size,
          "checks": {c["name"]: c["ok"] for c in checks}, "fixes": fixes})
    return 0 if ok else 1


def measure(args) -> int:
    f = Path(args.file)
    try:
        if f.suffix.lower() in (".step", ".stp"):
            exe = find()
            if not exe:
                raise Refused(f"{CLI} is not installed; run gantrel-solid doctor")
            p = subprocess.run([exe, "eval", str(f)], capture_output=True, text=True, timeout=RUN_TIMEOUT,
                               stdin=subprocess.DEVNULL)
            if p.returncode != 0:
                raise Refused(f"SolidCraft could not read {f}: {p.stderr.strip()[-300:]}")
            ev = json.loads(p.stdout)
            lo = [min(b["bbox"]["min"][k] for b in ev["bodies"]) for k in range(3)]
            hi = [max(b["bbox"]["max"][k] for b in ev["bodies"]) for k in range(3)]
            volume, bodies = float(ev["total"]["volume_mm3"]), int(ev["body_count"])
        else:
            m = meshes.load(f)
            lo, hi = (list(map(float, v)) for v in m.bbox)
            volume, bodies = abs(m.volume), None
    except (Refused, meshes.MeshError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
        emit({"ok": False, "error": str(e)})
        return 1
    emit({"ok": True, "file": str(f), "size_mm": [round(b - a, 3) for a, b in zip(lo, hi)],
          "min": [round(v, 3) for v in lo], "max": [round(v, 3) for v in hi],
          "volume_mm3": round(volume, 1), "bodies": bodies})
    return 0
