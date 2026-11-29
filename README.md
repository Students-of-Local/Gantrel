# Gantrel

Gantrel is an open-source 3D design studio built for local AI. It starts with 3D printing and grows into product design, for hobbyists up to professionals.

Think of it as precise parametric CAD (like FreeCAD), freeform modeling and rendering (like Blender), and an agent coding workspace (like t3code) combined into one easy app that a local model can drive.

**First version (planned for Feb 1, 2027):** an agent workspace for 3D printing. Gantrel ships first as a plugin for [Local Studio](https://github.com/baney75/local-studio), the native local-LLM workspace, and the first piece of that plugin works today (see [Local Studio plugin](#local-studio-plugin)). A local model writes and edits parts using existing CAD libraries (build123d or CadQuery), shows them in a 3D viewer with an inline mode, slices them, and sends them to your printer after you confirm. It connects to Klipper, OctoPrint, PrusaLink, Bambu Lab and Creality printers and their cameras, and agents can write adapters for other devices with your approval. Product design comes next. Architecture and building design are out of scope for now.

The parts and licenses are in [docs/STACK.md](docs/STACK.md), and the printer plan and safety rules are in [docs/PRINTERS.md](docs/PRINTERS.md).

## Local Studio plugin

This repo is a Local Studio plugin package: `plugin.toml` at the root, with its skills in `skills/plugin/`. It adds these commands to the Local Studio palette:

- `/gantrel <what you want>` asks the model for a printable part. It loads the [bundled recipe skill](skills/plugin/smoothstone/SKILL.md) skill, so the model drives the `stone` CLI: it picks a tested parametric recipe, sets its sizes, builds the STL with OpenSCAD and checks that it prints (watertight, one piece, flat base, walls, overhangs, size). The part lands in `stone-job/` in your project. On the local fleet, LFM3-1.7B has made a 40 mm fan guard this way that passes every stone check; the LFM2.5 8B and 24B have not. See [SUPPORTED.md](SUPPORTED.md) for what is proven.
- `/studio` opens Gantrel Studio on the part: a 3D view with soft studio light and a 220 mm build plate, every recipe size as a slider and a typed value, a rebuild in a few seconds, the print checks with what to fix, an overhang overlay, and STL or 3MF export. It follows the job folder, so a change the model makes from chat shows up without a reload. After stone builds a part, `/gantrel` also starts the studio and gives you its link. See [docs/STUDIO.md](docs/STUDIO.md).
- `/solid <what you want>` designs a part with exact sizes in [SolidCraft](https://github.com/tangency-labs/solidcraft), an open-source parametric CAD program. The model writes the design as a list of modeling commands, and `gantrel-solid build` turns it into `part.step`, `part.stl` and `part.3mf` in `solid-job/build/` and runs the print checks; the model then measures the part against the asked sizes. Install SolidCraft's CLI with `gantrel-solid fetch --yes` (Linux), or the steps `gantrel-solid doctor` prints. On LFM3-1.7B it made two of three held-out parts that pass every check, within 0.1 mm. See [docs/SOLIDCRAFT.md](docs/SOLIDCRAFT.md).
- `/parts <component or .kicad_pcb>` searches the pinned [codepawl/kicad-3d-glb](https://huggingface.co/datasets/codepawl/kicad-3d-glb) library (1,449 real KiCad electronic components, CC-BY-SA-4.0, fetched on demand with `gantrel-parts fetch --yes`), computes FDM/SLA/CNC panel cutouts and Z-up CAD keepouts with citations, matches `.kicad_pcb` boards to 3D parts, and stages real PBR GLB overlays inside Gantrel Studio. See [docs/PARTS.md](docs/PARTS.md).
- `/backplane <project or ask>` inspects Backplane, KiCad PCB, RTL/silicon, and embedded firmware hardware projects (`gantrel-backplane inspect`), checks `.fab.json` manufacturing specs (`gantrel-backplane fab-check`), and generates matching SolidCraft enclosures directly from measured `.kicad_pcb` geometry and mounting holes (`gantrel-backplane enclosure`). Install the pinned Backplane binaries with `gantrel-backplane fetch --yes` or follow `gantrel-backplane doctor`. See [docs/BACKPLANE.md](docs/BACKPLANE.md).
- `/print` loads the printers skill, so the model uses the `gantrel-printer` CLI to check a printer's status and camera, slice with that printer's profile, upload, pause, cancel or stop. Gantrel's tools never start or resume a print: you start it on the printer. See [docs/PRINTERS.md](docs/PRINTERS.md).

Install:

1. Clone Gantrel once. Local Studio expects the directory name `gantrel`. Keep the checkout in place so `stone` can find its recipes and reference library.

   ```
   git clone https://github.com/Students-of-Local/Gantrel ~/.local-studio/plugins/gantrel
   cd ~/.local-studio/plugins/gantrel
   ```

2. With uv and OpenSCAD 2026 or newer available, install the two tools from that checkout. The [recipe guide](stone/README.md) covers optional tools for pictures and CAD export.

   ```
   uv tool install -e ./stone
   uv tool install -e .
   stone recipes
   ```

   Check that the list includes `fan_guard`. For a new part, work in an empty directory and run `STONE_OPEN=0 stone go 'A 92 mm honeycomb fan guard'`. Answer a measurement question with `stone note` and resume with `stone go`.

3. Run `local-studio plugin validate ~/.local-studio/plugins/gantrel`. Check the plugin id and available commands.

The [recipe engine](stone/) and its MIT license came from Students-of-Local/smoothstone at `132a9d49e9304db1360981da7543e1ec21e5c7a6` (Git tree `65aea8624dd8ec7aa8760e4bcbe68e5617d104c2`). Gantrel now maintains both the CLI and the [skill sources](stone/skill/). Run `scripts/sync-smoothstone.sh` after editing the cards, then `tests/plugin/check.sh` to verify the plugin offline.

## What it will do (planned)

Nothing below is built yet. See [SUPPORTED.md](SUPPORTED.md) for what works today.


- Lets the user describe what they want and has the model design it.
- Produces printable parts first, then product models.
- Takes photos from the user as reference. Hold a standard ruler up in the photo and Gantrel uses it to get real-world dimensions. They're accurate only near the ruler's plane, so the app shows its error.
- Researches on its own with built-in search (SearXNG and more) and browser automation to find specs, standards, materials and references.
- Connects to 3D printers on your network and shows their cameras. A print never starts without your confirm.
- Makes renders and short videos of a design.

## Skills are the core

Gantrel's skills are standardized, precise and tested. Every skill follows one strict format with clear instructions and specifics that force the model to do the work right: correct units, valid geometry and printable tolerances. A weak skill is a bug.

## Autoresearch matters

Autoresearch is central to Gantrel, not an add-on. Good design depends on real information like part dimensions, material limits and existing designs. Gantrel's models are expected to research before they design and to cite what they found. Contributors should treat research quality as seriously as geometry quality.

## Local first

Gantrel runs on local models, so designs, photos and research stay on the user's machine.

## Setup

Gantrel runs on [Fonsviva](https://github.com/Students-of-Local/Fonsviva), the shared local compute layer. If Fonsviva is already installed, Gantrel uses it and you pick models inside the app. If not, the app installs it for you and walks you through setup. Cloud providers are set up only in Fonsviva, for personal use only.

Agents setting this up for someone: start at [docs/agents.md](docs/agents.md) or [llms.txt](llms.txt). Site: https://dbaney.com/gantrel/

## Status

Early planning. The Local Studio plugin above is the first piece that runs; [SUPPORTED.md](SUPPORTED.md) lists what is proven. Contributions and ideas are welcome.

## License

MIT
