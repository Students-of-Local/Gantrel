# Engineering expansion and primary references

Gantrel starts with 3D printing and expands across the full hardware and systems engineering stack:
electrical engineering, computer science and embedded firmware, chip design and open silicon,
product design and mechanical engineering, simulation, and primary-source autoresearch.

Every discipline follows the same rules in [DIRECTION.md](DIRECTION.md) and [STACK.md](STACK.md):
local-first compute via Fonsviva, deterministic checks before claims, strict MIT/Apache/BSD/LGPL vs
separate-process GPL/AGPL licensing, and skill distillation down to small local models (1.7B to
31B) tested on held-out evals.

## Disciplines and verified open-source toolchains

### 1. Electrical engineering (PCB, schematic, analog, power, EMC)

- **Workspace and IPC bridge:** [Backplane](https://github.com/BackplaneWorks/Backplane) (MIT),
  integrated via `gantrel-backplane` ([BACKPLANE.md](BACKPLANE.md)).
- **Schematic and PCB EDA:** [KiCad](https://www.kicad.org/) (`kicad-cli`, GPL-3.0, separate
  unmodified process) and optional [Backplane KiCad](https://github.com/BackplaneWorks/Backplane_KiCad)
  (GPL-3.0, separate unmodified process; never linked or bundled).
- **Circuit and EM simulation:** [ngspice](https://ngspice.sourceforge.io/) (BSD-3-Clause, separate
  process) for SPICE transient/AC/DC analysis; [openEMS](https://github.com/thliebig/openEMS)
  (GPL-3.0, separate process) for FDTD RF/antenna and trace EM checks.
- **Built-in Gantrel checks today:** `gantrel-backplane inspect` and `fab-check` (KiCad
  `.kicad_pcb` S-expression parsing, `Edge.Cuts`, layers, mounting holes, trace/via/annular-ring
  DFM, `.fab.json` validation) plus `skills/runtime/pcb-kicad-dfm/` and `pcb_verify.py`.

### 2. Chip design and open silicon (ASIC, FPGA, RTL, formal)

- **RTL synthesis and linting:** [Yosys](https://github.com/YosysHQ/yosys) (ISC),
  [Verilator](https://github.com/verilator/verilator) (LGPL-3.0 / Artistic-2.0, separate process),
  [Icarus Verilog](https://github.com/steveicarus/iverilog) (GPL-2.0, separate process).
- **Verification and HDL:** [cocotb](https://github.com/cocotb/cocotb) (BSD-3-Clause) Python
  testbenches, [Amaranth](https://github.com/amaranth-lang/amaranth) (BSD-2-Clause) Python HDL,
  SymbiYosys (`sby`, ISC) + SMT solvers for formal proofs.
- **RTL-to-GDSII and physical signoff:** [OpenROAD](https://github.com/The-OpenROAD-Project/OpenROAD)
  (BSD-3-Clause), [OpenLane 2 / LibreLane](https://github.com/chipfoundry/openlane2) (Apache-2.0),
  [Tiny Tapeout](https://github.com/TinyTapeout/tt-support-tools) (Apache-2.0),
  [KLayout](https://github.com/KLayout/klayout) (GPL-3.0, separate process),
  [Magic](http://opencircuitdesign.com/magic/) (MIT/BSD-style, separate process), and the open
  [SkyWater SKY130 PDK](https://github.com/google/skywater-pdk) (Apache-2.0).
- **Built-in Gantrel checks today:** `gantrel-backplane inspect` RTL/Tiny Tapeout static checks
  (`tt_um_*` port contract, clocked-block assignment hygiene, tool discovery) plus
  `skills/runtime/chip-design-rtl/` and `rtl_verify.py`.

### 3. Computer science and embedded firmware

- **Embedded build, debug, and flash:** [probe-rs](https://github.com/probe-rs/probe-rs)
  (Apache-2.0) for ARM SWD / RISC-V JTAG debugging, Rust `no_std` / `Cargo.toml`, C/C++ CMake,
  PlatformIO (Apache-2.0), and Zephyr RTOS (Apache-2.0).
- **Hardware-software co-design:** keep pin maps, peripheral register layouts, DMA/IRQ channels,
  and power-budget assumptions tied to the schematic/RTL source of truth so firmware builds never
  drift from board or chip revisions.
- **Built-in Gantrel checks today:** `gantrel-backplane inspect` firmware manifest and toolchain
  detection (`Cargo.toml`, `CMakeLists.txt`, `platformio.ini`, `prj.conf`, `Makefile`, `probe-rs`,
  `arm-none-eabi-gcc`, `riscv64-unknown-elf-gcc`, `openocd`).

### 4. Product design, mechanical engineering, and architecture

- **Parametric CAD and mesh checks:** [SolidCraft](https://github.com/tangency-labs/solidcraft)
  (`gantrel-solid`), [smoothstone](https://github.com/Students-of-Local/smoothstone) (`/gantrel`),
  [build123d](https://github.com/gumyr/build123d) (Apache-2.0),
  [CadQuery](https://github.com/CadQuery/cadquery) (Apache-2.0), and
  [FreeCAD](https://www.freecad.org/) (LGPL-2.0+, separate process).
- **Electro-mechanical co-design:** `gantrel-backplane enclosure` reads live `.kicad_pcb` board
  dimensions and mounting holes and outputs a SolidCraft `design.json` with board clearance and
  aligned mounting standoffs, feeding directly into `gantrel-solid build`, `gantrel-studio`,
  `gantrel-printer plan`, and `gantrel-printer`.
- **Built-in runtime DFM skills today:** `parametric-cad-dfm`, `dfm-accommodation`,
  `mechanical-tolerance-dfm`, `pcb-kicad-dfm`, `architecture-home-design`, and `chip-design-rtl`.

## Autoresearch and primary references

Before designing or modifying any engineering artifact, models must research primary sources and
record citations alongside the artifact (never invent dimensions, pinouts, ratings, or process
limits):

| Domain | Required primary references |
|---|---|
| Electrical / PCB | Official component datasheets (pinout, absolute max ratings, land pattern), IPC-2221 trace width, fab capability tables (min trace/space, via drill, annular ring, edge clearance) |
| Chip / Silicon | Foundry PDK rules (SkyWater SKY130 / GF180MCU), IEEE 1800 SystemVerilog / IEEE 1364 Verilog standards, Tiny Tapeout shuttle datasheet and pinout contract, OpenROAD/LibreLane STA and DRC/LVS signoff reports |
| Embedded / CS | MCU reference manual and errata, bus specs (I2C, SPI, USB, CAN, SWD), peripheral register maps, RTOS/HAL API docs |
| Mechanical / Product | ISO 273 fastener clearance holes, ISO 286 limits and fits, ASME Y14.5 GD&T, manufacturer mechanical drawings, sheet-metal K-factor and bend radius tables, material TDS |
| Architecture / Codes | Applicable building codes (IRC / IBC), structural span tables, MEP sizing standards |

### Reference open-source projects studied

- [BackplaneWorks/Backplane](https://github.com/BackplaneWorks/Backplane) (MIT): agentic hardware
  workspace, `.fab.json` manufacturing specs, KiCad IPC architecture, bundled skills.
- [BackplaneWorks/kistack](https://github.com/BackplaneWorks/kistack) (MIT): human-written KiCad
  schematic, layout, BOM, and Gerber review skills.
- [i2cjak/backplane-inet-mcu](https://github.com/i2cjak/backplane-inet-mcu) (Apache-2.0): end-to-end
  Tiny Tapeout SKY130 8x2 ASIC hardened with LibreLane, Verilator/cocotb, SymbiYosys SMT proofs,
  and gate-level Icarus simulation.
- [tangency-labs/solidcraft](https://github.com/tangency-labs/solidcraft) (MIT OR Apache-2.0):
  headless Rust parametric CAD CLI.
- [TinyTapeout/tt-support-tools](https://github.com/TinyTapeout/tt-support-tools) (Apache-2.0):
  open silicon multi-project wafer shuttle tooling and prechecks.
