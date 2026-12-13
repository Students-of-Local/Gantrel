---
name: model-tiers
description: Route hardware, CAD, 3D printing, PCB, Backplane, and motion-study tasks across Small (1B-9B), Medium (14B-35B), and Frontier models with mechanical verification hooks. Use when configuring local models or enforcing hardware safety gates.
---

# model-tiers

## Goal

Keep Small (`1B` to `9B`), Medium (`14B` to `35B` / fast MoE), and Frontier models operating inside their verified reliability band on hardware tasks, backed by deterministic CLI checkers and `hooks/gantrel_hook.py`.

## Inputs

- Target model tier (`GANTREL_TIER=small|medium|frontier`), hardware domain (3D print/CAD, PCB/Backplane, motion study, tolerance/DFM), and workspace path.

## Steps

1. Classify the active model into one tier from the routing matrix below and export `GANTREL_TIER=<tier>` when running `hooks/gantrel_hook.py`.
2. **Small (`1B` to `9B`, e.g. `LFM3-1.7B`, `Qwen3-4B`, `LFM2.5-8B`):**
   - Never perform tolerance, IPC-2221 trace width, LDO thermal, or complex OpenSCAD CSG math in prose.
   - For 3D parts: run `stone new <job>`, `stone recipes`, `stone show <recipe>`, `stone set <recipe> key=value`, `stone build`, and `stone check`.
   - For PCB/DFM/CAD calculations: run `gantrel-pcb fab|ldo|rc|trace name=value ...`, `gantrel-solid`, `gantrel-check`, and `gantrel-backplane gate checkpoint.json`.
   - Load only the 1 matching runtime skill (`skills/runtime/<name>/SKILL.md`) to preserve context budget.
3. **Medium (`14B` to `35B` / fast MoE, e.g. `Qwen4-35B-A3B`, `DeepSeek-V4.1-Flash`):**
   - Start from parametric `stone` recipes or SolidCraft templates, customize OpenSCAD/CAD parameters, and verify every iteration with `stone check`, `gantrel-solid`, `gantrel-check`, `gantrel-pcb`, and `motion.py` (`skills/runtime/motion-study/`).
   - For PCBs: follow the staged Backplane loop in [BACKPLANE.md](../../../docs/BACKPLANE.md) (`Schematic -> ERC 0 -> placement -> copper zones -> routing -> DRC 0 + Open Links 0 -> 3D enclosure check -> gantrel-backplane gate`).
4. **Frontier (`Gemini 4 Neon`, `GPT-6.3 Astra`):**
   - Author full multi-part SolidCraft/STEP assemblies, clean-room Backplane hardware projects, custom OpenSCAD modules, and multi-round engineering hillclimbing via `gantrel-check` ([RECHECK.md](../../../docs/RECHECK.md)).
   - Delegate bounded recipe builds and parameter sweeps to Small/Medium models and gate every artifact with `hooks/gantrel_hook.py --check`.

## Rules and checks

| Tier | Typical models | Allowed design path | Required mechanical gates |
| --- | --- | --- | --- |
| **Small** (`1B` to `9B`) | `LFM3-1.7B`, `Qwen3-4B`, `LFM2.5-8B` | Parametric `stone` recipes + exact `name=value` CLI verifiers only | `stone check`, `gantrel-pcb`, `gantrel-solid`, `gantrel-check`, `gantrel-backplane gate` |
| **Medium** (`14B` to `35B` / MoE) | `Qwen4-35B-A3B`, `DeepSeek-V4.1-Flash` | Parameterized OpenSCAD/SolidCraft + Backplane staged loop + `motion.py` | All Small gates + multi-angle visual render check + 2-3 fix rounds |
| **Frontier** | `Gemini 4 Neon`, `GPT-6.3 Astra` | Bespoke multi-part CAD/PCB/Backplane architectures + engineering hillclimbing | All gates + `gantrel-check` recheck loop + `hooks/gantrel_hook.py` |

- **Live-Print-Guard (`hooks/gantrel_hook.py`):** Blocks unattended printer start/upload commands until geometry, bed bounds, and thermal settings are verified.
- **Backplane Checkpoint Hook:** Automatically runs `gantrel_backplane.cli.evaluate_gate()` on written `*checkpoint*.json` files and reports every `ERC`, `DRC`, `open_links`, `copper_zones_filled`, `enclosure_clearance_mm`, and `fab.*` failure immediately.
- **OpenSCAD Hook:** Flags curved primitives lacking `$fn` and nudges Small models writing >90 lines of raw OpenSCAD back to `stone` recipes.

## Sources

- [BACKPLANE.md](../../../docs/BACKPLANE.md) (Backplane staged hardware checkpoint loop and `gantrel-backplane gate`).
- [RECHECK.md](../../../docs/RECHECK.md) (Gantrel candidate review and engineering hillclimbing).
- [skills/README.md](../../README.md) (Gantrel 6-section runtime skill standard).
