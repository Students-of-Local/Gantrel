---
name: chip-design-rtl
description: Verify digital RTL, ASIC/FPGA timing, dynamic power, Tiny Tapeout SKY130 utilization, CDC hygiene, and DRC/LVS tapeout signoff gates with deterministic checks. Use when designing Verilog or SystemVerilog blocks, Tiny Tapeout shuttles, OpenLane/LibreLane flows, or formal/cocotb verification plans.
---

# chip-design-rtl

## Goal

Keep digital RTL and open-silicon ASIC/FPGA designs synthesizable, timing-clean, latch-free, and
ready for deterministic verification (Verilator, Yosys, cocotb, SymbiYosys, OpenROAD/LibreLane).

## Inputs

- Target PDK or FPGA family and tile/die budget (for example SkyWater SKY130 Tiny Tapeout `1x1` to `8x2`).
- Target clock period (`clock_period_ns`), measured STA setup/hold slack, and power budget (`budget_mw`).
- RTL source files (`*.v`, `*.sv`), testbenches (`cocotb` / Verilator), and signoff reports (DRC, LVS, lint).

## Steps

1. Research the target PDK and shuttle contract first (SKY130 standard cell library, Tiny Tapeout
   pinout `ui_in`, `uo_out`, `uio_in`, `uio_out`, `uio_oe`, `ena`, `clk`, `rst_n`, clock tree
   constraints). Cite every source and never guess PDK limits.
2. Enforce clean synthesizable RTL: non-blocking assignments (`<=`) in sequential `always_ff` /
   `always @(posedge clk)` blocks, blocking (`=`) with complete defaults in `always_comb`, zero
   inferred latches, and clean `verilator --lint-only -Wall`.
3. Verify timing slack, dynamic power, tile utilization, and signoff gates deterministically using
   the formulas below before claiming a block is ready for hardening or tapeout.
4. Run RTL simulation (`cocotb` + Verilator), formal checks where applicable (`sby`), and post-PnR
   gate-level simulation (`GATES=yes`) plus Magic/KLayout DRC and Netgen LVS.

## Rules and checks

### 1. Static Timing Analysis (STA) and Fmax

- Worst-corner effective period: `T_eff = clock_period_ns - setup_slack_ns`.
- Maximum frequency: `fmax_mhz = 1000.0 / T_eff`.
- Tapeout gate: `setup_slack_ns >= 0` AND `hold_slack_ns >= 0` across all PVT corners.

### 2. CMOS Dynamic Power

- Switching power: `P_mw = alpha * C_pf * (V^2) * f_mhz * 1e-3`, where `alpha` is in `[0, 1]`.
- Pass only when `P_mw <= budget_mw`.

### 3. Tiny Tapeout SKY130 Tile Area and Zero Latches

- Standard SKY130 core area is approximately `18,901.25 um^2` per `1x1` tile (`302,420 um^2` for `8x2`).
- Keep post-synthesis / pre-PnR stdcell utilization at or below `70%` (`0.70`) so routing closes
  without congestion or DRT DRC violations.
- Inferred latches must be `0` (`latches == 0`).

### 4. Clock Domain Crossing (CDC) and Physical Signoff

- Any multi-clock signal crossing requires a 2-FF synchronizer (single-bit control) or an async
  Gray-code FIFO (multi-bit bus).
- Pre-submission signoff requires `0` Verilator `-Wall` lint warnings, `0` DRC errors, and `0` LVS
  mismatches.

## Sources

- IEEE Std 1800 (SystemVerilog) and IEEE Std 1364 (Verilog) synthesizable RTL conventions.
- SkyWater SKY130 Open Source PDK (`google/skywater-pdk`, Apache-2.0) and Tiny Tapeout shuttle
  specifications (`TinyTapeout/tt-support-tools`, Apache-2.0).
- OpenROAD (`The-OpenROAD-Project/OpenROAD`, BSD-3-Clause), OpenLane 2 / LibreLane
  (`chipfoundry/openlane2`, Apache-2.0), Yosys (`YosysHQ/yosys`, ISC), and cocotb (`cocotb/cocotb`,
  BSD-3-Clause).
- Reference SKY130 8x2 hardening workflow: `i2cjak/backplane-inet-mcu` (Apache-2.0).
