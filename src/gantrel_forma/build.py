"""gantrel-forma build, measure, and preview: millimeter Forma-Pipe designs into a checked job folder."""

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
from gantrel_solid import build as solid_build
from gantrel_solid.cli import Refused as SolidRefused

from . import units
from .cli import CLI, Refused, emit, find

RUN_TIMEOUT = 120
MAX_SCRIPT_BYTES = 1 * 1024 * 1024
PARTS = ("part.stl", "part.3mf", "part.step", "part.glb")
VISUALS = ("preview.png", "blueprint.svg")
OUT = "build"
DESIGN = "design.forma"
_FORBIDDEN_CALL = re.compile(r"\b(?:load|import)\s*\(", re.I)
_ASSIGN = re.compile(r"^\s*([A-Za-z_]\w*)\s*=(?!=)")


def _last_part(script: str, obs: dict) -> dict:
    parts = obs.get("parts") or {}
    for line in reversed(script.splitlines()):
        m = _ASSIGN.match(line)
        if m and m[1] in parts:
            return parts[m[1]]
    return list(parts.values())[-1] if parts else {}


def read_script(path: Path) -> str:
    """Read and validate a Forma-Pipe design script, refusing file-loading calls."""
    try:
        st = os.stat(path)
    except OSError as e:
        raise Refused(f"cannot read the design {path}: {e}") from None
    if not stat.S_ISREG(st.st_mode):
        raise Refused(f"the design {path} is not a regular file")
    if st.st_size > MAX_SCRIPT_BYTES:
        raise Refused(f"the design {path} exceeds {MAX_SCRIPT_BYTES} bytes")
    try:
        raw = path.read_bytes()
    except OSError as e:
        raise Refused(f"cannot read the design {path}: {e}") from None
    if b"\x00" in raw:
        raise Refused(f"the design {path} contains null bytes")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise Refused(f"the design {path} is not valid UTF-8: {e}") from None
    code_lines = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    joined = "\n".join(code_lines)
    if not joined.strip():
        raise Refused(f"the design {path} is empty")
    if _FORBIDDEN_CALL.search(joined):
        raise Refused("design scripts may not call load() or import(); build exports files itself")
    return text.rstrip() + "\n"


def clear(out: Path) -> None:
    if not out.is_dir():
        return
    fd = os.open(out, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for name in (DESIGN, *PARTS, *VISUALS, "check.json"):
            try:
                os.unlink(name, dir_fd=fd)
            except FileNotFoundError:
                pass
    finally:
        os.close(fd)


def _run_forma(cmd: list[str], extra: list[str], script_path: Path) -> tuple[int, str, str]:
    argv = [*cmd, *extra, str(script_path)]
    try:
        return run_slicer(argv, RUN_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Refused(f"Forma took longer than {RUN_TIMEOUT} s and was stopped") from None


def _parse_obs(out: str, err: str) -> dict:
    for line in reversed(out.strip().splitlines()):
        try:
            data = json.loads(line)
            if isinstance(data, dict):
                return data
        except ValueError:
            continue
    raise Refused(f"Forma failed: {(err or out).strip()[-300:]}")


def _write_bytes_in(dir_fd: int, name: str, data: bytes) -> None:
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600, dir_fd=dir_fd)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def build(args) -> int:
    try:
        job = solid_build.job_dir(args.job)
        out = job / OUT
        try:
            script = read_script(Path(args.design) if args.design else job / DESIGN)
        finally:
            clear(out)
        found = find()
        if not found:
            raise Refused(f"{CLI} is not installed; run gantrel-forma doctor")
        if not shutil.which("stone"):
            raise Refused("stone is not installed; the print checks are smoothstone's (see README)")
        size_px = max(128, min(1024, int(args.size)))
    except (Refused, SolidRefused) as e:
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
        name = f".forma-{secrets.token_hex(6)}"
        os.mkdir(name, 0o700, dir_fd=out_fd)
        try:
            work_fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=out_fd)
            try:
                return _build(found[0], script, out / name, work_fd, out, out_fd, size_px)
            finally:
                os.close(work_fd)
        finally:
            shutil.rmtree(name, dir_fd=out_fd, ignore_errors=True)
    except OSError as e:
        emit({"ok": False, "files": [], "error": f"could not write the parts into {out}: {e}"})
        return 1
    finally:
        os.close(out_fd)


def _build(cmd: list[str], script: str, work: Path, work_fd: int, out: Path, out_fd: int, size_px: int) -> int:
    solid_build.write_in(work_fd, DESIGN, script)
    script_path = work / DESIGN
    try:
        code, stdout, stderr = _run_forma(
            cmd,
            ["eval", "--strict", "--json", "--size", str(size_px),
             "--out", str(work / "part.stl"),
             "--render", str(work / "preview.png"),
             "--draw", str(work / "blueprint.svg")],
            script_path,
        )
        if code != 0:
            obs = _parse_obs(stdout, stderr) if stdout.strip() else {}
            msg = obs.get("error") or obs.get("text") or stderr.strip() or f"Forma exited {code}"
            raise Refused(str(msg)[-300:])
        obs = _parse_obs(stdout, stderr)
        for fmt in ("part.3mf", "part.step", "part.glb"):
            c2, _, e2 = _run_forma(cmd, ["eval", "--strict", "--out", str(work / fmt)], script_path)
            if c2 != 0:
                raise Refused(f"Forma failed exporting {fmt}: {e2.strip()[-200:]}")
    except Refused as e:
        emit({"ok": False, "files": [], "error": str(e)})
        return 1

    missing = [f for f in (*PARTS, *VISUALS) if not solid_build.is_file_in(work_fd, f)]
    if missing:
        emit({"ok": False, "files": [], "error": f"Forma wrote no {', '.join(missing)}"})
        return 1

    try:
        _write_bytes_in(work_fd, "part.3mf", units.normalize_3mf_mm(solid_build.read_in(work_fd, "part.3mf", meshes.MAX_BYTES)[0]))
        step_raw = solid_build.read_in(work_fd, "part.step", meshes.MAX_BYTES)[0].decode("utf-8")
        _write_bytes_in(work_fd, "part.step", units.normalize_step_mm(step_raw).encode("utf-8"))
        _write_bytes_in(work_fd, "part.glb", units.normalize_glb_mm(solid_build.read_in(work_fd, "part.glb", meshes.MAX_BYTES)[0]))
        svg_raw = solid_build.read_in(work_fd, "blueprint.svg", meshes.MAX_BYTES)[0].decode("utf-8")
        _write_bytes_in(work_fd, "blueprint.svg", units.normalize_svg_mm(svg_raw).encode("utf-8"))

        data, st = solid_build.read_in(work_fd, "part.stl", meshes.MAX_BYTES)
        mesh = meshes.read_stl(data)
        size = [round(float(v), 3) for v in mesh.size]
        checks = solid_build.stone_checks(work / "part.stl") + [solid_build.plate_check(size)]
        seen = os.stat(work / "part.stl")
        if (seen.st_dev, seen.st_ino) != (st.st_dev, st.st_ino):
            raise Refused(f"the build folder {out} changed during the run; nothing was written")
    except (Refused, SolidRefused, meshes.MeshError, ValueError, OSError) as e:
        emit({"ok": False, "files": [], "error": str(e)})
        return 1

    ok = all(c["ok"] for c in checks)
    solid_build.write_in(work_fd, "check.json", json.dumps({"results": checks, "size_mm": size, "passed": ok}, indent=1) + "\n")
    for f in (DESIGN, *PARTS, *VISUALS, "check.json"):
        os.replace(f, f, src_dir_fd=work_fd, dst_dir_fd=out_fd)
    last_meta = _last_part(script, obs)
    fixes = [f"{c['name']}: {c['detail']}; {c['advice']}" for c in checks if not c["ok"]]
    emit({
        "ok": ok,
        "files": [str(out / f) for f in PARTS],
        "preview": str(out / "preview.png"),
        "blueprint": str(out / "blueprint.svg"),
        "size_mm": size,
        "volume_mm3": round(abs(float(mesh.volume)), 1),
        "genus": last_meta.get("genus"),
        "watertight": last_meta.get("watertight"),
        "checks": {c["name"]: c["ok"] for c in checks},
        "fixes": fixes,
    })
    return 0 if ok else 1


def measure(args) -> int:
    f = Path(args.file)
    try:
        if f.suffix.lower() == ".forma":
            script = read_script(f)
            found = find()
            if not found:
                raise Refused(f"{CLI} is not installed; run gantrel-forma doctor")
            p = subprocess.run([*found[0], "eval", "--strict", "--json"], input=script, capture_output=True,
                               text=True, timeout=RUN_TIMEOUT)
            if p.returncode != 0:
                raise Refused(f"Forma could not evaluate {f}: {(p.stderr or p.stdout).strip()[-300:]}")
            obs = _parse_obs(p.stdout, p.stderr)
            meta = _last_part(script, obs)
            lo, hi = [float(v) for v in meta["bbox_min"]], [float(v) for v in meta["bbox_max"]]
            volume, genus = abs(float(meta["volume"])), int(meta["genus"])
        else:
            m = meshes.load(f)
            lo, hi = (list(map(float, v)) for v in m.bbox)
            volume, genus = abs(m.volume), None
    except (Refused, meshes.MeshError, OSError, ValueError, KeyError, IndexError, subprocess.TimeoutExpired) as e:
        emit({"ok": False, "error": str(e)})
        return 1
    emit({"ok": True, "file": str(f), "size_mm": [round(b - a, 3) for a, b in zip(lo, hi)],
          "min": [round(v, 3) for v in lo], "max": [round(v, 3) for v in hi],
          "volume_mm3": round(volume, 1), "genus": genus})
    return 0


def preview(args) -> int:
    src = Path(args.file)
    out_png = Path(args.out)
    out_svg = Path(args.draw) if args.draw else None
    try:
        found = find()
        if not found:
            raise Refused(f"{CLI} is not installed; run gantrel-forma doctor")
        cmd, runtime = found
        size_px = max(128, min(1024, int(args.size)))
        suffix = src.suffix.lower()
        if suffix == ".forma":
            script = read_script(src)
        elif suffix in (".stl", ".glb", ".obj"):
            if runtime != "native":
                raise Refused("previewing an existing mesh file needs the native forma binary (WASM has no file access)")
            real = src.resolve()
            if not real.is_file() or any(c in str(real) for c in ('"', "\n", "\r", "\x00")):
                raise Refused(f"cannot load mesh path: {src}")
            script = f'part = load("{real}")\n'
        else:
            raise Refused(f"unsupported preview input {suffix or src.name} (expected .forma, .stl, .glb, or .obj)")
        strict_flag = "--strict" if suffix == ".forma" else "--no-strict"
        argv = [*cmd, "eval", strict_flag, "--size", str(size_px), "--render", str(out_png)]
        if out_svg:
            argv += ["--draw", str(out_svg)]
        p = subprocess.run(argv, input=script, capture_output=True, text=True, timeout=RUN_TIMEOUT)
        if p.returncode != 0 or not out_png.is_file():
            raise Refused(f"Forma preview failed: {(p.stderr or p.stdout).strip()[-300:]}")
        if out_svg and out_svg.is_file():
            out_svg.write_text(units.normalize_svg_mm(out_svg.read_text("utf-8")), "utf-8")
    except (Refused, OSError, ValueError, subprocess.TimeoutExpired) as e:
        emit({"ok": False, "error": str(e)})
        return 1
    out = {"ok": True, "preview": str(out_png), "size": size_px}
    if out_svg:
        out["blueprint"] = str(out_svg)
    emit(out)
    return 0
