"""Run OpenSCAD: recipe + params -> STL, STL -> preview PNG."""

from __future__ import annotations

import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import config
from .recipes import Recipe, scad_literal
from .job import Job

BUILD_TIMEOUT = 300
SLICER_ERROR = "the mesh is not clean for a slicer"
SETUP_ERROR = "stone's own install is missing a Python package"
PREVIEW_TIMEOUT = 120


@dataclass
class ScadRun:
    ok: bool
    returncode: int | None
    log: str
    error: str = ""  # first meaningful error line
    timed_out: bool = False


def d_flags(recipe: Recipe, params: dict) -> list[str]:
    out = []
    for name, v in params.items():
        p = recipe.param(name)
        if p is None:
            continue
        out += ["-D", f"{name}={scad_literal(p, v)}"]
    return out


def _base_cmd(binary: str) -> list[str]:
    cmd = [binary]
    if config.openscad_has_manifold(binary):
        cmd.append("--backend=manifold")
    return cmd


_ERR_RE = re.compile(r"^\s*(ERROR|Error|error):?\s*(.*)$")


def first_error(log: str) -> str:
    lines = [ln.strip() for ln in log.splitlines() if ln.strip()]
    for ln in lines:
        if ln.startswith("ERROR:") or ln.startswith("ERROR "):
            return _shorten(ln)
    for ln in lines:
        if "Assertion" in ln and "failed" in ln:
            return _shorten(ln)
    for ln in lines:
        if _ERR_RE.match(ln) or "Parser error" in ln:
            return _shorten(ln)
    for ln in lines:
        low = ln.lower()
        if "top level object is empty" in low or "no top level geometry" in low:
            return _shorten(ln)
    return ""


def _shorten(line: str, n: int = 160) -> str:
    line = re.sub(r"in file [^,]*/", "in file ", line)
    if len(line) > n and "Assertion" in line and "failed:" in line:
        # Keep the recipe's repair instruction even when the expression fills the line.
        line = "ERROR: Assertion failed:" + line.split("failed:", 1)[1]
    return line if len(line) <= n else line[: n - 3] + "..."


def build_stl(binary: str, recipe: Recipe, params: dict, out_stl: Path, defines: dict[str, str] | None = None) -> ScadRun:
    """Build the recipe to <out_stl>.off (OpenSCAD's exact mesh) and <out_stl>: that mesh rebuilt as a
    float32 2-manifold (clean.for_slicer), the file that is checked and shipped. Written straight
    from the OFF, float32 rounding can merge distinct vertices and leave non-manifold edges that a
    slicer reports even though the float64 mesh was closed. `defines` (name -> OpenSCAD value) are
    passed with -D after the params: a job's own products reach the catalog tables this way."""
    # Only files produced by this invocation can establish build success.
    with tempfile.TemporaryDirectory(dir=out_stl.parent) as work:
        staged = Path(work).absolute() / "part.stl"
        result = _build_stl(binary, recipe, params, staged, defines)
        if result.ok:
            staged.with_suffix(".off").replace(out_stl.with_suffix(".off"))
            staged.replace(out_stl)
        return result


def _build_stl(binary: str, recipe: Recipe, params: dict, out_stl: Path, defines: dict[str, str] | None) -> ScadRun:
    out_off = out_stl.with_suffix(".off")
    extra = [a for k, v in (defines or {}).items() for a in ("-D", f"{k}={v}")]
    cmd = _base_cmd(binary) + ["-o", str(out_off)] + d_flags(recipe, params) + extra + [str(recipe.scad)]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=BUILD_TIMEOUT,
            env=config.openscad_env(),
            cwd=str(recipe.path),
        )
    except subprocess.TimeoutExpired as e:
        log = "$ " + " ".join(cmd) + "\n" + _txt(e.stdout) + _txt(e.stderr)
        return ScadRun(False, None, log, f"OpenSCAD ran over {BUILD_TIMEOUT} s", True)
    except OSError as e:
        return ScadRun(False, None, f"$ {' '.join(cmd)}\n{e}", f"cannot run OpenSCAD: {e}")
    log = "$ " + " ".join(cmd) + "\n" + (proc.stdout or "") + (proc.stderr or "")
    err = first_error(log)
    if proc.returncode == 0 and out_off.is_file() and out_off.stat().st_size > 0:
        try:
            from .check import load_off
            from .clean import for_slicer

            for_slicer(load_off(out_off)).export(str(out_stl))
        except ImportError as e:  # the computer's setup, not the part: no setting fixes it
            log += f"\nOFF to STL failed: {type(e).__name__}: {e}"
            out_stl.unlink(missing_ok=True)
            err = f"{SETUP_ERROR} ({e})"
        except ValueError as e:  # the mesh cannot be made clean for a slicer
            log += f"\nOFF to STL failed: {e}"
            out_stl.unlink(missing_ok=True)
            err = f"{SLICER_ERROR}: {e}"
        except Exception as e:  # a broken OFF means a broken build; report it, do not crash
            log += f"\nOFF to STL failed: {type(e).__name__}: {e}"
            out_stl.unlink(missing_ok=True)
    ok = proc.returncode == 0 and out_stl.is_file() and out_stl.stat().st_size > 0 and not (
        err.startswith("ERROR") or "Assertion" in err
    )
    if not ok and not err:
        err = f"OpenSCAD exit code {proc.returncode}, no STL written"
    return ScadRun(ok, proc.returncode, log, err)


def _txt(b) -> str:
    if b is None:
        return ""
    return b.decode(errors="replace") if isinstance(b, bytes) else b


def render_preview(binary: str, stl: Path, png: Path) -> ScadRun:
    view = png.with_suffix(".scad")
    view.write_text(f'color("#d9a066") import("{stl.resolve().as_posix()}");\n')
    cmd = _base_cmd(binary) + [
        "--render",
        "--imgsize=900,900",
        "--camera=0,0,0,55,0,25,0",
        "--viewall",
        "--autocenter",
        "--colorscheme=Tomorrow Night",
        "-o",
        str(png),
        str(view),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=PREVIEW_TIMEOUT, env=config.openscad_env()
        )
    except subprocess.TimeoutExpired:
        return ScadRun(False, None, "$ " + " ".join(cmd) + "\npreview timed out", "preview timed out", True)
    except OSError as e:
        return ScadRun(False, None, str(e), str(e))
    log = "$ " + " ".join(cmd) + "\n" + (proc.stdout or "") + (proc.stderr or "")
    ok = proc.returncode == 0 and png.is_file() and png.stat().st_size > 0
    return ScadRun(ok, proc.returncode, log, "" if ok else first_error(log) or "no image written")


def matches_plan(job, plan: dict) -> bool:
    """Require the checked build, its published copy and the current inputs to agree."""
    from .job import read_json
    from .recipes import load

    try:
        checked = read_json(job.build_dir / "check.json")
        if job.status().get("passed") is not True or not isinstance(checked, dict) or checked.get("passed") is not True:
            return False
        recipe = load(plan["recipe"])
        stamp = read_json(job.build_dir / "stamp.json")
        if recipe is None or not isinstance(stamp, dict):
            return False
        if stamp != build_stamp(job, recipe, plan["params"]):
            return False
        with (job.build_dir / "part.stl").open("rb") as part, (job.root / f"{recipe.name}.stl").open("rb") as final:
            while chunk := part.read(1024 * 1024):
                if chunk != final.read(len(chunk)):
                    return False
            return part.tell() > 0 and not final.read(1)
    except (ImportError, OSError, KeyError, AttributeError, TypeError, ValueError):
        return False


def measured_size(job: Job | None, r: Recipe) -> tuple[str, float, float] | None:
    """(param, value, measured mm): the size a measured object gives this picture recipe."""
    from . import measure as measuretool

    name = measuretool.SIZE_PARAMS.get(r.name)
    p = r.param(name) if name else None
    m = job.measured() if job and p is not None else None
    if m is None:
        return None
    mm = round(float(m["object"]["long_mm"]), 1)
    v = mm
    if p.min is not None:
        v = max(v, float(p.min))
    if p.max is not None:
        v = min(v, float(p.max))
    return p.name, v, mm


def build_params(job: Job | None, r: Recipe, given: dict) -> dict:
    """Defaults + plan, with the job image filled into unset image params and a measured size."""
    merged = r.merged(given)
    imgs = job.image_paths() if job else {}
    for p in r.params:
        if p.type == "image" and p.name not in given and p.image_kind in imgs:
            merged[p.name] = str(imgs[p.image_kind].resolve())
    ms = measured_size(job, r)
    if ms and ms[0] not in given:
        merged[ms[0]] = ms[1]
    return merged


def build_stamp(job, r: Recipe, given: dict) -> dict:
    """Fingerprint every input used to produce a recipe STL."""
    import hashlib
    from . import catalog, recipes

    def sig(path):
        p = Path(path)
        return hashlib.sha256(p.read_bytes()).hexdigest()[:16] if p.is_file() else None

    from .printable import VERSION

    params = build_params(job, r, given)
    files = {k: sig(v) for k, v in params.items() if v and r.param(k) and r.param(k).type == "image"}
    stamp = {"recipe": r.name, "params": params, "files": files, "source": sig(r.scad),
             "photos": [sig(p) for p in job.photos()], "print": VERSION}
    own = catalog.job_products(job.root)
    if own and recipes.catalog_param(r) is not None:
        stamp["products"] = {s: sig(job.root / "products" / f"{s}.json") for s in sorted(own)}
    return stamp
