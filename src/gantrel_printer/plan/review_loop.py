"""Recheck one candidate against fixed, quoted source measurements after each revision."""

import argparse
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import tempfile

if not __package__:  # the absolute resume command also works in a source checkout
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gantrel_printer.plan import cad_verify, mesh, pcb_verify

FAB = {"min_trace_mm", "min_space_mm", "min_drill_mm", "min_annular_ring_mm", "min_edge_mm"}
BOARD = {"trace_mm", "space_mm", "via_drill_mm", "via_pad_mm", "copper_to_edge_mm"}
CAD = ("x_mm", "y_mm", "z_mm", "tolerance_mm")
MAX_TEXT_BYTES = 1024 * 1024


def read_regular(path: Path, max_bytes: int, *, follow_symlinks: bool = True) -> bytes:
    """Read a regular file without blocking on FIFOs/devices or exceeding max_bytes."""
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
    if not follow_symlinks:
        flags |= getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"not a regular file: {path.name}")
        if st.st_size > max_bytes:
            raise ValueError(f"file exceeds size limit: {path.name}")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, min(65536, max_bytes + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"file exceeds size limit: {path.name}")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def atomic_write(dest: Path, data: bytes) -> None:
    tmp_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
            tmp_name = f.name
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        Path(tmp_name).replace(dest)
        tmp_name = None
    finally:
        if tmp_name is not None:
            Path(tmp_name).unlink(missing_ok=True)


def _safe_reference(spec_path: Path, rel_ref: object) -> Path:
    if not isinstance(rel_ref, str) or not rel_ref or "\x00" in rel_ref:
        raise ValueError("reference must be a relative file path string")
    rel = Path(rel_ref)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("reference must stay relative to the spec directory")
    base = spec_path.parent.resolve(strict=True)
    cur = base
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError("reference must not traverse symlinks")
    resolved = cur.resolve(strict=True)
    if not resolved.is_relative_to(base):
        raise ValueError("reference must stay inside the spec directory")
    return resolved


def _parse_quote(name: str, quote: object, lines: set[str]) -> float:
    if not isinstance(quote, str) or quote not in lines:
        raise ValueError(f"{name}: copy one exact excerpt containing one measurement in mm")
    if re.search(r"\bmm\s*[/^²³\u00b2\u00b3]", quote):
        raise ValueError(f"{name}: compound unit in quote is not a linear mm limit")
    if re.search(r"[0-9]\s*(?:[/x×±\-–—]|to\b)\s*[0-9]", quote, re.I):
        raise ValueError(f"{name}: ambiguous range, fraction or paired measurement in quote")
    matches = re.findall(r"(?<![\w.,/+\-\u2212\u2013\u2014±])(±\s*)?([0-9]+(?:\.[0-9]+)?)\s*mm\b(?![/^²³\u00b2\u00b3])", quote)
    if len(matches) != 1:
        raise ValueError(f"{name}: copy one exact excerpt containing one measurement in mm")
    pm, num = matches[0]
    if pm and name != "tolerance_mm":
        raise ValueError(f"{name}: ± tolerance notation is only allowed for tolerance_mm")
    value = quantity(num)
    if value <= 0:
        raise ValueError(f"{name}: expected positive finite mm")
    return value


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("repeated input field")
    return result


def digest(data):
    return hashlib.sha256(data).hexdigest()


def quantity(text):
    value = float(text)
    if not math.isfinite(value) or Decimal(text) != Decimal(str(value)):
        raise ValueError("measurement cannot be represented without rounding")
    return value


def requirements(path, expected=None):
    raw = read_regular(path, MAX_TEXT_BYTES)
    spec = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(spec, dict):
        raise ValueError("spec must be a JSON object")
    mode = "fab" if "fab" in spec else "cad"
    if set(spec) != {"reference", mode}:
        raise ValueError("supply a reference and either fab or cad quotes")
    reference = _safe_reference(path, spec["reference"])
    source = read_regular(reference, MAX_TEXT_BYTES, follow_symlinks=False)
    lock = {"spec_sha256": digest(raw), "reference": str(reference), "source_sha256": digest(source)}
    if expected is not None and lock != expected:
        raise ValueError("source changed: reconcile the revision, then start a new job")
    lines = set(source.decode().splitlines())
    quotes = spec[mode]
    required = FAB if mode == "fab" else set(CAD)
    if not isinstance(quotes, dict) or set(quotes) != required:
        raise ValueError("quote each field: " + ", ".join(sorted(required)))
    limits = {name: _parse_quote(name, quote, lines) for name, quote in quotes.items()}
    return mode, quotes, limits, lock


def measure(mode, limits, raw):
    if mode == "fab":
        board = json.loads(raw, object_pairs_hook=unique, parse_float=quantity)
        if not isinstance(board, dict) or set(board) != BOARD:
            raise ValueError("supply only measured values: " + ", ".join(sorted(BOARD)))
        report = pcb_verify.check_pcb_fab_dfm(**board, **limits)
        return board, report["errors"]
    model = mesh.read_stl(raw)
    mesh.fits_planner(model)
    facts = cad_verify.analyze_mesh(model.tris)
    errors = list(model.warnings)
    if facts["bodies"] != 1 or not facts["is_manifold"] or facts["signed_volume"] <= 0:
        errors.append("export one closed solid with outward faces")
    if abs(facts["min_z"]) > 0.05 or not facts["first_layer_area_mm2"]:
        errors.append("place a flat face on the bed at Z=0")
    for axis, actual in zip(CAD[:3], model.size):
        if abs(actual - limits[axis]) > limits["tolerance_mm"]:
            errors.append(f"{axis}: measured {actual:g} mm, need {limits[axis]} ± {limits['tolerance_mm']} mm")
    return model.size.tolist(), errors


def review(job, source, candidate):
    state = job / "review.json"
    starting = source is not None or candidate is not None
    if starting:
        if source is None or candidate is None:
            raise ValueError("start with both --source and --candidate")
        if job.exists():
            raise FileExistsError(f"job already exists: {job}")
        mode, quotes, limits, lock = requirements(source)
        record = dict(source=str(source), candidate=str(candidate), lock=lock, attempt=0)
    else:
        record = json.loads(read_regular(state, MAX_TEXT_BYTES), object_pairs_hook=unique)
        if not isinstance(record, dict):
            raise ValueError("review state must be a JSON object")
        source, candidate = Path(record["source"]), Path(record["candidate"])
        mode, quotes, limits, lock = requirements(source, record["lock"])
    raw = read_regular(candidate, mesh.MAX_BYTES)
    measured, errors = measure(mode, limits, raw)
    if starting:
        job.mkdir()
    key = digest(raw)
    repeated = record.get("sha256") == key
    previous = record.get("best_sha256")
    suffix = ".stl" if mode == "cad" else ".json"
    if previous:
        if not re.fullmatch("[0-9a-f]{64}", previous):
            raise ValueError("invalid saved candidate digest")
        saved = read_regular(job / (previous + suffix), mesh.MAX_BYTES, follow_symlinks=False)
        if digest(saved) != previous:
            raise ValueError("saved candidate changed: recover it from the original design")
        _, old_errors = measure(mode, limits, saved) if key != previous else (measured, errors)
    if not previous or len(errors) < len(old_errors):
        previous = key
        old_errors = errors
        path = job / (key + suffix)
        if path.exists():
            if digest(read_regular(path, mesh.MAX_BYTES, follow_symlinks=False)) != key:
                raise ValueError("saved candidate changed")
        else:
            atomic_write(path, raw)
    record.update(attempt=record["attempt"] + 1, best_sha256=previous, sha256=key,
                  verdict="FAIL" if errors else "PASS", measured=measured, errors=errors)
    atomic_write(state, json.dumps(record, allow_nan=False).encode())
    stone = candidate.parent.parent
    if mode == "cad" and candidate == stone / "build" / "part.stl" and (stone / "status.json").is_file():
        record["stone_status"] = shlex.join(["stone", "--job", str(stone), "status"])
        record["stone_check"] = shlex.join(["stone", "--job", str(stone), "check"])
    instruction = "Review remaining release gates"
    if errors:
        instruction = ("Unchanged candidate. Check a second source and try a different design" if repeated else
                       "Revise the candidate against the first error and recheck")
    for key in ("source", "lock", "best_sha256", "sha256"):
        del record[key]
    return dict(record, quotes=quotes, reference=lock["reference"], best=str(job / (previous + suffix)),
                best_errors=old_errors, resume=shlex.join([sys.executable, str(Path(__file__).resolve()), str(job)]),
                next=instruction)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--candidate", type=Path)
    args = parser.parse_args()
    try:
        result = review(args.job.resolve(), args.source and args.source.resolve(),
                        args.candidate and args.candidate.resolve())
        print(json.dumps(result, allow_nan=False))
        return int(bool(result["errors"]))
    except (OSError, KeyError, ValueError, TypeError, ArithmeticError, mesh.MeshError) as exc:
        print(json.dumps({"verdict": "BLOCKED", "errors": [str(exc)]}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
