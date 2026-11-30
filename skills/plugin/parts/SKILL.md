---
name: parts
description: Look up real KiCad 3D electronic component dimensions, DFM panel cutouts, and .kicad_pcb component matches from the pinned codepawl/kicad-3d-glb library (1,449 parts, CC-BY-SA-4.0), and preview 3D GLB overlays inside Gantrel Studio. Use when sizing an enclosure, panel cutout, standoff height, or PCB fit, or when the person says /parts.
---

# parts

Never guess the size of a USB-C port, RJ45 jack, RF module, switch, display, relay, heatsink, or
battery holder. Look up real measured dimensions in the pinned KiCad 3D electronics library
(`codepawl/kicad-3d-glb`, 1,449 parts, CC-BY-SA-4.0) and cite them in every CAD design.

## Steps

1. **Check the local cache first.** Call `parts_doctor` (or run `gantrel-parts doctor --json`).
   - If `"ok": false`, tell the person the catalog is not downloaded yet and show the exact command
     `gantrel-parts fetch --yes` (1.76 MB `metadata.jsonl`, SHA256 verified). Stop and wait for
     their confirmation before downloading anything.
2. **Search or match a PCB.**
   - By component name or envelope: call `parts_search` (or `gantrel-parts search "<query>" --json`)
     with optional `--kind` (`connector`, `ic-package`, `switch`, `relay`, `display`,
     `battery-holder`, `rf-module`, `buzzer`, `heatsink`, `sensor`, `module`), `--package`, or
     `--max-x`/`--max-y`/`--max-z`.
   - From a KiCad board: call `parts_match_pcb` (or `gantrel-parts match-pcb <board.kicad_pcb>`) to
     match footprints to exact 3D parts, compute top/bottom heights, `recommended_min_internal_height_mm`,
     and panel cutout dimensions for every connector.
3. **Get exact cutouts and citation.** Call `parts_show <part_id>` (or
   `gantrel-parts show <part_id> --process fdm --fit clearance --json`).
   - Axis convention: `size_mm` is glTF Y-up `[width_x_mm, height_y_mm, depth_z_mm]`; in Z-up CAD
     (SolidCraft and Gantrel Studio), `cad_zup_mm` is `[X=width, Y=depth, Z=height]`.
   - Copy `cutout.citation` verbatim into your SolidCraft `design.json` `"sources"` list.
4. **Preview in 3D inside Gantrel Studio (optional).**
   - Stage one part with `parts_place` (or `gantrel-parts place <part_id> --job ./solid-job --x ... --y ... --z ... --rz ... --label J1`)
     or an entire board with `gantrel-parts place-pcb <board.kicad_pcb> --job ./solid-job --z <pcb_top_mm>`.
   - If `"glb_cached": false`, ask the person before running the printed `gantrel-parts fetch --yes --id <part_id> --tier engine`
     command (plain glTF 2.0, zero external decoders).
   - Open Studio with `gantrel-studio --job ./solid-job --detach` to inspect clearances visually.
   - Remove any staged part with `parts_unplace` (or `gantrel-parts unplace <label> --job ./solid-job`).

## Rules

- Never run `gantrel-parts fetch --yes` without the person's confirmation.
- Keep the CC-BY-SA-4.0 attribution (`KiCad 3D Model Library, KiCad Librarians and contributors, CC BY-SA 4.0; packed by CodePawl`) whenever citing or exporting assets derived from the catalog.
- Never start a 3D print or place a fab order from this workflow.
