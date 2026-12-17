<p align="center"><img src="brand/logo.svg" width="96" alt="Dunstan geometric anvil and hardware mark"></p>

# Dunstan

Open-source physical engineering skill suite, CAD/PCB co-design toolkit, and Local Studio plugin covering **computers & hardware (RTL, FPGA, embedded boards), KiCad PCBs & Backplane, parametric CAD (OpenSCAD, SolidCraft, Forma, Smoothstone), 3D printing, DFM, BOMs, enclosures, and architecture**.

Named after **St. Dunstan**, patron of blacksmiths, metalworkers, and precision craft (formerly `Gantrel`; all `gantrel-*` CLI aliases remain supported for smooth migration). Part of the [Students of Local](https://github.com/Students-of-Local) 6-saint skill suite alongside [Hildegard (Creative)](https://github.com/Students-of-Local/hildegard), [Kolbe (Software & AI)](https://github.com/Students-of-Local/kolbe), [Ivo (Business & Law)](https://github.com/Students-of-Local/ivo), [Aquinas (Academic)](https://github.com/Students-of-Local/aquinas), and [Albertus (Science)](https://github.com/Students-of-Local/albertus).

**Model floor:** `DeepSeek-V4.1-Flash-1214` through frontier models (Gemini 4 Neon, GPT-6.3 Astra). Small `<=3B` local models belong on [project-90-public](https://github.com/Students-of-Local/project-90-public).

## 1-Minute Install & Quickstart

```sh
git clone https://github.com/Students-of-Local/dunstan ~/.local-studio/plugins/dunstan
cd ~/.local-studio/plugins/dunstan
uv tool install -e ./stone && uv tool install -e .
```

Verify offline right away:

```sh
tests/plugin/check.sh
stone recipes
```

### Default Tooling Stack (LSS / LSB / LSC)

Dunstan pairs cleanly with the open-source Students of Local tooling stack (with graceful fallbacks):
- **LSS** ([local-studio-search](https://github.com/Students-of-Local/local-studio-search)): default datasheet, component spec, standard (IPC/ISO/IRC), and tolerance autoresearch (`lss`).
- **LSB** ([local-studio-use](https://github.com/Students-of-Local/local-studio-use)): default live browser inspection for Dunstan Studio 3D views.
- **LSC** ([local-studio-use](https://github.com/Students-of-Local/local-studio-use)): default desktop computer use for FreeCAD/KiCad GUI verification when needed.

## Local Studio Plugin Commands

`plugin.toml` at the root exposes the full hardware engineering workflow (`skills/plugin/` + `skills/runtime/`):

- `/dunstan <what you want>`: generate a printable parametric part via `stone` recipes, check manifold/walls/overhangs, and inspect in Dunstan Studio.
- `/backplane <project or ask>`: inspect Backplane, KiCad PCB, RTL/silicon, and embedded hardware projects (`dunstan-backplane inspect`), verify `.fab.json` specs (`fab-check`), compare BOM cost, and generate matching SolidCraft enclosures (`enclosure`).
- `/solid <what you want>`: design exact parametric STEP/STL/3MF parts in SolidCraft (`dunstan-solid build`).
- `/forma <what you want>`: build fast zero-GPU 3D parts and blueprints in Forma-Pipe (`dunstan-forma`).
- `/parts <component or .kicad_pcb>`: search 1,449 pinned KiCad 3D electronic components (`codepawl/kicad-3d-glb`, CC-BY-SA-4.0), compute DFM panel cutouts, and overlay PBR GLBs in Studio (`dunstan-parts`).
- `/studio`: open Dunstan Studio for live 3D inspection, overhang checks, sliders, and STL/3MF export (`dunstan-studio`).
- `/plan` / `/print` / `/setup-printer`: plan orientation/supports and safely connect to Klipper, OctoPrint, PrusaLink, Bambu Lab LAN, and Creality printers via `dunstan-printer` (never starts a print without operator confirmation).

## 6-Saint Domain Boundaries & Cross-Hops

- **Firmware, drivers, protocols, web apps, AI/ML, perf & security** -> [Kolbe (Software & AI)](https://github.com/Students-of-Local/kolbe)
- **Studio lookdev, Baku 3D renders, posters, film & audio** -> [Hildegard (Creative)](https://github.com/Students-of-Local/hildegard) (CAD dimensions stay authoritative in Dunstan)
- **Suppliers, manufacturing RFQs, Incoterms, landed cost & contracts** -> [Ivo (Business & Law)](https://github.com/Students-of-Local/ivo)
- **Academic research & study** -> [Aquinas (Academic)](https://github.com/Students-of-Local/aquinas)
- **Frontier chemistry, biology, physics & discovery** -> [Albertus (Science)](https://github.com/Students-of-Local/albertus)

## Docs & Indexes

- Router skill: [SKILL.md](SKILL.md)
- Machine-readable index: [llms.txt](llms.txt)
- Supported & verified scope: [SUPPORTED.md](SUPPORTED.md)
- Parts, licenses & stack: [docs/STACK.md](docs/STACK.md), [docs/BACKPLANE.md](docs/BACKPLANE.md), [docs/PRINTERS.md](docs/PRINTERS.md)

## License

MIT ([LICENSE](LICENSE))
