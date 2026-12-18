---
name: dunstan
description: "St. Dunstan (Physical & Hardware): open-source physical engineering skill suite for computers & RTL/FPGA, KiCad PCBs & Backplane, CAD/FreeCAD/OpenSCAD/SolidCraft, 3D printing, DFM, BOMs, enclosures, and architecture. Floor: DeepSeek-V4.1-Flash-1214."
---

# Dunstan

Named after **St. Dunstan**, patron of blacksmiths, metalworkers, and precision physical craft. Dunstan (`Dunstan (Physical & Hardware)`) is the open-source physical engineering skill suite and studio in the [Students of Local](https://github.com/Students-of-Local) saint suite (formerly `Gantrel`; CLI aliases `gantrel-*` remain supported alongside primary `dunstan-*` commands).

**Model floor:** `DeepSeek-V4.1-Flash-1214` through frontier models (Gemini 4 Neon, GPT-6.3 Astra). Small `<=3B` local models live in [project-90-public](https://github.com/Students-of-Local/project-90-public).

## 1. Route the request

| Physical engineering task | Open | Deterministic gate |
| --- | --- | --- |
| Backplane hardware co-design, `.fab.json`, BOMs & PCB enclosures | `skills/plugin/backplane/SKILL.md` | `dunstan-backplane inspect`, `fab-check`, `gate`, `enclosure` |
| Digital RTL, FPGA, ASIC STA & SKY130 signoff | `skills/runtime/chip-design-rtl/SKILL.md` | Verilator / STA / DRC / LVS gates |
| KiCad schematics, PCB layout, EMC & release checks | `skills/runtime/pcb-kicad-dfm/SKILL.md` | `dunstan-pcb fab|ldo|rc|trace` |
| KiCad 3D component envelopes, panel cutouts & Studio GLB overlays | `skills/plugin/parts/SKILL.md` | `dunstan-parts` |
| Parametric OpenSCAD geometry & print-ready CAD | `skills/runtime/parametric-cad-dfm/SKILL.md` | `dunstan-check`, manifold & wall checks |
| Mechanical tolerances, fasteners, beams & pressure vessels | `skills/runtime/mechanical-tolerance-dfm/SKILL.md` | Worst-case & RSS stack-up checks |
| Cross-process DFM & fit accommodation (FDM, SLA, CNC, sheet metal, wood) | `skills/runtime/dfm-accommodation/SKILL.md` | Fit clearance & coupon checks |
| Exact parametric CAD in SolidCraft | `skills/plugin/solidcraft/SKILL.md` | `dunstan-solid build` (`STEP`/`STL`/`3MF`) |
| Zero-GPU Forma-Pipe blueprints & fast 3D parts | `skills/plugin/forma/SKILL.md` | `dunstan-forma` |
| Parametric Smoothstone recipes | `skills/plugin/smoothstone/SKILL.md` | `stone build && stone check` |
| Pre-slice print planning & settings verification | `skills/plugin/print-plan/SKILL.md` | `dunstan-printer risk` |
| Live 3D part inspection & slider tuning | `skills/plugin/studio/SKILL.md` | `dunstan-studio` |
| Finding, slicing, uploading & watching 3D printers safely | `skills/plugin/printers/SKILL.md` | `dunstan-printer` (never auto-starts a print) |
| Residential architecture & home design code audits | `skills/runtime/architecture-home-design/SKILL.md` | IRC / NKBA / NEC / ASHRAE 62.2 checks |
| Model capability routing (`DeepSeek-V4.1-Flash-1214` through Frontier) | `skills/runtime/model-tiers/SKILL.md` | `hooks/dunstan_hook.py --check` |

## 2. 6-Saint domain boundaries and cross-hop protocol

| Saint | Easy name | Owns |
| --- | --- | --- |
| **dunstan** (this pack) | Dunstan (Physical & Hardware) | Computers & hardware (RTL, FPGA, embedded boards), KiCad PCBs & Backplane, CAD/FreeCAD/OpenSCAD/SolidCraft, 3D printing, DFM, BOMs, enclosures, architecture, physical fabrication |
| **kolbe** | Kolbe (Software & AI) | Firmware architecture, drivers, protocols, fully native desktop/mobile companion apps (`kolbe-native`, zero Electron/WebView wrappers), CLI tools, software engineering, web design, AI/ML, performance, reliability, security |
| **hildegard** | Hildegard (Creative) | Pure creative works: Baku/Blender studio lookdev, product photography/film, posters, print, logos, audio, music, creative writing |
| **ivo** | Ivo (Business & Law) | Suppliers, manufacturing RFQs, Incoterms, landed cost, business finance, contracts, US state law |
| **aquinas** | Aquinas (Academic) | Academic research, citations, courses, Socratic study |
| **albertus** | Albertus (Science) | Frontier chemistry, biology, physics, and mathematical/algorithmic discovery |

- **Cross-hop `dunstan` <-> `kolbe` (hardware + firmware/software):** Dunstan owns schematics, PCB layout, pinouts, electrical margins, `.fab.json`, RTL timing, and mechanical enclosures; Kolbe owns firmware, drivers, protocols, fully native desktop/mobile companion apps (`kolbe-native`, zero Electron/WebView wrappers) and CLI tools, performance, reliability, and security.
- **Cross-hop `dunstan` <-> `hildegard` (CAD + product visualization):** Dunstan keeps KiCad/STEP/SolidCraft geometry authoritative; hand verified STEP/fit reports to Hildegard for Baku/Blender studio renders or launch film. Any dimension change goes back through Dunstan.
- **Cross-hop `dunstan` <-> `ivo` (BOMs + manufacturing sourcing):** Dunstan validates electrical/mechanical specs and BOM quantities; Ivo handles supplier vetting, RFQs, Incoterms, tariffs, and contracts.

## 3. Core physical engineering invariants & default tooling (LSS / LSB / LSC)

1. **Explicit units, real measurements, and zero example-number leakage:** State millimeters or inches, nominal dimension, process clearance, worst-case/RSS stack-up, and print orientation so primary loads run in-plane. **Never copy example bore, wall, or clearance dimensions from a guide as facts about the user's part**; ask for or measure the real mating dimensions first.
2. **Frontier hardware grilling:** On ambiguous parts, enclosures, or boards, ask one short plain-English round (3 to 4 questions with `Recommended` defaults: manufacturing process/printer, material, mechanical/electrical loads, and measured mating clearances) before modeling. Never ask specs you can look up in a datasheet.
3. **Autoresearch first via LSS:** Before designing, use **LSS** (`Students-of-Local/local-studio-search` / `lss`) to verify real component datasheets, mating dimensions, material limits, and standards (IRC/IPC/ISO), citing primary sources. Use **LSB / LSC** (`Students-of-Local/local-studio-use`) for live Studio/CAD visual inspection when available.
4. **Hard stop before physical action:** Never start a physical print, heat a nozzle/bed, run external installers, or place a manufacturing order without explicit operator confirmation.
5. **Iron Law of Verification & honest state:** Never claim a part, PCB, or RTL block passes without fresh verifier output in this turn (`dunstan-check`, `dunstan-pcb`, `dunstan-backplane gate`, `stone check`, Verilator/STA). Distinguish `calculated`, `modeled`, `verified in software`, and `physically verified` (measured with calipers or on the bench).
