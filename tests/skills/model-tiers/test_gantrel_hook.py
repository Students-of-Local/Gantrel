"""Tests for Gantrel PreToolUse/PostToolUse hooks and model-tiers runtime skill."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HOOK = ROOT / "hooks" / "gantrel_hook.py"
HOOKS_JSON = ROOT / "hooks" / "hooks.json"
SKILL_MD = ROOT / "skills" / "runtime" / "model-tiers" / "SKILL.md"


def _run_hook(payload: dict, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(HOOK), *extra],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=False,
    )


def test_hooks_manifest_and_skill_sections() -> None:
    cfg = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))
    assert "PreToolUse" in cfg["hooks"]
    assert "PostToolUse" in cfg["hooks"]
    dumped = json.dumps(cfg)
    assert "gantrel_hook.py" in dumped
    assert "${CLAUDE_PLUGIN_ROOT:-.}/hooks/gantrel_hook.py" in dumped

    text = SKILL_MD.read_text(encoding="utf-8")
    for heading in ("## Goal", "## Inputs", "## Steps", "## Rules and checks", "## Sources"):
        assert heading in text
    assert "name: model-tiers" in text


def test_pretool_blocks_unverified_live_print_and_warns_on_gerbers() -> None:
    r_deny = _run_hook(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": "gantrel-printer send part.gcode"},
        }
    )
    assert r_deny.returncode == 2
    out = json.loads(r_deny.stdout)
    assert out["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "Live-Print-Guard" in out["hookSpecificOutput"]["permissionDecisionReason"]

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


def test_posttool_audits_backplane_checkpoint_and_small_model_scad(tmp_path: Path) -> None:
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
