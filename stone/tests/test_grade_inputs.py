"""Only delivered geometry can establish a model's size."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import models_grade as mg


@pytest.mark.parametrize("fault", ["none", "external", "link", "scale", "nonfinite", "duplicate", "empty", "damaged"])
def test_size_is_measured_on_delivered_rigid_parts(tmp_path, fault):
    job = tmp_path / "job"
    folder = job / "build/model"
    folder.mkdir(parents=True)
    stl = job / "tower.stl"
    trimesh.creation.box((10, 10, 5 if fault == "scale" else 10)).export(stl)
    if fault in {"external", "link"}:
        outside = stl.rename(tmp_path / "tower.stl")
        if fault == "link":
            stl.symlink_to(outside)
        else:
            stl = outside
    if fault == "damaged":
        stl.write_bytes(b"broken")
    transform = np.eye(4)
    if fault == "scale":
        transform[2, 2] = .5
    if fault == "nonfinite":
        transform[0, 0] = float("nan")
    item = {"file": str(stl), "to_print": transform.tolist()}
    parts = [] if fault == "empty" else [item] * (2 if fault == "duplicate" else 1)
    (folder / "parts.json").write_text(json.dumps({"parts": parts, "passed": True}))
    (job / "credits.txt").write_text("Tower by Maker\nLicense: CC BY 4.0\nSource: https://example.org/tower\n")
    model = {"bed": [220] * 3, "size": {"mode": "z", "mm": 10}}
    result = mg.grade(job, {"expect": {"models": model}}, checks=False)
    assert result["pass"] is (fault == "none"), result


def test_engineering_grade_fails_closed_on_missing_bad_or_external_inputs(tmp_path, monkeypatch):
    import engineering_grade as eg

    repo = Path(__file__).resolve().parents[1]
    spec = json.loads((repo / "evals/engineering/e04_airtag_case.json").read_text())
    gold_eng = json.loads((repo / "evals/gold/e04_airtag_case/build/engineering.json").read_text())

    job = tmp_path / "job"
    (job / "build").mkdir(parents=True)
    (job / "build/engineering.json").write_text(json.dumps(gold_eng))

    # Missing STL must fail rather than bypass geometry checks.
    assert eg.grade(job, spec, None)["why"]
    assert eg.grade(job, spec, job / "missing.stl")["why"]

    # Non-finite frame translations must be rejected.
    bad_frame = [[1, 0, 0, float("nan")], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    assert eg.read_frame(bad_frame)[0] is None
    inf_frame = [[1, 0, 0, float("inf")], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    assert eg.read_frame(inf_frame)[0] is None

    # Damaged STL and non-dict engineering.json fail closed without crashing.
    bad_stl = job / "bad.stl"
    bad_stl.write_bytes(b"not an stl")
    assert eg.grade(job, spec, bad_stl)["why"]

    outside_stl = tmp_path / "outside.stl"
    trimesh.creation.box((10, 10, 10)).export(outside_stl)
    link_stl = job / "link.stl"
    link_stl.symlink_to(outside_stl)
    assert eg.grade(job, spec, outside_stl)["why"]
    assert eg.grade(job, spec, link_stl)["why"]

    # Relative paths (relative to CWD) must also enforce symlink and containment checks.
    monkeypatch.chdir(tmp_path)
    assert not eg._inside_job(Path("job"), Path("job/link.stl"))
    assert not eg._inside_job(job, Path("outside.stl"))
    assert eg._inside_job(Path("job"), Path("job/bad.stl"))
    assert eg.grade(Path("job"), spec, Path("job/link.stl"))["why"]
    assert eg.grade(job, spec, Path("outside.stl"))["why"]

    outside_eng = tmp_path / "outside.json"
    outside_eng.write_text(json.dumps(gold_eng))
    (job / "build/engineering.json").unlink()
    (job / "build/engineering.json").symlink_to(outside_eng)
    assert not eg._inside_job(Path("job"), Path("job/build/engineering.json"))
    assert eg.grade(Path("job"), spec, Path("job/bad.stl"))["why"]

    (job / "build/engineering.json").unlink()
    (job / "build/engineering.json").write_text("[]")
    assert eg.grade(job, spec, bad_stl)["why"]


def test_engineering_heldout_specs_have_citable_sources():
    import engineering_grade as eg

    repo = Path(__file__).resolve().parents[1]
    for name in ("x01_steam_deck_stand.json", "x02_mx_master_tray.json"):
        spec = json.loads((repo / "evals/engineering_heldout" / name).read_text())
        url = spec["product"]["sources"][0]
        eng = {"sources": {k: url for k in ("w", "d", "h", "corner_r")}}
        assert eg.check_sources(eng, spec) == [], name


def test_landmarks_grade_rejects_forged_checks_on_open_mesh(tmp_path):
    import landmarks_grade as lg

    job = tmp_path / "job"
    for sub in ("model", "refs", "build/model"):
        (job / sub).mkdir(parents=True)
    # Remove one face so the mesh is open (not watertight).
    box = trimesh.creation.box((20, 20, 20))
    open_mesh = trimesh.Trimesh(vertices=box.vertices, faces=box.faces[:-1], process=False)
    assert not open_mesh.is_watertight
    stl = job / "open.stl"
    open_mesh.export(stl)
    data = {
        "model": {"source": "landmark"},
        "passed": True,
        "parts": [{"file": str(stl), "to_print": np.eye(4).tolist(), "checks": [{"name": "watertight", "ok": True}]}],
    }
    (job / "build/model/parts.json").write_text(json.dumps(data))
    wd = "https://www.wikidata.org/wiki/Q1"
    (job / "refs/landmark.json").write_text(json.dumps({"source": wd, "sources": {"height": wd}, "height": 18}))
    (job / "model/credits.txt").write_text(f"OpenStreetMap contributors, ODbL\n{wd}\n")
    spec = {"expect": {"landmarks": {"size": {"mode": "z", "mm": 20}, "bed": [220, 220, 220]}}}
    res = lg.grade(job, spec, checks=True)
    assert not res["pass"], res
