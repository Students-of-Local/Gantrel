# Open-source stack

Most of this is planned. three.js is in use now, in Gantrel Studio, and SolidCraft's CLI in `gantrel-solid`. This is the list of existing projects Gantrel v0 plans to assemble, in build order, with each license and how Gantrel uses it. Gantrel's own code stays MIT.

| Build | Part | License | How Gantrel uses it |
|---|---|---|---|
| 1 | [t3code](https://github.com/pingdotgg/t3code) | MIT | Forked for the desktop app, projects, threads and provider layer. Upstream isn't taking big features, so Gantrel keeps a fork and rebases. |
| 1 | [Local Studio](https://github.com/Students-of-Local/local-studio) | MIT | A native local-LLM workspace (GTK4 and libadwaita on Linux, SwiftUI on macOS) on the Eukhe core. Gantrel ships first as its plugin, and Gantrel Studio opens in its browser panel. |
| 1 | [Backplane](https://github.com/BackplaneWorks/Backplane) | MIT | In use: `gantrel-backplane` manages the pinned v0.17.1 `backplane-hub` and `backplane` binaries as separate processes ([BACKPLANE.md](BACKPLANE.md)) for agentic hardware workflows (KiCad `kicad_edit` board/schematic co-design, SolidCraft MCP, `.fab.json` specs, checkpoint gates, rendering). Its KiCad fork keeps KiCad's license (GPL-3.0) and is never linked or bundled. |
| 2 | [build123d](https://github.com/gumyr/build123d), [CadQuery](https://github.com/CadQuery/cadquery) | Apache-2.0 | The CAD libraries the model writes code for. |
| 2 | OpenCascade (OCP wheels) | LGPL-2.1 | Used unmodified as a library. |
| 2, 9 | [bubblewrap](https://github.com/containers/bubblewrap) | LGPL-2.0+ | Sandbox on Linux for model-written scripts and agent-written adapters. macOS uses sandbox-exec. |
| 2 | [SolidCraft](https://github.com/tangency-labs/solidcraft) | MIT OR Apache-2.0 (its name, logo and UI kit under LICENSE-BRAND) | In use: `gantrel-solid` runs the pinned v0.50.0 `solidcraft-cli` headless as a separate program, unmodified, to build designs into STEP, STL and 3MF ([SOLIDCRAFT.md](SOLIDCRAFT.md)). Gantrel ships none of its branding. |
| 2, 13 | [Forma](https://github.com/wrong-nebula/forma) | MIT | In use: `gantrel-forma` runs the pinned v0.4.1 `forma-3d` zero-dependency WASM runtime (or native `forma` binary) as a separate program for declarative Forma-Pipe modeling, GBNF grammar export, zero-GPU 4-view studio PNG renders, and dimensioned millimeter SVG blueprints ([FORMA.md](FORMA.md)). |
| 3 | [three.js](https://github.com/mrdoob/three.js) | MIT | 3D viewer. In use: Gantrel Studio vendors r170 unmodified in `src/gantrel_studio/web/vendor/three/` and pairs it with a first-party plain glTF 2.0 binary loader (`glb.js`) for electronic component overlays. |
| 3 | [codepawl/kicad-3d-glb](https://huggingface.co/datasets/codepawl/kicad-3d-glb) | CC-BY-SA-4.0 (KiCad `kicad-packages3D`) + CC0 ambientCG micro-PBR maps | In use (on-demand user cache, never vendored): `gantrel-parts` pins commit `a0781948aa2016bf76cd04011dc1f7f6950d7b6a` and downloads `metadata.jsonl` and component GLBs into `~/.local/share/gantrel/kicad-3d/` only with `--yes` ([PARTS.md](PARTS.md)). |
| 3 | occt-import-js | LGPL-2.1 | Opens STEP files in the viewer, unmodified. |
| 3, 4, 13 | [trimesh](https://github.com/mikedh/trimesh) | MIT | Mesh import, checks and export. |
| 4 | [OrcaSlicer](https://github.com/SoftFever/OrcaSlicer), [PrusaSlicer](https://github.com/prusa3d/PrusaSlicer), [Creality Print](https://github.com/CrealityOfficial/CrealityPrint) | AGPL-3.0 | Slicing from the command line. Run as separate programs, not linked or modified. |
| 5 | [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf) | LGPL-2.1 | Finding printers on the network. |
| 5 to 8 | Printer hosts and cameras | various | See [PRINTERS.md](PRINTERS.md). |
| 10 | [Obico](https://github.com/TheSpaghettiDetective/obico-server) | AGPL-3.0 | Local failure detection, run unmodified as its own service. If we ever modify it and offer it over a network, we must publish that source. |
| 11 | [SearXNG](https://github.com/searxng/searxng) | AGPL-3.0 | Local search, run unmodified as its own container. |
| 11 | [Playwright](https://github.com/microsoft/playwright) | Apache-2.0 | The research agent's browser. |
| 12 | [OpenCV](https://github.com/opencv/opencv) | Apache-2.0 | Finding the ruler and correcting perspective in reference photos. |
| 13 | [Blender](https://www.blender.org/) | GPL-3.0 | Renders and turntable videos, run headless as a separate program. |
| 13 | FFmpeg | LGPL-2.1 or GPL | Video encoding, run as a separate program. |
| 14 | [Local AI registry](https://github.com/sybil-solutions/local-ai-registry) | MIT | Model recipes and the benchmark. |
| 15 | electron-builder | MIT | Packaging, already used by t3code. |

## License rule

Gantrel links only to MIT, Apache, BSD and LGPL libraries. GPL and AGPL programs run as separate processes or services that Gantrel talks to over a command line or network API, unmodified. Before any of that changes, check the license again and record the decision here.

Decision, 2026-11-23 (Claude, for the MCP server): `mcp` (MIT) pulls in `typing-extensions`, which is PSF-2.0, and a few MIT-0 packages. Both are permissive licenses like BSD, with no copyleft, so they are allowed as linked dependencies. The full list is in `pyproject.toml`.

Decision, 2026-11-29 (for `gantrel-parts`): `codepawl/kicad-3d-glb` carries CC-BY-SA-4.0 (ShareAlike) from KiCad's `kicad-packages3D`. Gantrel ships zero CC-BY-SA files in this MIT repository; `gantrel-parts` stores only the pinned commit and SHA-256 in MIT code, downloads assets into the user's local data cache only with `--yes`, and writes `LICENSES.md` with full KiCad/ambientCG/CodePawl attribution alongside cached files.

## After v0

These wants are kept, and come after the first Dev release (planned for Feb 1, 2027): RunPod offload through Fonsviva once Fonsviva has cloud providers, a phone companion (t3code already has mobile apps to start from), agent-made themes, product-design tools beyond printing, architecture views, and the expanded hardware/silicon/firmware engineering stack ([ENGINEERING-EXPANSION.md](ENGINEERING-EXPANSION.md)):

| Domain | Project | License | How Gantrel uses it |
|---|---|---|---|
| Electrical / PCB | [KiCad](https://www.kicad.org/) (`kicad-cli`) | GPL-3.0 | Separate unmodified process for ERC/DRC/export; never linked. |
| Circuit / EM sim | [ngspice](https://ngspice.sourceforge.io/), [openEMS](https://github.com/thliebig/openEMS) | BSD-3-Clause / GPL-3.0 | Separate unmodified processes for SPICE and FDTD EM simulation. |
| Chip / RTL | [Yosys](https://github.com/YosysHQ/yosys), [cocotb](https://github.com/cocotb/cocotb), [Amaranth](https://github.com/amaranth-lang/amaranth), [OpenROAD](https://github.com/The-OpenROAD-Project/OpenROAD), [OpenLane 2](https://github.com/chipfoundry/openlane2), [Tiny Tapeout](https://github.com/TinyTapeout/tt-support-tools) | ISC / BSD / Apache-2.0 | Open-source RTL synthesis, verification, and RTL-to-GDSII flows. |
| Chip / Sim & Layout | [Verilator](https://github.com/verilator/verilator), [Icarus Verilog](https://github.com/steveicarus/iverilog), [KLayout](https://github.com/KLayout/klayout) | LGPL-3.0 / GPL-2.0 / GPL-3.0 | Separate unmodified processes for simulation, lint, and GDS inspection. |
| Embedded / CS | [probe-rs](https://github.com/probe-rs/probe-rs) | Apache-2.0 | Embedded ARM/RISC-V debugging and flashing (confirm-before-flash). |
