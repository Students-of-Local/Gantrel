# Forma parts

[Forma](https://github.com/wrong-nebula/forma) (MIT) is a headless pure-Rust and WebAssembly polyhedral
modeling engine built for AI agents. Gantrel drives the pinned `forma-3d` 0.4.1 WASM runtime (or a native
`forma` binary when installed) through `gantrel-forma` as a fast declarative modeling, zero-GPU preview,
and engineering blueprint path alongside Smoothstone (parameterized recipes) and SolidCraft (analytic
B-rep STEP).

## Install and check

```sh
gantrel-forma doctor --json
gantrel-forma fetch --yes
```

`fetch --yes` downloads `forma-3d-0.4.1.tgz` over HTTPS, verifies its pinned SHA-256, checks every tar
entry for traversal and symlinks, unpacks it into `~/.local/share/gantrel/forma/0.4.1/pkg`, and checks
`--version` with Node.js (>= 18). To use a compiled native Rust binary instead, build from
`wrong-nebula/forma` at commit `53bfeb4e4dca` and set `GANTREL_FORMA=/path/to/forma` or place it in
`~/.local/share/gantrel/forma/0.4.1/forma`.

## Commands

- `gantrel-forma spec [--dialect pipe|compact] [--gbnf]`: prints the compact Forma-Pipe reference or the
  formal GBNF grammar for constrained decoding on small local models (1.7B to 31B).
- `gantrel-forma build [design.forma] --job ./forma-job [--size 512]`: builds millimeter `part.stl`,
  `part.3mf`, `part.step` (faceted planar-face solid), `part.glb` (glTF 2.0 meters via root node scale),
  a 4-view zero-GPU `preview.png`, and a dimensioned millimeter `blueprint.svg` in `<job>/build/`, then
  runs `stone check` and the 220 mm plate check.
- `gantrel-forma measure <file>`: prints millimeter bounding box, volume, and (for `.forma`) Euler genus.
- `gantrel-forma preview <file> --out preview.png [--draw blueprint.svg]`: renders a 4-view studio PNG
  and optional millimeter SVG blueprint. Previewing external `.stl`, `.glb`, or `.obj` files requires a
  native `forma` binary (the WASM runtime has no host filesystem access).

## Safety and limits

- Model-written `.forma` scripts are limited to 1 MB UTF-8 with no null bytes, and `load()`/`import()`
  calls are refused before evaluation.
- `--job` must stay inside the working folder with no `..` or symlinks; outputs are staged in a private
  `0700` directory and atomically swapped in.
- Forma exports faceted planar-face STEP (no analytic cylinders or NURBS). Use `gantrel-solid` when
  analytic B-rep STEP is required for CNC or injection molding.

## MCP tools

`gantrel-mcp` exposes `forma_spec`, `forma_build`, `forma_measure`, and `forma_preview` (returns the
4-view PNG directly as an MCP `Image`). Each call runs with `LOCAL_STUDIO_ASK*` stripped, MCP file
checks, and a 50 s limit. None of them touch a printer.
