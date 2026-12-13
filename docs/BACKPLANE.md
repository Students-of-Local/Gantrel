# Backplane hardware integration

[Backplane](https://github.com/BackplaneWorks/Backplane) is an MIT-licensed Rust workspace for
agentic hardware development (KiCad PCBs and schematics, `.fab.json` manufacturing specs, STEP
rendering, and mechanical CAD). `gantrel-backplane` integrates Backplane into Gantrel as a separate
program alongside SolidCraft (`gantrel-solid`) and smoothstone (`/gantrel`).

Pinned release: Backplane `v0.17.1`, commit `35db4b711ffd21be10ebaa133d2ba2290cfb3cd6`. Platform
assets and SHA-256 digests live in `src/gantrel_backplane/pin.py` and are checked against the
release's `SHA256SUMS` in `tests/backplane/test_backplane_fetch.py`.

## Licensing boundary

Backplane itself is MIT-licensed. Its optional KiCad fork (`Backplane_KiCad`) retains KiCad's
GPL-3.0 license and is never linked or bundled by Gantrel; when KiCad is installed, Gantrel talks to
it or `backplane-hub` strictly as separate processes (see [STACK.md](STACK.md)).

## Install and doctor

    gantrel-backplane doctor [--json]

searches `GANTREL_BACKPLANE`, `PATH` (preferring the pinned `0.17.1` binary),
`~/.local/share/gantrel/backplane/0.17.1/`, `~/.local/share/backplane/CURRENT/`, and `PATH` at any
version. It also reports whether `backplane` (guard CLI) and `kicad-cli` are present. When
`backplane-hub` is missing, it prints the pinned archive URL and SHA-256 without installing
anything.

    gantrel-backplane fetch --yes

on Linux (`x86_64`, `aarch64`) and macOS (`aarch64`) downloads the pinned release tarball, verifies
its SHA-256 against both `pin.py` and the release's `SHA256SUMS`, unpacks only `backplane-hub` and
`backplane` into `~/.local/share/gantrel/backplane/0.17.1/`, and verifies `backplane-hub --version`.
It never runs `install.sh`, never asks for `sudo`, and never enables desktop telemetry. Without
`--yes` it exits 2 and downloads nothing.

## Project inspection, fab checks, and PCB-to-enclosure handoff

These commands use the Python standard library only and work offline even when Backplane or KiCad is
not installed:

    gantrel-backplane inspect <project_dir>

discovers KiCad PCBs (`.kicad_pcb`), schematics (`.kicad_sch`), STEP models (`*.step`), Backplane
`.fab.json` specs, RTL/silicon sources (`*.v`, `*.sv`, `info.yaml`, `*.sby`), and embedded firmware
manifests (`Cargo.toml`, `CMakeLists.txt`, `platformio.ini`, `prj.conf`, `Makefile`). It parses
`.kicad_pcb` S-expressions for `Edge.Cuts` dimensions, copper layers, mounting holes, minimum trace
width, via drill, and annular ring (checked against standard 0.127 mm / 0.30 mm / 0.15 mm fab
minimums), validates Tiny Tapeout `tt_um_*` port contracts and clocked-block assignment hygiene, and
lists installed silicon/firmware CLI toolchains.

    gantrel-backplane fab-check <file_or_dir>

validates `.fab.json` files across Backplane's fab kinds (`pcb`, `flex`, `hdi`, `aluminum`,
`copper_core`, `rogers`, `ptfe`, `3dp`, `cnc`, `sheetmetal`), blocks path-escaping `source` entries,
and cross-checks measured `features.width_mm`, `height_mm`, and `min_drill_mm` against the live
`.kicad_pcb` to catch stale specs before ordering. Read-only: never places an order or spends money.

    gantrel-backplane enclosure <pcb_or_project_dir> --out solid-job/design.json

reads the measured board `Edge.Cuts` outline, thickness, and mounting-hole coordinates directly from
`.kicad_pcb` (converting KiCad's Y-down coordinates into right-handed CAD +Y-up coordinates) and
writes a single-body SolidCraft `design.json` (`solid.box` + `solid.shell` + joined standoffs via
`solid.combine`, ready for `gantrel-solid build` and `gantrel-studio`) with board clearance
(default 0.5 mm per side), walls (default 2.4 mm), mounting standoffs aligned to each PCB hole, and
source citations. Output paths outside the working folder, containing `..`, or traversing/targeting
symlinks are refused (exit 2).

## Checkpoint-driven hardware design loop

Use Backplane and KiCad in strict gated stages so layout errors never compound into unroutable boards or broken enclosures:

1. **Schematic & pinout verification:** Capture schematic nets, explicit `PWR_FLAG` / power drivers, decoupling (`100 nF` adjacent to IC power pins), and ESD TVS diodes at external connectors. Cross-check pinouts against datasheets.
2. **ERC = 0 gate:** Run KiCad ERC before placing a single footprint on the board. Zero unresolved ERC errors.
3. **Tight placement (minimize ratsnest):** Place connectors, mounting holes, and hot switching loops first; cluster bypass caps and pull-ups at their target pins to minimize crossing airwires and open links.
4. **Copper zones & ground pour:** Define board outline, keepouts, and unbroken GND reference plane(s) (`L2` on 4-layer stackups) before final trace routing.
5. **Trace routing & refill:** Route critical clocks, differential pairs, and power rails cleanly without crossing ground-plane splits; refill all copper zones.
6. **DRC = 0 & Open Links = 0 gate:** Run KiCad DRC and confirm zero DRC errors and zero unrouted open links (`open_links == 0`), plus `.fab.json` shop minimums (`trace >= 0.127 mm`, `space >= 0.127 mm`, `via_drill >= 0.30 mm`, `copper_to_edge >= 0.30 mm`).
7. **3D STEP & SolidCraft enclosure clearance check:** Export the board STEP and verify mechanical clearance against the SolidCraft / smoothstone enclosure before ordering Gerbers.

Verify a checkpoint JSON report mechanically with:

    gantrel-backplane gate checkpoint.json

Example `checkpoint.json`:

```json
{
  "erc_errors": 0,
  "drc_errors": 0,
  "open_links": 0,
  "copper_zones_filled": true,
  "enclosure_clearance_mm": 1.2,
  "min_clearance_mm": 0.5,
  "fab": {
    "trace_mm": 0.15,
    "space_mm": 0.15,
    "via_drill_mm": 0.3,
    "copper_to_edge_mm": 0.35
  }
}
```

`gantrel-backplane gate` exits `0` with `{"ok": true, "verdict": "PASS", ...}` only when every required gate passes; any non-zero ERC/DRC/open-link count, unfilled zone, fab violation, insufficient enclosure clearance, or symlinked input exits `1`.
