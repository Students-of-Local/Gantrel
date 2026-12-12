"""Recheck one candidate against fixed, quoted source measurements after each revision."""

import argparse
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import re
import shlex
import sys
import tempfile

if not __package__:  # the absolute resume command also works in a source checkout
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gantrel_printer.plan import cad_verify, mesh, pcb_verify

FAB = {"min_trace_mm", "min_space_mm", "min_drill_mm", "min_annular_ring_mm", "min_edge_mm"}
BOARD = {"trace_mm", "space_mm", "via_drill_mm", "via_pad_mm", "copper_to_edge_mm"}
CAD = ("x_mm", "y_mm", "z_mm", "tolerance_mm")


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
    raw = path.read_bytes()
    spec = json.loads(raw, object_pairs_hook=unique)
    mode = "fab" if "fab" in spec else "cad"
    if set(spec) != {"reference", mode}:
        raise ValueError("supply a reference and either fab or cad quotes")
    reference = (path.parent / spec["reference"]).resolve()
    source = reference.read_bytes()
    lock = {"spec_sha256": digest(raw), "reference": str(reference), "source_sha256": digest(source)}
    if expected is not None and lock != expected:
        raise ValueError("source changed: reconcile the revision, then start a new job")
    lines = set(source.decode().splitlines())
    quotes = spec[mode]
    required = FAB if mode == "fab" else set(CAD)
    if not isinstance(quotes, dict) or set(quotes) != required:
        raise ValueError("quote each field: " + ", ".join(sorted(required)))
    limits = {}
    for name, quote in quotes.items():
        matches = re.findall(r"(?<![\w.,+\-−])([0-9]+(?:\.[0-9]+)?)\s*mm\b", quote)
        if quote not in lines or len(matches) != 1:
            raise ValueError(f"{name}: copy one exact excerpt containing one measurement in mm")
        value = quantity(matches[0])
        if value <= 0:
            raise ValueError(f"{name}: expected positive finite mm")
        limits[name] = value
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
    if source is not None or candidate is not None:
        if source is None or candidate is None:
            raise ValueError("start with both --source and --candidate")
        mode, quotes, limits, lock = requirements(source)
        job.mkdir()
        record = dict(source=str(source), candidate=str(candidate), lock=lock, attempt=0)
        state.write_text(json.dumps(record))
    else:
        record = json.loads(state.read_bytes(), object_pairs_hook=unique)
        source, candidate = Path(record["source"]), Path(record["candidate"])
        mode, quotes, limits, lock = requirements(source, record["lock"])
    if candidate.stat().st_size > mesh.MAX_BYTES:
        raise ValueError("candidate exceeds the mesh size limit")
    raw = candidate.read_bytes()
    measured, errors = measure(mode, limits, raw)
    key = digest(raw)
    repeated = record.get("sha256") == key
    previous = record.get("best_sha256")
    suffix = ".stl" if mode == "cad" else ".json"
    if previous:
        if not re.fullmatch("[0-9a-f]{64}", previous):
            raise ValueError("invalid saved candidate digest")
        saved = (job / (previous + suffix)).read_bytes()
        if digest(saved) != previous:
            raise ValueError("saved candidate changed: recover it from the original design")
        _, old_errors = measure(mode, limits, saved) if key != previous else (measured, errors)
    if not previous or len(errors) < len(old_errors):
        previous = key
        old_errors = errors
        path = job / (key + suffix)
        if path.exists():
            if digest(path.read_bytes()) != key:
                raise ValueError("saved candidate changed")
        else:
            with path.open("xb") as f:
                f.write(raw)
    record.update(attempt=record["attempt"] + 1, best_sha256=previous, sha256=key,
                  verdict="FAIL" if errors else "PASS", measured=measured, errors=errors)
    with tempfile.NamedTemporaryFile(dir=job, delete=False) as f:
        f.write(json.dumps(record, allow_nan=False).encode())
    Path(f.name).replace(state)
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
