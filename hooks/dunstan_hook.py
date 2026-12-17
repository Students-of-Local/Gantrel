#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Dunstan hardware engineering enforcement hook (PreToolUse / PostToolUse + CLI).

Supports standard agent hook JSON on stdin (Claude Code / OpenCode / Local Studio / Antigravity):
  PreToolUse (Bash):
    - Live-Print-Guard: blocks unattended live print uploads/starts (gantrel-printer upload /
      calibrate --upload / print-start HTTP endpoints) unless GANTREL_PRINT_VERIFIED=1.
    - Gerber-Gate: reminds/checks Backplane checkpoint verification before kicad-cli Gerber export.
  PostToolUse (Write / Edit / MultiEdit):
    - On Backplane checkpoint JSON (*checkpoint*.json / *backplane*.json): runs
      gantrel_backplane.cli.evaluate_gate() and injects failing ERC/DRC/open-links/fab items.
    - On .scad files: flags missing $fn on curved primitives and nudges GANTREL_TIER=small
      models writing >90 lines of raw OpenSCAD toward parametric stone recipes or gantrel-solid.
    - On .stl / .3mf files: flags empty (0-byte) exports and reminds agents to run `stone check`
      or `gantrel-check`.

Standalone CLI:
  python3 -B hooks/gantrel_hook.py --check path/to/file [--tier small|medium|frontier]
  python3 -B hooks/gantrel_hook.py --check-bash "command"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from gantrel_backplane import cli as bp_cli  # noqa: E402

VALID_TIERS = ("small", "medium", "frontier")
MAX_SCAD_BYTES = 1024 * 1024
LIVE_PRINT_RE = re.compile(
    r"(?:"
    r"\b(?:dunstan|gantrel)[- ]printer\s+(?:upload|send|start|print)\b"
    r"|\b(?:dunstan|gantrel)[- ]printer\s+calibrate\b[^\n]*--upload\b"
    r"|/printer/print/start\b"
    r"|/server/files/upload\b"
    r"|/api/files/"
    r"|\b(?:curl|http|wget)\b[^\n]*(?:-X\s*(?:POST|PUT)|--data(?:-binary|-raw)?|-F\b|--upload-file)[^\n]*(?:moonraker|octoprint|klipper)"
    r")",
    re.IGNORECASE,
)
GERBER_EXPORT_RE = re.compile(r"\bkicad-cli\s+pcb\s+export\s+(?:gerbers|drill)\b", re.IGNORECASE)
SCAD_CURVE_RE = re.compile(r"\b(?:cylinder|sphere|circle|rotate_extrude)\s*\(")
SCAD_FN_RE = re.compile(r"\$fn\s*=")
SMALL_SCAD_HINT = (
    "[Dunstan Tier: small] You wrote {lines} lines of raw OpenSCAD. Small models get far higher "
    "geometric reliability by using parametric Smoothstone recipes or SolidCraft templates instead:\n"
    "  stone new <job> && stone recipes && stone show <recipe> && stone set <recipe> key=value && stone build && stone check\n"
    "Or run exact DFM/PCB/CAD checks via `gantrel-pcb`, `gantrel-solid`, and `gantrel-check` rather than doing math in prose."
)


def current_tier(override: str | None = None) -> str:
    raw = (override or (os.environ.get("DUNSTAN_TIER") or os.environ.get("GANTREL_TIER")) or "medium").strip().lower()
    return raw if raw in VALID_TIERS else "medium"


def check_bash_command(command: str) -> tuple[str | None, str]:
    """Return (decision, message) where decision is 'deny', 'context', or None."""
    if not command or not isinstance(command, str):
        return None, ""

    if LIVE_PRINT_RE.search(command) and os.environ.get("DUNSTAN_PRINT_VERIFIED") != "1" and os.environ.get("GANTREL_PRINT_VERIFIED") != "1":
        return (
            "deny",
            "Blocked by Dunstan Live-Print-Guard: verify watertightness, bed bounds, wall thickness, and thermal profile "
            "with `stone check` / `gantrel-printer risk` / `gantrel-check` first, then confirm with the operator "
            "(or set GANTREL_PRINT_VERIFIED=1).",
        )

    if GERBER_EXPORT_RE.search(command) and "dunstan-backplane" not in command.lower() and "gantrel-backplane" not in command.lower():
        return (
            "context",
            "[Dunstan Gerber-Gate] Exporting Gerbers via kicad-cli: confirm `gantrel-backplane gate checkpoint.json` "
            "returned PASS (ERC=0, DRC=0, open_links=0, copper_zones_filled=true, .fab.json limits met).",
        )

    return None, ""


def _resolve_regular_file(path_str: str) -> tuple[Path | None, os.stat_result | None, str | None]:
    """Return (path, lstat_result, rejection_reason) without following symlinks."""
    if not path_str or "\x00" in path_str:
        return None, None, "invalid file path"
    try:
        p = Path(path_str)
        st = p.lstat()
        if stat.S_ISLNK(st.st_mode):
            return None, None, f"refusing symlink: {path_str}"
        if not stat.S_ISREG(st.st_mode):
            return None, None, f"not a regular file: {path_str}"
        if not p.is_absolute():
            cur = Path()
            for part in p.parts:
                cur = cur / part
                if cur.is_symlink():
                    return None, None, f"refusing symlinked parent directory: {path_str}"
        else:
            for anc in p.parents:
                if len(anc.parts) <= 2:
                    break
                if anc.is_symlink():
                    return None, None, f"refusing symlinked parent directory: {path_str}"
        return p, st, None
    except FileNotFoundError:
        return None, None, f"file not found: {path_str}"
    except (OSError, ValueError) as exc:
        return None, None, f"cannot stat file {path_str}: {exc}"


def _read_regular_text(p: Path, max_bytes: int) -> str:
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = -1
    try:
        fd = os.open(p, flags)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return ""
        with os.fdopen(fd, "rb") as fh:
            fd = -1
            raw = fh.read(max_bytes)
        return raw.decode("utf-8", errors="replace")
    except OSError:
        return ""
    finally:
        if fd >= 0:
            os.close(fd)


def inspect_written_file(path_str: str, tier: str, *, strict_missing: bool = False) -> tuple[list[str], list[str]]:
    """Return (blocking_errors, advisory_notes) for a written hardware artifact."""
    errors: list[str] = []
    notes: list[str] = []
    p, st, reject_reason = _resolve_regular_file(path_str)
    if p is None or st is None:
        if strict_missing and reject_reason:
            errors.append(f"[Dunstan check] {reject_reason}")
        return errors, notes

    ext = p.suffix.lower()
    name_low = p.name.lower()

    if ext == ".json" and ("checkpoint" in name_low or "backplane" in name_low):
        try:
            data = bp_cli._read_regular_json(p)
        except bp_cli.Refused as exc:
            errors.append(f"[Dunstan backplane-hook] {p.name} refused: {exc}")
            return errors, notes
        # Audit if this JSON looks like a hardware checkpoint report.
        if any(k in data for k in ("erc_errors", "drc_errors", "open_links", "copper_zones_filled")):
            res = bp_cli.evaluate_gate(data)
            if not res["ok"]:
                bullet = "\n".join(f"  - {f}" for f in res["failures"])
                errors.append(f"[Dunstan backplane-hook] {p.name} FAILED gantrel-backplane gate:\n{bullet}")
    elif ext == ".scad":
        text = _read_regular_text(p, MAX_SCAD_BYTES)
        lines = text.count("\n") + 1 if text else 0
        if SCAD_CURVE_RE.search(text) and not SCAD_FN_RE.search(text):
            errors.append(
                f"[Dunstan cad-hook] {p.name} uses curved primitives (cylinder/sphere/circle) without setting `$fn`. "
                "Set `$fn = 48` (or higher for mating holes) so printed curves are not faceted."
            )
        if tier == "small" and lines > 90:
            notes.append(SMALL_SCAD_HINT.format(lines=lines))
    elif ext in (".stl", ".3mf"):
        if st.st_size == 0:
            errors.append(f"[Dunstan mesh-hook] {p.name} is 0 bytes (empty mesh export).")
        else:
            notes.append(
                f"[Dunstan mesh-hook ({tier})] Verify {p.name} geometry, watertightness, and wall/bed limits "
                "with `stone check` or `gantrel-check` before slicing or printing."
            )
    return errors, notes


def handle_event(payload: dict, tier_override: str | None = None) -> tuple[int, dict, str]:
    """Return (exit_code, stdout_json_dict, stderr_message)."""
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
                return (
                    2,
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason": msg,
                        }
                    },
                    msg,
                )
            if decision == "context":
                return (
                    0,
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "additionalContext": msg,
                        }
                    },
                    "",
                )
        return 0, {}, ""

    combined: list[str] = []
    if tool.lower() in ("write", "edit", "multiedit", "patch", "apply_patch"):
        fpath = str(inp.get("file_path") or inp.get("filePath") or inp.get("path") or "")
        errors, notes = inspect_written_file(fpath, tier, strict_missing=False)
        combined.extend(errors)
        combined.extend(notes)

    if combined:
        return (
            0,
            {
                "hookSpecificOutput": {
                    "hookEventName": "PostToolUse",
                    "additionalContext": "\n\n".join(combined),
                }
            },
            "",
        )
    return 0, {}, ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Dunstan hardware PreToolUse/PostToolUse hook and CLI checker.")
    ap.add_argument("--check", dest="check_file", help="Run PostToolUse hardware checks on a file.")
    ap.add_argument("--check-bash", dest="check_bash", help="Run PreToolUse Bash guard on a command string.")
    ap.add_argument("--tier", choices=VALID_TIERS, default=None, help="Override model tier (small|medium|frontier).")
    args = ap.parse_args(argv)

    if args.check_bash is not None:
        decision, msg = check_bash_command(args.check_bash)
        if decision == "deny":
            print(json.dumps({"ok": False, "decision": "deny", "reason": msg}))
            print(msg, file=sys.stderr)
            return 2
        print(json.dumps({"ok": True, "decision": decision or "allow", "message": msg}))
        return 0

    if args.check_file is not None:
        tier = current_tier(args.tier)
        errors, notes = inspect_written_file(args.check_file, tier, strict_missing=True)
        print(json.dumps({"ok": len(errors) == 0, "tier": tier, "errors": errors, "notes": notes}))
        return 0 if not errors else 1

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
    code, out, err_msg = handle_event(payload, args.tier)
    if out:
        print(json.dumps(out))
    if err_msg:
        print(err_msg, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
