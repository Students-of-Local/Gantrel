"""Deterministic contract and RTL/silicon verifier tests for skills/runtime/chip-design-rtl."""

from __future__ import annotations

import ast
import math
import re
import sys
from pathlib import Path

from gantrel_printer.plan import rtl_verify

ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "skills" / "runtime" / "chip-design-rtl" / "SKILL.md"
VERIFIER = ROOT / "src" / "gantrel_printer" / "plan" / "rtl_verify.py"

FORBIDDEN_IMPORTS = {"socket", "urllib", "http", "requests", "adapters", "subprocess"}


def test_frontmatter_sections_style_and_sources():
    text = SKILL.read_text(encoding="utf-8")
    assert re.match(r"^---\nname: chip-design-rtl\ndescription: .+\n---\n", text)
    for section in ("## Goal", "## Inputs", "## Steps", "## Rules and checks", "## Sources"):
        assert section in text, f"missing {section}"
    assert chr(0x2014) not in text and chr(0x2013) not in text


def test_rtl_verify_pure_stdlib_imports():
    source = VERIFIER.read_text(encoding="utf-8")
    assert chr(0x2014) not in source and chr(0x2013) not in source
    tree = ast.parse(source)
    imported_roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            if node.module:
                imported_roots.add(node.module.split(".")[0])
    assert imported_roots.isdisjoint(FORBIDDEN_IMPORTS)
    assert imported_roots <= (sys.stdlib_module_names | {"__future__"})


def test_timing_budget_pass_and_violations():
    ok = rtl_verify.check_timing_budget(clock_period_ns=40.0, setup_slack_ns=7.91, hold_slack_ns=0.25)
    assert ok["ok"] is True
    assert math.isclose(ok["target_mhz"], 25.0, rel_tol=1e-3)
    assert math.isclose(ok["fmax_mhz"], 31.162, rel_tol=1e-3)

    bad_setup = rtl_verify.check_timing_budget(clock_period_ns=20.0, setup_slack_ns=-1.5, hold_slack_ns=0.1)
    assert bad_setup["ok"] is False and any("setup" in e for e in bad_setup["errors"])

    bad_hold = rtl_verify.check_timing_budget(clock_period_ns=20.0, setup_slack_ns=1.0, hold_slack_ns=-0.05)
    assert bad_hold["ok"] is False and any("hold" in e for e in bad_hold["errors"])


def test_dynamic_power_formula_and_budget():
    # P = 0.2 * 50 pF * (1.8 V)^2 * 50 MHz * 1e-3 = 1.62 mW
    ok = rtl_verify.check_dynamic_power(
        activity_factor=0.2,
        capacitance_pf=50.0,
        voltage_v=1.8,
        freq_mhz=50.0,
        budget_mw=2.0,
    )
    assert ok["ok"] is True and math.isclose(ok["power_mw"], 1.62, rel_tol=1e-4)

    over = rtl_verify.check_dynamic_power(
        activity_factor=0.5,
        capacitance_pf=100.0,
        voltage_v=1.8,
        freq_mhz=100.0,
        budget_mw=10.0,
    )
    assert over["ok"] is False and over["power_mw"] > 10.0


def test_tiny_tapeout_tile_utilization_and_latches():
    ok = rtl_verify.check_tiny_tapeout_tile(stdcell_area_um2=175089.0, tiles_x=8, tiles_y=2, latches=0)
    assert ok["ok"] is True and ok["tiles"] == "8x2" and math.isclose(ok["utilization"], 0.579, abs_tol=0.002)

    congested = rtl_verify.check_tiny_tapeout_tile(stdcell_area_um2=240000.0, tiles_x=8, tiles_y=2, latches=2)
    assert congested["ok"] is False
    assert any("utilization" in e for e in congested["errors"])
    assert any("latches" in e for e in congested["errors"])


def test_cdc_and_signoff_gates():
    assert rtl_verify.check_cdc_and_signoff(
        multi_clock=True, has_two_ff_sync=True, drc_errors=0, lvs_errors=0, lint_warnings=0
    )["ok"] is True
    bad = rtl_verify.check_cdc_and_signoff(
        multi_clock=True, has_two_ff_sync=False, drc_errors=1, lvs_errors=2, lint_warnings=3
    )
    assert bad["ok"] is False and len(bad["errors"]) == 4
