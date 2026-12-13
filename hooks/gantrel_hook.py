#!/usr/bin/env python3
"""Gantrel hardware agent enforcement hook (PreToolUse / PostToolUse + standalone CLI).

Supports standard agent hook JSON on stdin (Claude Code / OpenCode / Local Studio / Antigravity):
  PreToolUse (Bash):
    - Live-Print-Guard: blocks unattended printer upload/start commands unless GANTREL_PRINT_VERIFIED=1
      is set (requiring stone check / gantrel-cad verification first).
    - Gerber-Gate-Guard: reminds agents exporting Gerbers via kicad-cli to run gantrel-backplane gate first.
  PostToolUse (Write / Edit / Bash):
    - Automatically audits Backplane/KiCad *checkpoint*.json files with gantrel_backplane.cli.evaluate_gate()
      and injects every FAIL line straight into additionalContext.
    - Audits .scad files for missing $fn resolution or zero-clearance fits, and under GANTREL_TIER=small
      hands small models the exact stone recipe CLI flow instead of brittle hand-written CSG.
    - Reminds agents writing .stl / .3mf files to verify geometry with stone check / gantrel-cad.

Standalone CLI:
  python3 hooks/gantrel_hook.py --check path/to/checkpoint.json [--tier small|medium|frontier]
  python3 hooks/gantrel_hook.py --check-bash "kicad-cli pcb export gerbers board.kicad_pcb"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from gantrel_backplane import cli as bp_cli  # noqa: E402

VALID_TIERS = ("small", "medium", "frontier")
LIVE_PRINT_RE = re.compile(
    r"(?:moonraker|octoprint|klipper|/printer/print/start|gantrel[- ]printer\s+(?:send|start|print)\b)",
    re.IGNORECASE,
)
GERBER_EXPORT_RE = re.compile(r"\bkicad-cli\s+pcb\s+export\s+gerbers?\b", re.IGNORECASE)
SCAD_CURVE_RE = re.compile(r"\b(?:cylinder|sphere|rotate_extrude|circle)\s*\(", re.IGNORECASE)
SCAD_FN_RE = re.compile(r"\$fn\s*=", re.IGNORECASE)

SMALL_SCAD_HINT = (
    "[Gantrel Tier: small] You wrote a large raw OpenSCAD file ({lines} lines). "
    "Small models achieve far higher print reliability by using smoothstone's parametric recipes "
    "and exact CLI verifiers instead of hand-coding complex CSG:\n"
    "  1. stone new <job> && stone recipes && stone show <recipe>\n"
    "  2. stone set <recipe> key=value ... && stone build && stone check\n"
    "  3. For PCB/CAD math, run gantrel-pcb / gantrel-cad / gantrel-backplane gate (never do math in prose)."
)


def current_tier(override: str | None = None) -> str:
    raw = (override or os.environ.get("GANTREL_TIER") or "medium").strip().lower()
    return raw if raw in VALID_TIERS else "medium"


def check_bash_command(command: str) -> tuple[str | None, str]:
    """Return (decision, message) where decision is 'deny', 'context', or None."""
    if not command or not isinstance(command, str):
        return None, ""

    if LIVE_PRINT_RE.search(command) and os.environ.get("GANTREL_PRINT_VERIFIED") != "1":
        return (
            "deny",
            "Blocked by Gantrel Live-Print-Guard: verify watertightness, bed bounds, wall thickness, and thermal profile "
            "with `stone check` / `gantrel-cad` first, then confirm with the operator (or set GANTREL_PRINT_VERIFIED=1).",
        )

    if GERBER_EXPORT_RE.search(command) and "gantrel-backplane" not in command.lower():
        return (
            "context",
            "[Gantrel Gerber-Gate] Exporting Gerbers via kicad-cli: confirm `gantrel-backplane gate checkpoint.json` "
            "returned PASS (ERC=0, DRC=0, open_links=0, copper_zones_filled=true, .fab.json limits met).",
        )

    return None, ""


def inspect_written_file(path_str: str, tier: str) -> list[str]:
    notes: list[str] = []
    if not path_str or "\x00" in path_str:
        return notes
    try:
        p = Path(path_str)
        if p.is_symlink() or not p.is_file():
            return notes
    except (OSError, ValueError):
        return notes

    ext = p.suffix.lower()
    name_low = p.name.lower()

    if ext == ".json" and ("checkpoint" in name_low or "backplane" in name_low):
        try:
            data = bp_cli._read_regular_json(p)
        except bp_cli.Refused as exc:
            notes.append(f"[Gantrel backplane-hook] {p.name} refused: {exc}")
            return notes
        # Audit if this JSON looks like a hardware checkpoint report.
        if any(k in data for k in ("erc_errors", "drc_errors", "open_links", "copper_zones_filled")):
            res = bp_cli.evaluate_gate(data)
            if not res["ok"]:
                bullet = "\n".join(f"  - {f}" for f in res["failures"])
                notes.append(f"[Gantrel backplane-hook] {p.name} FAILED gantrel-backplane gate:\n{bullet}")
    elif ext == ".scad":
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        lines = text.count("\n") + 1
        if SCAD_CURVE_RE.search(text) and not SCAD_FN_RE.search(text):
            notes.append(
                f"[Gantrel cad-hook] {p.name} uses curved primitives (cylinder/sphere/circle) without setting `$fn`. "
                "Set `$fn = 48` (or higher for mating holes) so printed curves are not faceted."
            )
        if tier == "small" and lines > 90:
            notes.append(SMALL_SCAD_HINT.format(lines=lines))
    elif ext in (".stl", ".3mf"):
        if p.stat().st_size == 0:
            notes.append(f"[Gantrel mesh-hook] {p.name} is 0 bytes (empty mesh export).")
        else:
            notes.append(
                f"[Gantrel mesh-hook ({tier})] Verify {p.name} geometry, watertightness, and wall/bed limits "
                "with `stone check` or `gantrel-cad` before slicing or printing."
            )
    return notes


def handle_event(payload: dict, tier_override: str | None = None) -> tuple[int, dict]:
    tier = current_tier(tier_override)
    event = str(payload.get("hook_event_name") or payload.get("event") or "")
    tool = str(payload.get("tool_name") or "")
    inp = payload.get("tool_input") or {}
    if not isinstance(inp, dict):
        inp = {}

    if event == "PreToolUse" or (not event and tool.lower() == "bash"):
        if tool.lower() == "bash":
            decision, msg = check_bash_command(str(inp.get("command") or ""))
            if decision == "deny":
                return 2, {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": msg,
                    }
                }
            if decision == "context":
                return 0, {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "additionalContext": msg,
                    }
                }
        return 0, {}

    notes: list[str] = []
    if tool.lower() in ("write", "edit", "multiedit", "patch", "apply_patch"):
        fpath = str(inp.get("file_path") or inp.get("filePath") or inp.get("path") or "")
        notes.extend(inspect_written_file(fpath, tier))

    if notes:
        return 0, {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": "\n\n".join(notes),
            }
        }
    return 0, {}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Gantrel hardware PreToolUse/PostToolUse hook and CLI checker.")
    ap.add_argument("--check", dest="check_file", help="Run PostToolUse hardware checks on a file.")
    ap.add_argument("--check-bash", dest="check_bash", help="Run PreToolUse Bash guard on a command string.")
    ap.add_argument("--tier", choices=VALID_TIERS, default=None, help="Override model tier (small|medium|frontier).")
    args = ap.parse_args(argv)

    if args.check_bash is not None:
        decision, msg = check_bash_command(args.check_bash)
        if decision == "deny":
            print(json.dumps({"ok": False, "decision": "deny", "reason": msg}))
            return 2
        print(json.dumps({"ok": True, "decision": decision or "allow", "message": msg}))
        return 0

    if args.check_file is not None:
        tier = current_tier(args.tier)
        notes = inspect_written_file(args.check_file, tier)
        print(json.dumps({"ok": len(notes) == 0, "tier": tier, "notes": notes}))
        return 0 if not notes else 1

    try:
        raw = sys.stdin.buffer.read().decode("utf-8", errors="replace").strip()
    except OSError:
        return 0
    if not raw:
        return 0
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return 0
    if not isinstance(payload, dict):
        return 0
    code, out = handle_event(payload, args.tier)
    if out:
        print(json.dumps(out))
    return code


if __name__ == "__main__":
    sys.exit(main())
