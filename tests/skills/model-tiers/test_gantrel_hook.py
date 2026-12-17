"""Tests for Gantrel PreToolUse/PostToolUse hooks and model-tiers runtime skill."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HOOK = ROOT / "hooks" / "gantrel_hook.py"
HOOKS_JSON = ROOT / "hooks" / "hooks.json"
SKILL_MD = ROOT / "skills" / "runtime" / "model-tiers" / "SKILL.md"


def _run_hook(
    payload: dict, *extra: str, env_override: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    if env_override:
        env.update(env_override)
    return subprocess.run(
        [sys.executable, "-B", str(HOOK), *extra],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_hooks_manifest_and_skill_sections() -> None:
    cfg = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    assert "PreToolUse" in cfg["hooks"]
    assert "PostToolUse" in cfg["hooks"]
    dumped = json.dumps(cfg)
    assert "${CLAUDE_PLUGIN_ROOT:-.}/hooks/dunstan_hook.py" in dumped
    assert "Write|Edit|MultiEdit" in dumped

    text = SKILL_MD.read_text(encoding="utf-8")
    for heading in ("## Goal", "## Inputs", "## Steps", "## Rules and checks", "## Sources"):
        assert heading in text
    assert "name: model-tiers" in text
    assert "gantrel-cad" not in text


def test_pretool_live_print_guard_and_gerber_gate() -> None:
    blocked_cmds = [
        "gantrel-printer upload part.gcode --printer k2",
        "gantrel-printer calibrate k2 flow --upload",
        "gantrel-printer send part.gcode",
        "curl -X POST http://k2.local:7125/printer/print/start?filename=part.gcode",
    ]
    for cmd in blocked_cmds:
        r_deny = _run_hook(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": cmd},
            }
        )
        assert r_deny.returncode == 2, cmd
        out = json.loads(r_deny.stdout)
        assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
        assert "Live-Print-Guard" in out["hookSpecificOutput"]["permissionDecisionReason"]
        assert "Live-Print-Guard" in r_deny.stderr

    # GANTREL_PRINT_VERIFIED=1 explicitly unblocks verified live uploads.
    r_verified = _run_hook(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": "gantrel-printer upload part.gcode --printer k2"},
        },
        env_override={"GANTREL_PRINT_VERIFIED": "1"},
    )
    assert r_verified.returncode == 0

    # Benign read-only / test commands mentioning moonraker/octoprint/klipper must NEVER be blocked.
    allowed_cmds = [
        "pytest tests/printers/test_moonraker.py",
        "gantrel-printer status",
        "gantrel-printer pair --type moonraker",
        "git grep octoprint",
    ]
    for cmd in allowed_cmds:
        r_ok = _run_hook(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": "Bash",
                "tool_input": {"command": cmd},
            }
        )
        assert r_ok.returncode == 0, f"unexpected block on {cmd}: {r_ok.stdout}{r_ok.stderr}"

    r_gerb = _run_hook(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": "kicad-cli pcb export gerbers board.kicad_pcb"},
        }
    )
    assert r_gerb.returncode == 0
    out_g = json.loads(r_gerb.stdout)
    assert "gantrel-backplane gate" in out_g["hookSpecificOutput"]["additionalContext"]


def test_posttool_audits_backplane_checkpoint_scad_and_meshes(tmp_path: Path) -> None:
    bad_cp = tmp_path / "backplane_checkpoint.json"
    bad_cp.write_text(
        json.dumps({"erc_errors": 0, "drc_errors": 2, "open_links": 1, "copper_zones_filled": False}),
        encoding="utf-8",
    )
    r_cp = _run_hook(
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": str(bad_cp)},
        },
        "--tier",
        "small",
    )
    assert r_cp.returncode == 0
    ctx = json.loads(r_cp.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "FAILED gantrel-backplane gate" in ctx
    assert "DRC must be 0" in ctx
    assert "open links" in ctx

    big_scad = tmp_path / "bracket.scad"
    big_scad.write_text("cylinder(h=10, r=5);\n" + ("translate([0,0,1]) cube([2,2,2]);\n" * 95), encoding="utf-8")
    r_scad = _run_hook(
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": str(big_scad)},
        },
        "--tier",
        "small",
    )
    assert r_scad.returncode == 0
    ctx_s = json.loads(r_scad.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "$fn" in ctx_s
    assert "[Gantrel Tier: small]" in ctx_s
    assert "gantrel-cad" not in ctx_s


def test_standalone_check_fails_closed_on_missing_symlink_empty_and_passes_valid_mesh(tmp_path: Path) -> None:
    # Missing file -> fail closed (exit 1, ok=False)
    r_missing = subprocess.run(
        [sys.executable, "-B", str(HOOK), "--check", str(tmp_path / "missing_checkpoint.json")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_missing.returncode == 1
    assert json.loads(r_missing.stdout)["ok"] is False

    # Empty .stl -> fail closed (exit 1, ok=False)
    empty_stl = tmp_path / "empty.stl"
    empty_stl.write_bytes(b"")
    r_empty = subprocess.run(
        [sys.executable, "-B", str(HOOK), "--check", str(empty_stl)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_empty.returncode == 1
    assert json.loads(r_empty.stdout)["ok"] is False

    # Valid non-empty .stl -> ok=True (exit 0) with advisory note only
    valid_stl = tmp_path / "part.stl"
    valid_stl.write_bytes(b"solid test\nendsolid test\n")
    r_valid = subprocess.run(
        [sys.executable, "-B", str(HOOK), "--check", str(valid_stl)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_valid.returncode == 0
    v_out = json.loads(r_valid.stdout)
    assert v_out["ok"] is True
    assert v_out["errors"] == []
    assert len(v_out["notes"]) == 1

    # Symlink to failing checkpoint -> fail closed in --check mode
    if os.name != "nt":
        real_cp = tmp_path / "real_checkpoint.json"
        real_cp.write_text(json.dumps({"erc_errors": 1, "drc_errors": 0, "open_links": 0, "copper_zones_filled": True}), encoding="utf-8")
        sym_cp = tmp_path / "sym_checkpoint.json"
        sym_cp.symlink_to(real_cp)
        r_sym = subprocess.run(
            [sys.executable, "-B", str(HOOK), "--check", str(sym_cp)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_sym.returncode == 1
        assert json.loads(r_sym.stdout)["ok"] is False

    # --check-bash mirrors PreToolUse guard
    r_bash = subprocess.run(
        [sys.executable, "-B", str(HOOK), "--check-bash", "gantrel-printer upload x.gcode"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_bash.returncode == 2
    assert "Live-Print-Guard" in r_bash.stderr


def test_hook_handles_non_utf8_stdin_and_nul_path() -> None:
    raw = subprocess.run(
        [sys.executable, "-B", str(HOOK)],
        input=b"\xff\xfe\x00bad",
        capture_output=True,
        check=False,
    )
    assert raw.returncode == 0

    nul = _run_hook(
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": "bad\x00path.scad"},
        }
    )
    assert nul.returncode == 0
