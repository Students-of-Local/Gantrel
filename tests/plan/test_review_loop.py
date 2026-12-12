"""Each call starts without the preceding conversation or working directory."""

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

import shapes
from gantrel_printer.plan import mesh


def run(job, code, *args):
    cwd = job.parent / "unrelated"
    cwd.mkdir(exist_ok=True)
    cmd = [sys.executable, "-m", "gantrel_printer.plan.review_loop", str(job), *args]
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"))
    result = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    assert result.returncode == code, result
    return json.loads(result.stdout)


def start(job, mode, quotes, candidate, code=1):
    reference = job.parent / "supplier.txt"
    reference.write_text("Drawing A\n" + "\n".join(quotes.values()))
    spec = job.parent / "spec.json"
    spec.write_text(json.dumps({"reference": reference.name, mode: quotes}))
    return run(job, code, "--source", spec, "--candidate", candidate)


def test_board_research_resume_and_source_lock(tmp_path):
    job, board = tmp_path / "my job", tmp_path / "board.json"
    quotes = dict(min_trace_mm="Width 0.2 mm", min_space_mm="Spacing 0.15 mm", min_drill_mm="Drill 0.3 mm",
                  min_annular_ring_mm="Ring 0.15 mm", min_edge_mm="Edge 0.4 mm")
    values = dict(trace_mm=0.19, space_mm=0.15, via_drill_mm=0.3, via_pad_mm=0.6, copper_to_edge_mm=0.4)
    board.write_text(json.dumps(values))
    fail = start(job, "fab", quotes, board)
    assert "trace width" in fail["errors"][0] and "Width 0.2 mm" in str(fail)
    board.write_text(json.dumps(dict(values, trace_mm=0.2)))
    resumed = subprocess.run(shlex.split(fail["resume"]), cwd=tmp_path, env={"PATH": os.defpath},
                             capture_output=True, text=True, check=True)
    ok = json.loads(resumed.stdout)
    assert ok["verdict"] == "PASS"
    board.write_text(json.dumps(values))
    worse = run(job, 1)
    assert worse["best"] == ok["best"] and worse["attempt"] == 3
    assert "second source" in run(job, 1)["next"]
    assert json.loads(Path(ok["best"]).read_bytes())["trace_mm"] == 0.2
    board.write_text(json.dumps(values).replace("0.19", "0.19999999999999999999999"))
    assert "rounding" in run(job, 2)["errors"][0]
    board.write_text(json.dumps(dict(values, min_trace_mm=0.12)))
    assert run(job, 2)["verdict"] == "BLOCKED"
    (tmp_path / "supplier.txt").write_text("Drawing B")
    assert "changed" in run(job, 2)["errors"][0]


def test_real_stl_dimensions_rechecked_after_compaction(tmp_path):
    job, part = tmp_path / "review", tmp_path / "part.stl"
    quotes = dict(x_mm="Width 20 mm", y_mm="Depth 20 mm", z_mm="Height 20 mm", tolerance_mm="Tolerance ±0.1 mm")
    mesh.write_stl(part, shapes.cube(21))
    assert len(start(job, "cad", quotes, part)["errors"]) == 3
    mesh.write_stl(part, shapes.cube(20))
    ok = run(job, 0)
    assert ok["measured"] == [20, 20, 20]
    Path(ok["best"]).write_bytes(b"broken")
    assert run(job, 2)["verdict"] == "BLOCKED"


def test_unavailable_source_cannot_seed_a_job(tmp_path):
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"reference": "missing.txt", "cad": {}}))
    job = tmp_path / "job"
    assert run(job, 2, "--source", spec, "--candidate", tmp_path / "part.stl")["verdict"] == "BLOCKED"
    assert not job.exists()


def test_quotes_cannot_drop_a_digit_or_invent_a_limit(tmp_path):
    quotes = dict(x_mm="2 mm", y_mm="Width 12 mm", z_mm="Height 1 mm", tolerance_mm="Allowance 0.1 mm")
    reference = tmp_path / "supplier.txt"
    reference.write_text("Width 12 mm\nHeight 1 mm\nAllowance 0.1 mm")
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"reference": reference.name, "cad": quotes}))
    result = run(tmp_path / "job", 2, "--source", spec, "--candidate", tmp_path / "part.stl")
    assert "x_mm" in result["errors"][0]
