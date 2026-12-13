"""Tests for gantrel-backplane checkpoint gate verification."""

from __future__ import annotations

import json
import os
from pathlib import Path

from gantrel_backplane import cli


def _run_gate(tmp_path: Path, payload: dict, capsys) -> tuple[int, dict]:
    p = tmp_path / "checkpoint.json"
    p.write_text(json.dumps(payload), encoding="utf-8")
    code = cli.main(["gate", str(p)])
    out = json.loads(capsys.readouterr().out)
    return code, out


def test_gate_passes_clean_backplane_checkpoint(tmp_path: Path, capsys) -> None:
    code, out = _run_gate(
        tmp_path,
        {
            "erc_errors": 0,
            "drc_errors": 0,
            "open_links": 0,
            "copper_zones_filled": True,
            "enclosure_clearance_mm": 1.2,
            "min_clearance_mm": 0.5,
            "fab": {
                "trace_mm": 0.15,
                "space_mm": 0.15,
                "via_drill_mm": 0.30,
                "copper_to_edge_mm": 0.35,
            },
        },
        capsys,
    )
    assert code == 0
    assert out["ok"] is True
    assert out["verdict"] == "PASS"
    assert out["failures"] == []
    assert out["checks"]["erc"]["ok"] is True
    assert out["checks"]["drc"]["ok"] is True
    assert out["checks"]["open_links"]["ok"] is True
    assert out["checks"]["copper_zones"]["ok"] is True
    assert out["checks"]["enclosure_3d"]["ok"] is True
    assert out["checks"]["fab"]["ok"] is True


def test_gate_fails_on_open_links_erc_drc_unfilled_zones_and_fab(tmp_path: Path, capsys) -> None:
    code, out = _run_gate(
        tmp_path,
        {
            "erc_errors": 2,
            "drc_errors": 1,
            "open_links": 4,
            "copper_zones_filled": False,
            "enclosure_clearance_mm": 0.2,
            "min_clearance_mm": 0.5,
            "fab": {
                "trace_mm": 0.10,
                "space_mm": 0.127,
                "via_drill_mm": 0.25,
                "copper_to_edge_mm": 0.30,
            },
        },
        capsys,
    )
    assert code == 1
    assert out["ok"] is False
    assert out["verdict"] == "FAIL"
    joined = "\n".join(out["failures"])
    assert "ERC must be 0" in joined
    assert "DRC must be 0" in joined
    assert "open links" in joined
    assert "copper pours" in joined
    assert "3D enclosure clearance" in joined
    assert "fab.trace_mm" in joined
    assert "fab.via_drill_mm" in joined


def test_gate_rejects_booleans_for_ints_and_symlinks(tmp_path: Path, capsys) -> None:
    code, out = _run_gate(
        tmp_path,
        {
            "erc_errors": False,
            "drc_errors": 0,
            "open_links": 0,
            "copper_zones_filled": True,
        },
        capsys,
    )
    assert code == 1
    assert out["ok"] is False
    assert any("erc_errors" in f for f in out["failures"])

    real = tmp_path / "real.json"
    real.write_text(
        json.dumps({"erc_errors": 0, "drc_errors": 0, "open_links": 0, "copper_zones_filled": True}),
        encoding="utf-8",
    )
    link = tmp_path / "link.json"
    os.symlink(real, link)
    code_sym = cli.main(["gate", str(link)])
    out_sym = json.loads(capsys.readouterr().out)
    assert code_sym == 1
    assert out_sym["ok"] is False
    assert "symlink" in out_sym["error"]


def test_gate_rejects_null_fab_huge_int_nan_and_os_errors(tmp_path: Path, capsys, monkeypatch) -> None:
    # 1. Explicit "fab": null must fail closed instead of bypassing fab validation.
    code_fab, out_fab = _run_gate(
        tmp_path,
        {
            "erc_errors": 0,
            "drc_errors": 0,
            "open_links": 0,
            "copper_zones_filled": True,
            "fab": None,
        },
        capsys,
    )
    assert code_fab == 1
    assert out_fab["ok"] is False
    assert any("fab" in f for f in out_fab["failures"])

    # 2. 401-digit integer must fail closed without OverflowError traceback.
    p_big = tmp_path / "huge.json"
    p_big.write_text(
        '{"erc_errors":0,"drc_errors":0,"open_links":0,"copper_zones_filled":true,"enclosure_clearance_mm":'
        + "9" * 400
        + "}",
        encoding="utf-8",
    )
    assert cli.main(["gate", str(p_big)]) == 1
    out_big = json.loads(capsys.readouterr().out)
    assert out_big["ok"] is False
    assert any("enclosure_clearance_mm" in f for f in out_big["failures"])

    # 3. Non-standard JSON NaN must be rejected.
    p_nan = tmp_path / "nan.json"
    p_nan.write_text(
        '{"erc_errors":0,"drc_errors":0,"open_links":0,"copper_zones_filled":true,"enclosure_clearance_mm":NaN}',
        encoding="utf-8",
    )
    assert cli.main(["gate", str(p_nan)]) == 1
    out_nan = json.loads(capsys.readouterr().out)
    assert out_nan["ok"] is False
    assert "invalid JSON" in out_nan["error"]

    # 4. Overlong path OSError and read OSError must return JSON fail without double-closing fd.
    assert cli.main(["gate", "a" * 5000]) == 1
    out_long = json.loads(capsys.readouterr().out)
    assert out_long["ok"] is False

    real = tmp_path / "eio.json"
    real.write_text("{}", encoding="utf-8")
    close_calls: list[int] = []
    real_close = os.close
    real_fdopen = os.fdopen

    class BrokenReader:
        def __init__(self, fh):
            self._fh = fh

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self._fh.close()

        def read(self, *_args):
            raise OSError("simulated EIO")

    monkeypatch.setattr(os, "close", lambda fd: (close_calls.append(fd), real_close(fd)))
    monkeypatch.setattr(os, "fdopen", lambda fd, mode: BrokenReader(real_fdopen(fd, mode)))
    assert cli.main(["gate", str(real)]) == 1
    out_eio = json.loads(capsys.readouterr().out)
    assert out_eio["ok"] is False
    assert "cannot read" in out_eio["error"]
    assert close_calls == []

