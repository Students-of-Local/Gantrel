"""Deterministic pure-stdlib RTL / open-silicon verifier for skills/runtime/chip-design-rtl.

Zero network, subprocess, or third-party dependencies. Verifies timing closure (setup/hold slack
and Fmax), CMOS dynamic power budgets, Tiny Tapeout SKY130 tile area/utilization and zero-latch
rules, and CDC / physical signoff gates.
"""

from __future__ import annotations

from typing import Any

# Tiny Tapeout SKY130 standard tile core area: ~18,901.25 um^2 per 1x1 tile (302,420 um^2 for 8x2).
SKY130_TT_TILE_CORE_UM2 = 18901.25


def check_timing_budget(
    *,
    clock_period_ns: float,
    setup_slack_ns: float,
    hold_slack_ns: float,
) -> dict[str, Any]:
    """Check multi-corner STA setup/hold slack and compute worst-corner Fmax (MHz)."""
    errors: list[str] = []
    if clock_period_ns <= 0:
        return {"ok": False, "fmax_mhz": None, "errors": ["clock_period_ns must be > 0"]}
    eff_period_ns = clock_period_ns - setup_slack_ns
    if eff_period_ns <= 0:
        return {"ok": False, "fmax_mhz": None, "errors": ["effective clock period (T_clk - setup_slack) <= 0"]}
    fmax_mhz = round(1000.0 / eff_period_ns, 3)
    target_mhz = round(1000.0 / clock_period_ns, 3)
    if setup_slack_ns < 0:
        errors.append(f"setup timing violation: slack {setup_slack_ns} ns < 0")
    if hold_slack_ns < 0:
        errors.append(f"hold timing violation: slack {hold_slack_ns} ns < 0")
    return {
        "ok": not errors,
        "target_mhz": target_mhz,
        "fmax_mhz": fmax_mhz,
        "setup_slack_ns": setup_slack_ns,
        "hold_slack_ns": hold_slack_ns,
        "errors": errors,
    }


def check_dynamic_power(
    *,
    activity_factor: float,
    capacitance_pf: float,
    voltage_v: float,
    freq_mhz: float,
    budget_mw: float,
) -> dict[str, Any]:
    """Compute CMOS dynamic power P = alpha * C * V^2 * f (mW) and check against budget."""
    if not (0.0 <= activity_factor <= 1.0):
        return {"ok": False, "power_mw": None, "errors": ["activity_factor must be in [0, 1]"]}
    if capacitance_pf < 0 or voltage_v <= 0 or freq_mhz < 0 or budget_mw <= 0:
        return {"ok": False, "power_mw": None, "errors": ["capacitance, voltage, freq, and budget must be positive"]}
    # C [pF] = 1e-12 F, f [MHz] = 1e6 Hz => C*f [uF/s], * V^2 [uW], / 1000 => [mW]
    power_mw = round(activity_factor * capacitance_pf * (voltage_v ** 2) * freq_mhz * 1e-3, 4)
    errors = [] if power_mw <= budget_mw else [f"dynamic power {power_mw} mW exceeds budget {budget_mw} mW"]
    return {"ok": not errors, "power_mw": power_mw, "budget_mw": budget_mw, "errors": errors}


def check_tiny_tapeout_tile(
    *,
    stdcell_area_um2: float,
    tiles_x: int,
    tiles_y: int,
    max_utilization: float = 0.70,
    latches: int = 0,
) -> dict[str, Any]:
    """Check SKY130 Tiny Tapeout tile core utilization and zero-latch discipline."""
    errors: list[str] = []
    if tiles_x < 1 or tiles_y < 1 or stdcell_area_um2 < 0 or not (0.0 < max_utilization <= 1.0):
        return {"ok": False, "utilization": None, "errors": ["invalid tile geometry or area parameter"]}
    core_area_um2 = round(tiles_x * tiles_y * SKY130_TT_TILE_CORE_UM2, 2)
    utilization = round(stdcell_area_um2 / core_area_um2, 4)
    if utilization > max_utilization:
        errors.append(
            f"stdcell utilization {utilization:.2%} exceeds routable cap {max_utilization:.0%} "
            f"({stdcell_area_um2:.1f} / {core_area_um2:.1f} um^2)"
        )
    if latches > 0:
        errors.append(f"unintended inferred latches detected ({latches}); require 0 latches")
    return {
        "ok": not errors,
        "tiles": f"{tiles_x}x{tiles_y}",
        "core_area_um2": core_area_um2,
        "utilization": utilization,
        "latches": latches,
        "errors": errors,
    }


def check_cdc_and_signoff(
    *,
    multi_clock: bool,
    has_two_ff_sync: bool,
    drc_errors: int,
    lvs_errors: int,
    lint_warnings: int = 0,
) -> dict[str, Any]:
    """Enforce CDC synchronization, clean Verilator lint, and zero DRC/LVS signoff before tapeout."""
    errors: list[str] = []
    if multi_clock and not has_two_ff_sync:
        errors.append("multi-clock crossing requires a 2-FF synchronizer or async Gray-code FIFO")
    if drc_errors != 0:
        errors.append(f"DRC signoff failed with {drc_errors} error(s); require 0")
    if lvs_errors != 0:
        errors.append(f"LVS signoff failed with {lvs_errors} mismatch(es); require 0")
    if lint_warnings != 0:
        errors.append(f"RTL lint reported {lint_warnings} warning(s); require 0 under Verilator -Wall")
    return {"ok": not errors, "errors": errors}
