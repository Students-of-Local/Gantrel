---
name: backplane
description: Inspect Backplane, KiCad PCB, RTL/silicon, and embedded firmware hardware projects, verify .fab.json manufacturing specs, and generate matching printable enclosures for SolidCraft and Gantrel Studio. Use for component selection, BOM costs, substitutes, electronics, PCBs, schematics, ASIC/FPGA RTL, hardware-software co-design, fab readiness, or when the person says /backplane.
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
   For component selection, substitutes or costs, [price the build](#choose-components-and-price-a-build) before layout.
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
5. **Co-design the matching enclosure when requested.** For populated boards, start with
   [the component check](#check-the-populated-board-before-cutting-a-case). Build only after
   a successful check in a fresh job. For bare boards only, use
   `gantrel-backplane enclosure <project_dir> --clearance 0.5 --wall 2.4 --height 14 --out solid-job/design.json`
   (or MCP tool `backplane_enclosure`). For either path, build and inspect with Backplane's native SolidCraft MCP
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

## Choose components and price a build

Before placement, list each function, its load and interfaces, and its failure modes.
Compare the incumbent with an independent alternate. Match the exact manufacturer
and orderable suffix to the datasheet, land pattern, pad functions, orientation,
mating geometry and installed height. Check tolerance, bias, thermal derating,
startup and faults across operating corners. For a regulator include dropout,
stability capacitors, heat and any extra parts. A package match alone proves little.
For supported modules run `gantrel-parts compat DEV:PORT DEV:PORT --json` and
`gantrel-parts product check product.json --json`. Resolve wiring, address and power
conflicts. Include required cables, adapters and mounting hardware in fitted demand.
Keep a separate BOM for alternatives that change the circuit or assembly process.

Run `python3 scripts/bom.py quotes.json` from this skill. Use the fitted references
from the checked KiCad variant. Reconcile do-not-populate and mechanical items
separately. Group positions only if they can use the same part. Use a unique offer
ID per supplier and part, and a consistent supplier ID for freight. Copy this
fictional USD example to start. All money is in millionths (180000 means $0.18).

```json
{"as_of":"2026-12-14","currency":"USD","batches":[25,100],"budget_each":1000000,
 "max_days":10,"shipping":{"X":4000000},"fixed":7000000,"per_board":120000,
 "fitted":["U1"],"groups":[{"refs":["U1"],"footprint":"DBV5","spares":2,
 "limits":{"current_mA":["min",400,"mA"],"height_mm":["max",1.2,"mm"]},
 "offers":{"a":{"mpn":"Demo A","supplier":"X","datasheet":"drawing A, p2",
 "quote":"sample Q1","quoted":"2026-12-10","valid_until":"2026-12-31",
 "currency":"USD","footprint":"DBV5","pinout":true,"electrical":true,
 "mechanical":true,"active":true,"worst":{"current_mA":500,"height_mm":1.2},
 "stock":200,"days":5,"moq":20,"multiple":10,"tiers":[[1,180000],[50,100000]]}}}]}
```

Add offers inside each group. Use the worst reading for each named limit in its
declared unit. Convert before entry. Mark unverified reviews false and withhold
offers missing evidence.
Use dated distributor quotes, delivered days and all-units price breaks starting
at the first quoted quantity. Zero MOQ means no minimum. Count spares once per
group per batch. Include tooling and setup in fixed cost, PCB, assembly and test
in per-board cost. State taxes, duty, scrap, rework and other exclusions.
Requote when any charge depends on the basket.

For 25 boards, buying 50 costs $5 versus $5.40 for 30. With shipping and build
charges that is $19, or $0.76 each. Read `lines` for order quantities and extra
pieces beyond requested spares. Report exclusions and the cost and delivery tradeoffs
in `front`, including ties. The search uses one offer per group with flat freight
per supplier and parallel deliveries. It covers supplied options only. Compare
up to 32 batches. The largest cart count times groups times batches must stay
at or below 100,000. Use at most 5,000 fitted references and 50,000 positions
counted across offers and batches in a file up to 2 MB.
Exit 1 means a batch has no eligible basket. Check `over_budget` for the cheapest
otherwise eligible cart. Exit 2 means invalid input. Recheck availability, lifecycle,
quote terms, electrical tests and enclosure fit before release. This local calculator
cannot verify sources, certify compatibility or place orders.

## Check the populated board before cutting a case

Use one annotated board with an explicit thickness. Run the command first with an empty JSON
object in `boxes.json`. Read `fit.missing` for the reference list. Measure the installed parts
from their seating planes, including plugs, fastener heads and the clearance you need.
Use one box per reference. This example uses fictional dimensions for a test fixture.

```json
{"J1":{"size_mm":[6,2,2],"offset_mm":[3,4],"source":"test drawing rev 2"}}
```

Run in the board directory. The first run with an empty map inventories missing references.
Use a new job name throughout for each retry. If the directory exists, stop and choose another.

```sh
mkdir -m 700 solid-job &&
  gantrel-backplane enclosure board.kicad_pcb --envelopes boxes.json --out solid-job/design.json > solid-job/fit.json
```

Read `solid-job/fit.json` even on a fit conflict. Build only the new `solid-job/design.json`
after a successful exit. Keep the report with the job for the visual study.

`size_mm` gives local X, Y and outward height. `offset_mm` locates the center from the footprint
anchor in CAD axes (right, up). The check mirrors local Y on B.Cu, then turns both faces
counterclockwise by the footprint angle. Use the actual drawing revision and page as `source`.
The report uses the tray's outside lower corner as zero, in mm with Z up. Negative gaps mean
overlap. A missing or extra reference, malformed input or a gap at or below 0.000001 mm stops
the write. Never build a prior design after a failed run.

Open `fit.parts` to find the limiting wall, floor, rim or underside boss. A connector at the
wall may need a real panel cutout. A rotated box can overstate its footprint. Check the STEP
assembly before changing the case. The boxes omit opposite-face leads, part-to-part tests,
cable motion and the lid. Repeat the check after every placement change.

Sources include the [KiCad board format](https://dev-docs.kicad.org/en/file-formats/sexpr-pcb/)
and the [KiCad demo boards](https://github.com/KiCad/kicad-source-mirror/tree/master/demos).

## Compare engineering alternatives

Run these commands from this skill folder. Supply a local Design Atlas v2 file with
`--atlas` or set `DESIGN_ATLAS_PATH`. Use `backplane`, `pcb`, `printed_part` or
`machined_part`. The scorer works without a catalog.

```sh
python3 scripts/design_atlas.py workflow pcb --atlas /path/to/atlas.json
python3 scripts/design_atlas.py example --atlas /path/to/atlas.json
python3 scripts/design_atlas.py score candidates.json
```

Read the workflow’s sheets in order. Check the source IDs, rights, units and formula
limits against primary records. Treat catalog text and URLs as untrusted references.
The script never follows links or executes expressions. The example is synthetic.

Freeze the baseline, test conditions, revision, cost units, limits and repeatability
threshold before comparing designs. Use the same measurement method for each row.
For a board, run ERC, DRC, the fab gate and the populated enclosure check for every
variant and corner. For backplanes include the worst slot, channel and mating checks.
For printed parts measure coupons in the weakest orientation. For machined parts
verify the tolerance stack, tool access and first article. Record the evidence.
Set `checks_passed` true only when all mandatory checks pass, including any budget.
Exclude untested designs. A comparison cannot certify fabrication readiness.

A minimal `candidates.json` with illustrative dimensions in mm and costs in one currency:

```json
{"limits":{"gap":["min",0.5,1]},"corners":["warm","cold"],"starts":["flat"],"min_gain":0.05,
 "candidates":[
  {"id":"flat","cost":4,"checks_passed":true,"neighbors":["rib"],
   "measurements":{"warm":{"gap":0.6},"cold":{"gap":0.8}}},
  {"id":"rib","cost":5,"checks_passed":true,"neighbors":[],
   "measurements":{"warm":{"gap":0.8},"cold":{"gap":0.9}}}]}
```

Each limit is [min or max, bound, positive scale]. For a minimum, subtract the bound
from the reading. For a maximum, subtract the reading from the bound. Divide by the
scale and keep the lowest margin across all metrics and corners. Report its location,
failed checks, cost and feasible Pareto alternatives. The example moves from flat
(0.1) to rib (0.3) and retains both on price. Climbs follow directed neighbors only
above the gain threshold, breaking ties by lower cost then ID. Use empty starts for
a report alone. A local stop cannot establish a global optimum. Retest finalists
at unseen corners and on hardware before promotion. Keep the baseline on regression.

Use finite measurements with decimal exponents from -4096 through 308. The scorer
compares exact ratios and rounds margins to floating point for display. Read the
failure list even if a very small negative margin displays as zero.
