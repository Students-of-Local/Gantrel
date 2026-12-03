---
name: forma
description: Design watertight 3D printable parts in Forma-Pipe (pure-Rust / WASM) with millimeter STL, 3MF, faceted STEP, GLB, zero-GPU 4-view PNG previews, and dimensioned SVG blueprints. Use when someone wants fast declarative CSG, beveled hollow enclosures, helical screw threads, lofts, extruded text, batch hole patterns, a zero-GPU preview or 2D blueprint, or says /forma.
---

# forma

All dimensions are in millimeters (Z-up, floor at `z0=0` so parts sit flat on the print bed).
`gantrel-forma build` converts Forma's raw millimeter coordinates to valid millimeter STL, 3MF, faceted
STEP, SVG blueprint labels, and meter-scaled glTF 2.0 GLB.

## Steps

1. Research real mating dimensions first (bearings, screws, boards, phones) and add FDM print clearances:
   0.3 mm extra diameter for clearance holes and shafts, 0.5 mm per side for board or enclosure openings.
2. Write the design to `forma-job/design.forma` (plain Forma-Pipe; never call `load()` or `import()`):
   ```sh
   mkdir -p forma-job && cat > forma-job/design.forma <<'EOF'
   ...
   EOF
   ```
3. Run `gantrel-forma build --job ./forma-job` and read the JSON result:
   - `"ok": true`: verify `size_mm`, `genus` (number of through-holes/handles), and inspect `preview.png`.
   - `"fixes"`: update `design.forma` as each fix says and build again.
   - Stop and ask the person when a fix would change a size they asked for, or after three identical failures.
4. Run `gantrel-forma measure forma-job/build/part.stl` (or inspect `forma-job/build/preview.png` and
   `forma-job/build/blueprint.svg`) to confirm every dimension is within 0.1 mm of the request.
5. Run `gantrel-studio --job ./forma-job --detach` once if installed, and include the printed Studio link.
6. Report the final size, `genus`, files in `forma-job/build/` (`part.stl`, `part.3mf`, `part.step`,
   `part.glb`, `preview.png`, `blueprint.svg`), and any assumptions or clearances used.

If `gantrel-forma` is not installed or `forma` is missing, tell the person to run `gantrel-forma doctor`
and stop. Never run `gantrel-forma fetch --yes` or install software without the person's explicit yes.
When analytic NURBS STEP is required for CNC or injection molding, use `/solid` (SolidCraft) instead;
Forma exports faceted planar-face STEP.

## Forma-Pipe quick reference

Run `gantrel-forma spec` for the full syntax reference or `gantrel-forma spec --gbnf` for the GBNF
grammar. Key rules: make through-cutters taller than the target plate, overlap joined solids by 0.2 to
0.5 mm before `add()`, apply `bevel(vertical, ...)` before `shell(...)`, and batch hole patterns with
`cut(cyl(r, h), at=[(x1, y1, z), ...])`.

## Worked millimeter designs

### 5-hole mounting plate (80 x 40 x 5 mm, genus 5)
```forma
# 80 x 40 x 5 mm mounting plate with 10 mm center bore and four 4.4 mm M4 clearance holes.
plate = box(80, 40, 5, z0=0)
  | cut(cyl(5.0, 10), at=[(0, 0, 2.5)])
  | cut(cyl(2.2, 10), at=[(-30, -12, 2.5), (-30, 12, 2.5), (30, -12, 2.5), (30, 12, 2.5)])
```

### Beveled hollow enclosure (60 x 40 x 24 mm, 2.4 mm walls)
```forma
# 60 x 40 x 24 mm beveled hollow enclosure with 2.4 mm walls and open top.
enclosure = box(60, 40, 24, z0=0)
  | bevel(vertical, 3.0, segs=3)
  | shell(2.4, open_top=true)
```

### Helical threaded hex knob (M10-scale, 2 mm pitch)
```forma
# 16 mm hex knob with 10 mm helical threaded shank (2 mm pitch, 6 turns).
head = cyl(9.0, 5.0, segs=6, z0=0)
shank = thread(4.2, 5.0, 2.0, 6) | align_z0(4.6)
bolt = head | add(shank)
```
