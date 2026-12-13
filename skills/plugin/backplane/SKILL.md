---
name: backplane
description: Inspect Backplane, KiCad PCB, RTL/silicon, and embedded firmware hardware projects, verify .fab.json manufacturing specs, and generate matching printable enclosures for SolidCraft and Gantrel Studio. Use when working on electronics, PCBs, schematics, ASIC/FPGA RTL, hardware-software co-design, fab readiness, or when the person says /backplane.
---

# backplane

Work from real measured files and primary datasheets. Never guess pinouts, component packages,
board dimensions, PDK rules, or fab limits. Never place an order, spend money, or install software
without the person's explicit confirmation.

## Steps

1. **Check the project first.** Run `gantrel-backplane inspect <project_dir>` (or MCP tool
   `backplane_inspect`) and read its JSON output:
   - `boards`: measured `Edge.Cuts` width/height/thickness, copper layer count, mounting holes,
     minimum trace width, via drill, and annular ring. Fix every entry in `fixes` (standard fab
     minimums: trace >= 0.127 mm, via drill >= 0.30 mm, annular ring >= 0.15 mm, closed
     `Edge.Cuts`).
   - `fab_checks`: Backplane `.fab.json` validation across `pcb`, `flex`, `hdi`, `aluminum`,
     `copper_core`, `rogers`, `ptfe`, `3dp`, `cnc`, and `sheetmetal`. If a `features.*` field is
     stale relative to the live `.kicad_pcb`, update `.fab.json` from measured geometry.
   - `silicon`: Verilog/SystemVerilog files, Tiny Tapeout `tt_um_*` port checks (`ui_in`, `uo_out`,
     `uio_in`, `uio_out`, `uio_oe`, `ena`, `clk`, `rst_n`), clocked-block non-blocking (`<=`) check,
     and available CLI tools (`verilator`, `yosys`, `iverilog`, `openroad`, `librelane`, `sby`,
     `klayout`, `magic`).
   - `firmware`: detected embedded manifests (`Cargo.toml`, `CMakeLists.txt`, `platformio.ini`,
     `prj.conf`, `Makefile`) and host tools (`probe-rs`, `arm-none-eabi-gcc`, `openocd`).
2. **Research before changing hardware.** For any IC, sensor, connector, PDK, or mechanical fit:
   verify the exact datasheet pinout, absolute maximum ratings, footprint land pattern, and
   mechanical drawing from primary sources (or Backplane's built-in `pcbparts` MCP and vendor docs),
   and cite each source in your notes or design `sources`.
3. **Edit schematics and boards transactionally in Backplane (v0.17+).**
   - Prefer Backplane's single-call `kicad_edit {path, ops, message, save}` over multi-turn
     `kicad_ipc` edits: it auto-locks, runs all board or schematic ops in one commit, refills
     copper zones, saves, and returns the exact ERC/DRC delta.
   - Follow strict gated stages: schematic + decoupling/ESD -> `ERC = 0` -> tight placement ->
     unbroken GND copper zones -> routing + zone refill -> `DRC = 0` and `open_links = 0`.
   - Use Backplane's live `fab-profiles` (base vs extra-cost rules) and `BackplaneWorks/kistack`
     checklists (`schematic`, `layout-placement`, `gerbers`, `bom`) before release.
4. **Verify fab readiness and checkpoint gates.** Run `gantrel-backplane fab-check <project_dir>`
   (`backplane_fab_check`) and `gantrel-backplane gate <checkpoint.json>` (`backplane_gate`). Report
   every failed rule plainly. Never place an order automatically.
5. **Co-design the matching enclosure (when requested).** Run:
   `gantrel-backplane enclosure <project_dir> --clearance 0.5 --wall 2.4 --height 14 --out solid-job/design.json`
   (or MCP tool `backplane_enclosure`). Build and inspect with Backplane's native SolidCraft MCP
   (`solidcraft_batch`, `solidcraft_look`, `solidcraft_summary`, `solidcraft_checkpoint`) or `/solid`
   (`gantrel-solid build --job ./solid-job` and `gantrel-solid measure solid-job/build/part.step`),
   open it in `/studio` (`gantrel-studio --job ./solid-job --detach`), and hand off to `/plan` and
   `/print` when the person wants to print it.
6. **If Backplane binaries are needed.** Run `gantrel-backplane doctor` (or `backplane_doctor`). If
   missing, share the pinned install steps (`gantrel-backplane fetch --yes`) and wait for the
   person's confirmation before fetching.

## Safety rules

- Never edit `.kicad_pcb` or `.kicad_sch` files directly while Backplane KiCad has them open over
  IPC.
- Never place a fab or parts order, spend money, or run an installer script.
- Never start or resume a 3D print without the person's explicit confirmation.
