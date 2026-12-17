---
name: model-tiers
description: Route physical engineering, hardware, CAD, 3D printing, PCB, Backplane, and motion-study tasks from DeepSeek-V4.1-Flash-1214 through Frontier models with mechanical verification hooks.
---

# model-tiers

## Goal

Keep Floor/Fast MoE (`DeepSeek-V4.1-Flash-1214`, `Qwen4-35B-A3B`) and Frontier (`Gemini 4 Neon`, `GPT-6.3 Astra`) models operating inside their verified reliability band on physical engineering tasks, backed by deterministic CLI checkers and `hooks/dunstan_hook.py`. Small `<=3B` local models belong in [Students-of-Local/project-90-public](https://github.com/Students-of-Local/project-90-public).

## Inputs

- Target model tier (`DUNSTAN_TIER=medium|frontier`, with legacy `GANTREL_TIER` and `small` aliases retained for compatibility), hardware domain (3D print/CAD, PCB/Backplane, RTL/FPGA, motion study, tolerance/DFM), and workspace path.

## Steps

1. Classify the active model into one tier from the routing matrix below and export `DUNSTAN_TIER=<tier>` when running `hooks/dunstan_hook.py`.
2. **Floor / Fast MoE (`medium`, e.g. `DeepSeek-V4.1-Flash-1214`, `Qwen4-35B-A3B`):**
   - Never do IPC-2221 trace width, LDO thermal, or tolerance stack-up math purely in prose; verify with `dunstan-pcb fab|ldo|rc|trace`, `dunstan-solid`, `dunstan-check`, `stone check`, and `dunstan-backplane gate checkpoint.json`.
   - Start from parametric `stone` recipes or SolidCraft templates, customize OpenSCAD/CAD parameters, and run 2 to 3 visual render + geometry check rounds.
   - For PCBs: follow the staged Backplane loop in [BACKPLANE.md](../../../docs/BACKPLANE.md) (`Schematic -> ERC 0 -> placement -> copper zones -> routing -> DRC 0 + Open Links 0 -> 3D enclosure check -> dunstan-backplane gate`).
3. **Frontier (`frontier`, e.g. `Gemini 4 Neon`, `GPT-6.3 Astra`):**
   - Author full multi-part SolidCraft/STEP assemblies, clean-room Backplane hardware projects, custom OpenSCAD modules, and multi-round engineering hillclimbing via `dunstan-check` ([RECHECK.md](../../../docs/RECHECK.md)).
   - Delegate bounded recipe builds and parameter sweeps to `DeepSeek-V4.1-Flash-1214` and gate every artifact with `hooks/dunstan_hook.py --check`.

## Rules and checks

| Tier | Typical models | Allowed design path | Required mechanical gates |
| --- | --- | --- | --- |
| **Floor / Fast MoE** (`medium`) | `DeepSeek-V4.1-Flash-1214`, `Qwen4-35B-A3B` | Parameterized `stone`/OpenSCAD/SolidCraft + Backplane staged loop + `motion.py` | `stone check`, `dunstan-pcb`, `dunstan-solid`, `dunstan-check`, `dunstan-backplane gate` + visual render check |
| **Frontier** (`frontier`) | `Gemini 4 Neon`, `GPT-6.3 Astra` | Bespoke multi-part CAD/PCB/Backplane architectures + engineering hillclimbing | All gates + `dunstan-check` recheck loop + `hooks/dunstan_hook.py` |

- **Live-Print-Guard (`hooks/dunstan_hook.py`):** Blocks unattended printer start/upload commands until geometry, bed bounds, and thermal settings are verified.
- **Backplane Checkpoint Hook:** Automatically runs `gantrel_backplane.cli.evaluate_gate()` on written `*checkpoint*.json` files and reports every `ERC`, `DRC`, `open_links`, `copper_zones_filled`, `enclosure_clearance_mm`, and `fab.*` failure immediately.
- **OpenSCAD Hook:** Flags curved primitives lacking `$fn`.

## Sources

- [BACKPLANE.md](../../../docs/BACKPLANE.md) (Backplane staged hardware checkpoint loop and `dunstan-backplane gate`).
- [RECHECK.md](../../../docs/RECHECK.md) (Dunstan candidate review and engineering hillclimbing).
- [skills/README.md](../../README.md) (Dunstan 6-section runtime skill standard).
