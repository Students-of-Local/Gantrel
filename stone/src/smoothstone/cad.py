"""stone export: the job's part as an editable solid in SolidCraft (open-source parametric CAD).

SolidCraft's headless CLI turns the checked STL into a solid body (mesh.convert), writes it as STEP
for any CAD program and saves a SolidCraft design (.sc). stone then reads the file back with
`solidcraft-cli eval` and says it is ready only when every body is closed and the volume matches the STL.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .job import read_json, write_json

RELEASES = "https://github.com/tangency-labs/solidcraft/releases"
FALLBACKS = ("/opt/SolidCraft/solidcraft-cli", "/Applications/SolidCraft.app/Contents/MacOS/solidcraft-cli")
TIMEOUT = 300  # seconds for one run or eval; a 2600-triangle hook takes about 2
MAX_DIFF = 0.5  # percent: a converted solid holds the STL's volume to 0.001%, so more is a lost or open face


def find_cli() -> str | None:
    """STONE_SOLIDCRAFT, then solidcraft-cli on PATH, then where the installers put it."""
    env = os.environ.get("STONE_SOLIDCRAFT")
    if env:
        return env if Path(env).is_file() else shutil.which(env)
    found = shutil.which("solidcraft-cli")
    if found:
        return found
    return next((p for p in FALLBACKS if Path(p).is_file()), None)


def parts(job) -> list[tuple[Path, str]]:
    """The job's built parts as (STL, name): a recipe build's part, or every part of a fitted model."""
    manifest = job.build_dir / "model" / "parts.json"
    plan = job.plan()
    if not plan and manifest.exists():
        try:
            data = read_json(manifest)
        except UnicodeDecodeError:
            raise Failed("unreadable parts.json, rebuild the fitted model") from None
        entries = data.get("parts") if isinstance(data, dict) else None
        if not isinstance(entries, list) or not entries:
            raise Failed("invalid parts.json, rebuild the fitted model")
        found, names = [], set()
        for i, entry in enumerate(entries, 1):
            path = entry.get("file") if isinstance(entry, dict) else None
            if not isinstance(path, str) or "\0" in path or Path(path).suffix.lower() != ".stl":
                raise Failed(f"missing STL file field for part {i}, rebuild the fitted model")
            f = Path(path)
            if not f.is_absolute():
                f = manifest.parent / f
            if not f.is_file():
                raise Failed(f"missing {f}, rebuild the fitted model")
            if f.stem.casefold() in names:
                raise Failed(f"duplicate CAD name {f.stem}, rebuild with distinct part names")
            names.add(f.stem.casefold())
            found.append((f, f.stem))
        model = read_json(job.root / "model" / "model.json")
        keys = ("name", "author", "license", "url", "source", "id")
        if (not isinstance(model, dict) or not model.get("stl") or data.get("model") != {k: model.get(k) for k in keys}
                or data.get("passed") is not True or job.status().get("passed") is not True):
            raise Failed("no checked parts for the current model, rebuild the model")
        return found
    stl = job.build_dir / "part.stl"
    if not stl.is_file():
        return []
    from .scad import matches_plan

    if not plan or not matches_plan(job, plan):
        raise Failed("no checked STL for the current plan, rebuild the part")
    return [(stl, plan["recipe"])]


class Failed(Exception):
    pass


def _call(cmd: list[str], log: Path) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        with log.open("a") as f:
            f.write(f"$ {' '.join(cmd)}\ntimed out after {TIMEOUT} s\n")
        raise Failed(f"SolidCraft timed out after {TIMEOUT} s") from None
    with log.open("a") as f:
        f.write(f"$ {' '.join(cmd)}\nexit {r.returncode}\n{r.stdout}{r.stderr}\n")
    if r.returncode != 0:
        first = next((ln.strip() for ln in (r.stderr or r.stdout).splitlines() if ln.strip()), f"exit {r.returncode}")
        raise Failed(f"SolidCraft failed: {first[:160]} (log: {log})")
    return r.stdout


def export_one(exe: str, job, stl: Path, name: str, fmt: str) -> dict:
    """Convert one STL; returns the files written and what eval read back. Raises Failed."""
    import trimesh

    try:
        volume = float(trimesh.load(stl, force="mesh").volume)
    except (ValueError, TypeError, IndexError, OSError, OverflowError) as e:
        raise Failed(f"cannot read STL {stl.name}: {e}") from e
    if not math.isfinite(volume) or volume <= 0:
        raise Failed(f"{stl.name} needs a finite positive volume")
    with tempfile.TemporaryDirectory(dir=job.root) as work:
        return _convert(exe, job, stl, name, fmt, Path(work), volume)


def _convert(exe, job, stl, name, fmt, work, volume):
    step, design = work / f"{name}.step", work / f"{name}.sc"
    cmds = [{"command": "file.insert_mesh", "params": {"path": str(stl.resolve())}},
            {"command": "mesh.convert", "params": {"body": stl.stem}}]
    if fmt in ("step", "both"):
        cmds.append({"command": "file.export_step", "params": {"path": str(step)}})
    writes = [f for f, on in ((step, fmt in ("step", "both")), (design, fmt in ("sc", "both"))) if on]
    script = job.build_dir / f"solidcraft_{name}.json"
    write_json(script, {"commands": cmds})
    log = job.build_dir / "solidcraft.log"
    run = [exe, "run", str(script), "--results"] + (["--save", str(design)] if fmt in ("sc", "both") else [])
    _call(run, log)
    missing = [f for f in writes if not f.is_file() or not f.stat().st_size]
    if missing:
        raise Failed(f"SolidCraft wrote no {missing[0].name} (log: {log})")
    stats = [_evaluate(exe, target, log, volume) for target in writes]
    kept = None
    original = job.root / design.name
    if design in writes and original.is_file():
        # Reserve the backup without ever overwriting an older edit.
        n = 0
        while True:
            kept = original.with_suffix(".sc.bak" + (f".{n}" if n else ""))
            try:
                with original.open("rb") as src, kept.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                break
            except FileExistsError:
                n += 1
    for target in writes:
        target.replace(job.root / target.name)
    return {"step": job.root / step.name if step in writes else None,
            "sc": original if design in writes else None, "kept": kept, **stats[0]}


def _evaluate(exe, target, log, source):
    try:
        ev = json.loads(_call([exe, "eval", str(target)], log))
        bodies, vol = ev["bodies"], float(ev["total"]["volume_mm3"])
        if not isinstance(bodies, list) or not bodies or not all(b.get("closed") is True for b in bodies):
            raise Failed(f"the solid in {target.name} is not closed, so CAD cannot use it as a body")
        faces = sum(int(b.get("faces") or 0) for b in bodies)
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        raise Failed(f"could not read SolidCraft's eval of {target.name} (log: {log})") from None
    if not math.isfinite(vol) or vol <= 0:
        raise Failed(f"{target.name} needs a finite positive volume")
    diff = abs(vol - source) / source * 100
    if diff > MAX_DIFF:
        raise Failed(f"{'STEP' if target.suffix == '.step' else 'design'} volume differs from the STL by {diff:.1f}%")
    return {"faces": faces, "volume": vol, "diff": diff}


def cmd(args, job, out):
    fmt = args.format
    try:
        found = parts(job)
    except Failed as e:
        out.fix(str(e))
        out.next = "stone build"
        out.result = "export failed"
        return out
    if not found:
        out.fix("build the part first")
        out.next = "stone build"
        return out
    exe = find_cli()
    if not exe:
        out.fix(f"SolidCraft is not installed (optional); get it at {RELEASES}")
        out.next = "stone status"
        return out
    job.build_dir.mkdir(parents=True, exist_ok=True)
    (job.build_dir / "solidcraft.log").write_text("")
    for stl, name in found:
        try:
            r = export_one(exe, job, stl, name, fmt)
        except (Failed, OSError) as e:
            out.fix(str(e))
            out.next = "stone status"
            out.result = "export failed"
            return out
        if r["step"]:
            out.add(f"STEP: {r['step']} ({r['faces']} faces, {r['volume']:.0f} mm3, within {r['diff']:.3f}% of the STL)")
        if r["sc"]:
            out.add(f"SolidCraft design: {r['sc']}" + ("" if r["step"] else
                                                       f" ({r['faces']} faces, within {r['diff']:.3f}% of the STL)"))
        if r["kept"]:
            out.add(f"The design that was there is kept as {r['kept']}")
    out.next = "none, the part is ready; the person opens the design in SolidCraft"
    out.result = f"exported {len(found)} part{'s' if len(found) > 1 else ''} for CAD"
    return out
