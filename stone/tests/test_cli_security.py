"""Security and dispatch regressions for CLI, recipes, share bundles and panel grow."""
import json
from pathlib import Path

import pytest

from smoothstone import cli, doctor, recipes as rc, share
from smoothstone.job import Job


def test_share_rejects_bad_case_id_and_symlinks(tmp_path):
    job = Job(tmp_path / "job")
    job.create("print failed")
    victim = tmp_path / "victim"
    (victim / "share").mkdir(parents=True)
    sentinel = victim / "share" / "keep.txt"
    sentinel.write_text("safe")

    case_dir = doctor.doctor_dir(job) / "20260101-000000"
    case_dir.mkdir(parents=True)
    bad_case = {
        "id": str(victim),
        "said": "detached",
        "outcome": {"failure": "warping", "cause": "cold_bed", "printer": "creality_k2",
                    "what_worked": "raised bed", "date": "2026-01-01"},
    }
    (case_dir / "case.json").write_text(json.dumps(bad_case))
    assert share.last_fixed(job) is None
    with pytest.raises(ValueError):
        share.build(job, bad_case)
    assert sentinel.exists()

    # Valid case with symlinked share/ folder must not write outside the case directory.
    outside = tmp_path / "outside"
    outside.mkdir()
    good_case = {**bad_case, "id": "20260101-000000"}
    (case_dir / "case.json").write_text(json.dumps(good_case))
    (case_dir / "share").symlink_to(outside)
    with pytest.raises(ValueError):
        share.build(job, good_case)
    assert not (outside / "case.json").exists()

    # External image path must not be copied into the share bundle.
    (case_dir / "share").unlink()
    ext_img = tmp_path / "secret.jpg"
    ext_img.write_bytes(b"not-a-real-jpg")
    good_case["image"] = str(ext_img)
    out, data, _ = share.build(job, good_case)
    assert data["photo"] is None
    assert not (out / "photo.jpg").exists()


def test_recipe_load_rejects_path_traversal_and_unsafe_names(tmp_path, monkeypatch):
    evil = tmp_path / "evil"
    evil.mkdir()
    (evil / "recipe.json").write_text(json.dumps({"name": str(evil), "title": "Evil", "params": []}))
    (evil / "recipe.scad").write_text("cube(10);")

    assert rc.load(str(evil)) is None
    assert rc.load("../evil", root=tmp_path / "sub") is None
    assert rc.load("a/b", root=tmp_path) is None

    # A recipe inside recipes_dir whose recipe.json overrides name with path separators must be rejected.
    recipes_root = tmp_path / "recipes"
    bad = recipes_root / "okdir"
    bad.mkdir(parents=True)
    (bad / "recipe.json").write_text(json.dumps({"name": "../escape", "title": "Bad", "params": []}))
    (bad / "recipe.scad").write_text("cube(10);")
    assert rc.load("okdir", root=recipes_root) is None
    assert "okdir" not in rc.load_all(root=recipes_root)

    # CLI must reject external recipe paths.
    job = Job(tmp_path / "job")
    monkeypatch.setenv("STONE_JOB", str(job.root))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    assert cli.run(["new", "a box"])[1] == 0
    text, code = cli.run(["set", str(evil)])
    assert code != 0, text


def test_main_does_not_hijack_job_path_into_go(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    spaced = tmp_path / "my job dir"
    code = cli.main(["--job", str(spaced), "status"])
    assert code == 0
    assert "NEXT:" in capsys.readouterr().out

    go_named = tmp_path / "go"
    code = cli.main(["--job", str(go_named), "status"])
    assert code == 0
    assert "NEXT:" in capsys.readouterr().out

    # --job go followed by subcommand 'go' must strip only the subcommand token, not the --job value.
    seen = {}
    monkeypatch.setattr("smoothstone.go.go", lambda words, run_fn: seen.setdefault("words", words) and 0)
    assert cli.main(["--job", "go", "go", "a 30 mm cube"]) == 0
    assert seen["words"] == ["--job", "go", "a 30 mm cube"]


def test_panel_grow_avoids_float_boundary_underflow(tmp_path, monkeypatch, openscad):
    job = Job(tmp_path / "job")
    monkeypatch.setenv("STONE_JOB", str(job.root))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    assert cli.run(["new", "control plate"])[1] == 0
    text, code = cli.run([
        "set", "panel", "holes=ends", "cutouts=2", "cut_shape=round",
        "cut_w=16", "hole_inset=4.1", "hole_d=3", "w=50",
    ])
    assert code == 0, text
    text, code = cli.run(["build"])
    assert code != 0 and "NEXT: stone set w=" in text, text
    nxt_cmd = text.split("NEXT: stone ")[-1].strip().split()
    assert cli.run(nxt_cmd)[1] == 0
    text, code = cli.run(["build"])
    assert code == 0, text
