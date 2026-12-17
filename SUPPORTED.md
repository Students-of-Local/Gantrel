# What Gantrel supports

This file is the honest list of what Gantrel can and cannot do today. Only a situation with a passing test suite in `tests/golden/` may be listed as supported.

## Supported

No design tasks yet; `tests/golden/` has no cases.

### Local Studio plugin packaging

These are packaging checks, not design results. Each one passed on 2026-11-16 with Local Studio at `Students-of-Local/local-studio` `plugin-smoke-params` (slice 1 plus the smoke parameters).

- `plugin.toml` loads in Local Studio: `local-studio plugin validate ~/.local-studio/plugins/gantrel` prints `OK gantrel 0.1.0 (2 skills, 0 prompts, 2 commands)` on linux-workstation, linux-cpu-host and linux-gtx1650.
- `/gantrel` shows in the Local Studio palette with source `plugin:gantrel`: the core `plugin_smoke` example with `PLUGIN_SMOKE_ID=gantrel PLUGIN_SMOKE_COMMAND=gantrel` prints `ok   check 2 core: /gantrel listed, source plugin:gantrel, kind Plugin` on linux-workstation, linux-cpu-host and linux-gtx1650, and the Linux app's `16-composer-plugin-installed` snapshot shows the row with its `plugin:gantrel` badge.
- `/gantrel` sends the smoothstone skill to the model: `plugin_smoke` prints `ok   the /gantrel prompt reached the model expanded`.
- A real part from a local model, on LFM3-1.7B only: `plugin_smoke` on `local-fleet/hf.co/LiquidAI/LFM3-1.7B-GGUF:Q4_K_M` with the request "a fan guard for a 40 mm fan" ran 8 stone tool calls (`stone status`, `new`, `recipes`, `show fan_guard`, `set fan_guard size=40`, `build`, `status`) and printed `ok   check 3: .../stone-job/fan_guard.stl passes stone check` and `PASS plugin smoke`, once straight to Ollama on linux-workstation and once through the fleet controller. The STL is 40.0 x 40.0 x 3.0 mm, watertight, one body, all stone checks PASS.
- The vendored skill matches smoothstone at the pinned commit plus Gantrel's two steps: `tests/plugin/check.sh` (also in CI).

### Gantrel Studio

These are checks, not design results; nothing here is in `tests/golden/`. Checked on 2026-11-18 on Linux with smoothstone `45e05ce` and the real `stone` building the `fan_guard` recipe:

- `tests/studio/` passes (38 tests): the token, Host and Origin gates, the param checks, the build queue, live events, STL and 3MF export, `--detach` reuse and `--stop`, and one build through the real `stone`.
- The page in headless Chromium (Playwright 1.64.1) at 1280 and 390 px wide: it loads the real part with no console errors and no sideways scroll; setting Size to 60 rebuilds to `60 × 60 × 3 mm` with all 11 checks passing; switching Style to Honeycomb hides the rings-only settings; the 3MF export downloads as `model/3mf`. The web design check reports no flags at either width.

Not checked yet: the page inside Local Studio's own browser panel (WebKitGTK on Linux, WKWebView on macOS), and a local model running `/studio` or step 4 of `/gantrel` by itself.

### SolidCraft parts

`gantrel-solid` with SolidCraft v0.50.0 (`solidcraft-cli`, Linux x86_64) and smoothstone `45e05ce`'s `stone check`. These are checks of the real programs, not design results; nothing here is in `tests/golden/`. Details in [docs/SOLIDCRAFT.md](docs/SOLIDCRAFT.md). `tests/solid/` runs in CI (`.github/workflows/solid.yml`), which fails on any skipped test.

| Part | Proven |
|---|---|
| `doctor` with nothing installed names the pinned file and its SHA256 and downloads nothing; `fetch` without `--yes` downloads nothing | Real CLI against a release stub on 127.0.0.1, scratch HOME. |
| `fetch --yes` installs `solidcraft-cli` under `~/.local/share/gantrel/solidcraft/0.50.0/` and it reports 0.50.0 | The real pinned tarball, served from the stub. |
| A tampered download, or a `SHA256SUMS.txt` that disagrees with the pin, is refused with nothing left | Stub. |
| The pinned hashes match the release's `SHA256SUMS.txt` | Network test against GitHub (CI). |
| The plate, enclosure and collar designs build into STEP, STL and 3MF that pass every check, each measuring within 0.1 mm of its size | Real SolidCraft and stone. |
| A failing command names its index and writes nothing; two bodies fail with the one-piece fix; a design that touches files is refused; a job folder through `..`, outside the working folder or through a symlink is refused | Real SolidCraft and stone. |
| Gantrel Studio shows a solid job's part, size and checks | `Studio(job).state()` after a real build. Its status line still reads "No part yet" (no recipe); not checked in a browser. |
| The skill's worked designs are the tested ones, and its command table is what they use; `/solid` loads it | Tests. |

- The skill on a real local model, LFM3-1.7B only, one run per ask ([BENCHMARKS.md](BENCHMARKS.md#solidcraft-parts-solid)): a spacer with a hole and a washer, each built, passing every check and within 0.1 mm and 1 percent volume. An open box with filleted corners failed: the model gave no reply within 600 s.

Not checked yet: `fetch` on Linux aarch64, the by-hand steps on macOS and Windows, a part over the MCP tool's 50 s, `/solid` inside Local Studio, and any model other than LFM3-1.7B.

### Backplane hardware integration

`gantrel-backplane` pinned to Backplane v0.16.4 (`BackplaneWorks/Backplane`, MIT), plus pure-Python KiCad `.kicad_pcb`, `.fab.json`, RTL/Tiny Tapeout, firmware, and PCB-to-SolidCraft enclosure tools. Details in [docs/BACKPLANE.md](docs/BACKPLANE.md).

| Part | Proven |
|---|---|
| `doctor` names pinned file & SHA256 when missing; `fetch` without `--yes` downloads nothing; tampered/mismatched SHA256 refused cleanly; pinned hashes match GitHub `v0.16.4` `SHA256SUMS` | Unit tests against local stub on 127.0.0.1 and network SHA256SUMS check (`tests/backplane/test_backplane_fetch.py`). |
| `inspect` parses `.kicad_pcb` `Edge.Cuts`, layers, mounting holes, and trace/via/annular-ring DFM; checks Tiny Tapeout `tt_um_*` ports and clocked-block assignments; detects firmware manifests | Unit tests on synthetic wearable PCB and RTL fixtures (`tests/backplane/test_backplane_project.py`). |
| `fab-check` validates `.fab.json` options, blocks `source` path traversal, and flags stale board/drill features against live `.kicad_pcb` | Unit tests (`tests/backplane/test_backplane_project.py`). |
| `enclosure` generates SolidCraft `design.json` with board clearance and aligned mounting bosses, refusing `..`/outside-cwd paths | Unit tests (`tests/backplane/test_backplane_project.py`). |
| MCP tools (`backplane_doctor`, `backplane_inspect`, `backplane_fab_check`, `backplane_enclosure`) enforce home/cwd path containment, strip `LOCAL_STUDIO_ASK*`, and stop on timeout | Real MCP server tests (`tests/backplane/test_backplane_mcp.py`, `tests/mcp/test_mcp_tools.py`). |

Not checked yet: running the live `backplane-hub` desktop/IPC workflow against a real KiCad install, live `fetch --yes` on macOS/Windows, and benchmarking `/backplane` across the small-model ladder (1.7B to 31B).

## Printer connections

`gantrel-printer` has an adapter for each printer family below. "Fake" means the shared contract suite in `tests/printers/` passed against a fake printer built from public protocol notes, speaking the protocol over real sockets (a pseudo terminal for USB). It does not mean the adapter has worked with a real printer. Details are in [docs/PRINTERS.md](docs/PRINTERS.md).

| Printers | `--type` | Proven |
|---|---|---|
| Klipper with Moonraker, Creality K2 Plus, Anycubic Kobra with Rinkhals or Kobra Klipper | `moonraker` | Fake, plus read-only status and camera on a real Creality K2 |
| Creality stock firmware (K1, K2, Ender-3 V3, Hi) | `creality` | Fake, plus read-only status on a real Creality K2 |
| OctoPrint | `octoprint` | Fake |
| Prusa with PrusaLink (API key or digest password) | `prusalink` | Fake |
| Bambu Lab, LAN mode | `bambu` | Fake |
| Elegoo Centauri Carbon, Saturn and Mars (SDCP v3) | `elegoo` | Fake |
| Duet (RepRapFirmware, DSF) | `duet` | Fake |
| FlashForge Adventurer 5M, 5M Pro, AD5X | `flashforge` | Fake |
| Snapmaker 2.0 | `snapmaker` | Fake |
| UltiMaker UM3 and S series (no upload) | `ultimaker` | Fake |
| Repetier-Server | `repetier` | Fake |
| Marlin over USB, including other Anycubic printers | `serial` | Fake |

Calibration prints (`gantrel-printer calibrate <printer> first-layer|temp-tower|retraction|flow`) are checked by tests for every filament printer profile: moves inside the bed, nozzle temperatures inside the material's range, tower bands as stated. None has been printed on a real printer yet.

### Forma parts

`gantrel-forma doctor|fetch|spec|build|measure|preview`, MCP tools (`forma_spec`, `forma_build`, `forma_measure`, `forma_preview`), and the `/forma` plugin skill. Details in [docs/FORMA.md](docs/FORMA.md).

| Part | Proven |
|---|---|
| `doctor`, `fetch --yes`, `spec --gbnf` | Tested in `tests/forma/test_forma_fetch.py` and CI (`.github/workflows/forma.yml`) against the pinned `forma-3d` 0.4.1 tarball: `--yes` refusal, HTTPS enforcement, SHA-256 verification, truncated download refusal, tar traversal and symlink refusal, and GBNF grammar output. |
| `build`, `measure`, `preview`, millimeter normalization | Tested in `tests/forma/test_forma_build.py` with real `forma-3d` 0.4.1 WASM and `stone check`: 5-hole plate, beveled enclosure, and helical threaded bolt; millimeter STL, 3MF (`unit="millimeter"`), faceted STEP (`SI_UNIT(.MILLI.,.METRE.)`), GLB (0.001 meter scale), 4-view PNG, millimeter SVG blueprint, Gantrel Studio state, and `load()`/`import()`/`..`/symlink refusals. |
| MCP tools & `/forma` skill | Tested in `tests/forma/test_forma_mcp.py`, `tests/forma/test_forma_skill.py`, and `tests/mcp/test_mcp_tools.py`: `forma_spec`, `forma_build`, `forma_measure`, and `forma_preview` (PNG image over stdio), timeout process-group kill, stripped `LOCAL_STUDIO_ASK*`, and worked skill designs matching tested `.forma` files. |

Not checked yet: `/forma` inside Local Studio on local models (1.7B to 31B) with or without GBNF constrained decoding, external mesh previews with a compiled native `forma` binary, and physical prints of Forma-built parts.

### Planning a print

`gantrel-printer plan`, `gantrel-printer check` and `gantrel-printer risk`. Details and formulas in [docs/PRINTERS.md](docs/PRINTERS.md#planning-a-print). Everything below is proven by unit tests on synthetic meshes built in code (`tests/plan/`); no planned part has been sliced or printed for real yet.

| Part | Proven |
|---|---|
| Orientation | Unit tests on synthetic meshes: the mushroom flips onto its cap, the arch lies on its side, the L bracket lies on its plate, the pin lies down when a load axis is given, a 230 mm bar is turned 90 degrees to fit a 250 x 210 bed. No real print. |
| Supports | Unit tests on synthetic meshes: support volume within 15 percent of the exact value (mushroom 16000 mm3, arch 6000 mm3). Overhang angle 45 degrees from vertical for every filament. No slicer comparison, no real print. |
| Time and filament estimate | Unit tests on a 20 mm cube against the formulas worked by hand. Never compared with a slicer's estimate or a real print time; treat it as a rough guide. The slicer G-code reader is tested on PrusaSlicer and OrcaSlicer comment formats only. |
| Settings check | Unit tests: every rule has a passing and a failing case. The material numbers are cited (materials.json); printer limits are cited for the Creality K2 and K2 Plus and are Gantrel's marked defaults elsewhere. The flow cap is the printer vendor's own Generic filament preset in OrcaSlicer where one exists (12 printers, `printer_material_flow.json`), else Gantrel's rule (90 percent of the lower of hotend and filament); each result names its source. These are slicer presets, not measured on our printers. |
| Optimizer | Unit tests: for every printer, filament and goal it either passes its own check or refuses with the reason. Not tuned against real prints. |
| Failure risk (`risk`) | Math-proven on meshes built in code only: unit tests for every rule's pass, warn and fail cases (`tests/plan/test_risk.py`), the MCP tool and the plan's orientation. Not yet checked against a slicer (slice 2 compares it with PrusaSlicer) or a real print. Its uncited thresholds are Gantrel defaults. |
| Mesh files | Unit tests: binary and ASCII STL round trip, the first build object of a 3MF, including Bambu Studio and OrcaSlicer's layout with components in `3D/Objects/*.model` and their transforms (built in code, not a file saved by either slicer), malformed files, component cycles and paths outside the archive refused, size and triangle limits enforced. |

### Watching a print

`gantrel-printer watch` (frames, status lines, timelapse, notices) and its failure guard. Details in [docs/PRINTERS.md](docs/PRINTERS.md#watching-a-print).

| Part | Proven |
|---|---|
| Frames and status every N seconds, ending with the print | Fake, for all 12 adapter types (`tests/printers/test_watch.py`). Real: one read-only 62 s run on the Creality K2 through go2rtc, 5 frames, with the printer idle after a finished print. Never watched a real print from start to end. |
| Failure guard pauses after K failed frames, never on suspect or malformed answers, never resumes, starts or cancels | Fake only: a fake printer and a fake vision server. The guard has never paused a real printer. |
| Guard runs through Fonsviva with Gantrel's app key from the OS keyring, sends frames only to a checked local address, and records where each verdict ran | Fake only: a fake Fonsviva that requires the key (`tests/printers/test_watch_review.py`). Fonsviva has not been run on a real host for this feature yet. Off by default. |
| Vision models for the guard | Measured on 27 renders and 1 real K2 frame (table in [docs/PRINTERS.md](docs/PRINTERS.md#which-model-measured-2026-11-17)). None passed the gate (80% right, no good frame judged failed), so the guard is off unless the person asks for it and says it is experimental. The default, `gemma3:4b`, judged no good frame failed but caught only spaghetti (7 of 15 failed frames). |
| Timelapse MP4 | Fake frames checked with ffprobe; real: the K2 run's 5-frame H.264 MP4. Needs ffmpeg. |
| Notices to ntfy or a JSON webhook | Fake ntfy topic and webhook on 127.0.0.1 only. No real ntfy server has been tried. A failed notice logs only `scheme://host:port`, never the URL's token parts (tested in the foreground and in `watch.log`). |

### Loaded filament

`gantrel-printer filaments <name> [--json]` lists each slot's material family, color, amount left and nozzle range, read-only. Details in [docs/PRINTERS.md](docs/PRINTERS.md#loaded-filament).

| Part | Proven |
|---|---|
| Creality CFS parser (`box` object), through `--type moonraker` and `--type creality` | Recorded fixture and fake (`tests/printers/test_filaments.py`). Real: one read-only read on the owner's K2 (2026-11-22). The fixture is rebuilt from a summary of that reply, and the parser reproduces its four slots exactly. Only code 008001 (PLA) is known; every other Creality code shows as unknown. |
| Creality single external spool (no CFS, or not connected) | Fake only. Reports one `ext` slot with material unknown. |
| Moonraker with Spoolman (active spool through Moonraker's proxy) | Fake only. |
| Moonraker without Spoolman | Fake only. One `ext` slot with material unknown. |
| Bambu Lab AMS and external spool (`vt_tray`) | Fake only, from public protocol notes. |
| Every other printer type | Says it does not report loaded filament (tested). |

### MCP server

`gantrel-mcp` (stdio), and the Local Studio card that is the only way it starts a print. Details in [docs/MCP.md](docs/MCP.md). Every row is fake only: `tests/mcp/` drives the real server through the MCP SDK's in-process client against the fake printers in `tests/printers/fakes.py` and a fake Local Studio ask socket served by the test process.

| Part | Proven |
|---|---|
| The 32 tools list and answer through the MCP SDK (mcp 2.3.0) | Fake: in-process client, and `bin/gantrel-mcp` answering initialize and tools/list over stdio from a copy of the plugin without `scripts` and `tests` (the catalog's exclude), writing nothing in that copy. Each checkout gets its own environment, keyed on its resolved path (`tests/mcp/test_launcher.py`, with a stub `uv`). |
| A print starts only on the exact answer Start print, once, with a token bound to that job, file hash and printer | Fake (Moonraker fake). Don't start, Stop, a refusal, typed text and near misses ("start print", "Start print.") start nothing. |
| No answer in time withdraws the card; nothing starts. One 50 s budget covers the checks, the wait and the start, so the call ends under the client's 60 s, and an answer too late or checks too slow to start in time start nothing | Fake, with the budget shortened in the test, a slow fake status and a late answer. |
| While a start card is open, pause, cancel and emergency_stop on another printer still answer at once | Fake: a card held open through the in-process client; each stop returns within 2 s while the card is still open. The same test fails when the SDK is patched to run sync tools on the event loop. |
| A socket served by another process gets nothing, not even the ask token | Fake: `LOCAL_STUDIO_ASK_PID` set to another pid; the fake socket receives zero bytes. Linux (SO_PEERCRED) only; the macOS branch (LOCAL_PEERPID) is untested. |
| Outside Local Studio nothing starts and the reply says how to start it on the printer | Fake, with each of the three ask variables missing. |
| Refused before any card: printer busy, file replaced on the printer, local file changed, printer name pointed elsewhere, unknown or malformed job id, printer that can't start a stored file | Fake. The last one through the real Snapmaker fake: paired, uploaded, then refused with the ask socket never contacted. |
| Refused after the card when the printer starts something else or the file is swapped while the card is open | Fake. |
| One start or resume at a time per printer across every Gantrel MCP server on the computer (Local Studio runs one per thread): a lock file per printer, held with `flock` from the re-check after the answer to the printer's reply. A start that can't get it within the 50 s budget starts nothing and is logged as `timeout` | Fake: two jobs on one printer answered together from two threads, each with its own in-process lock, send one start (the other is refused on its re-check); a second process holding the printer's lock makes the start give up within its budget. Linux only; macOS `flock` is untested. |
| The card holds no tool argument | Fake: an injection string as the job id, in the upload's folder, in a file name, as a plan id and as a material never reaches a card or the log. |
| Upload records the material the file was sliced for: a material argument that disagrees with the file's `filament_type` is refused, with nothing sent or recorded. Compared by family, including families Gantrel's slicer has no defaults for (PLA-CF, PETG-CF, PA, PA-CF, PC and the rest), and a name like PA6-CF counts as PA-CF | Fake: a PETG file uploaded as PLA, a PLA-CF file uploaded as PLA, and a PA6-CF file uploaded as PA-CF and as PA, through the MCP tool. |
| Slice ends inside the MCP call: a slicer still running at 45 s is killed, with the processes it started, and the tool refuses and says to slice in the slicer app | Fake: a slow fake slicer that starts a helper, with the limit shortened in the test; both processes are gone when the call returns. A flatpak or AppImage slicer is untested. |
| One upload at a time per printer through the MCP tool, sharing the start lock: a second upload while one runs is refused and sends nothing. Over USB serial, a file too big to send in 35 s (at a quarter of the baud rate) is refused before the port opens | Fake: a held Moonraker upload and a second one to the same printer; the Marlin pty fake with a 20,000-line file (refused, port never opened) and a small one (sent). The rate is an assumption, not measured on a real board. |
| Resume only of a paused print Gantrel uploaded, on the answer Resume print | Fake. |
| The printers skill leads to `print_start` inside Local Studio: step 7 uploads with the `upload` tool, the calibration and paused-by-guard lines match step 8, and the CLI's `upload` and `calibrate --upload` NEXT lines name `print_start <job id>` (the model's shell gets no Local Studio variables, so the line always names both routes) | Skill text test and the CLI's NEXT line with the Local Studio variables set. No model has run the skill in Local Studio yet. |
| prints.log (0600) records every attempt and never the token; `gantrel-printer prints` lists it | Fake. |
| File arguments: inside home or the working folder, links out refused, size caps | Unit tests with HOME and the working folder moved into a temp folder. |
| `solid_build` and `solid_measure` give the `gantrel-solid` CLI's result (the plate, built and measured); a job through `..` and a design outside home and the working folder are refused. They never touch a printer | Real: `python -m gantrel_mcp` over stdio JSON-RPC with the real SolidCraft and stone (`tests/solid/test_mcp.py`). |
| `parts_doctor`, `parts_search`, `parts_show`, `parts_match_pcb`, `parts_place`, `parts_unplace` query the local KiCad 3D catalog and stage Studio overlays; `.kicad_pcb` paths outside home/cwd and `..` jobs are refused; none download files or touch a printer | Unit tests through the MCP SDK in-process client against a scratch cache (`tests/parts/test_parts_mcp.py`). |

Not checked yet: a real Local Studio thread showing the card and a person clicking it; any MCP start on a real printer; the server under Claude Code, Codex or Grok Bot.

### KiCad 3D electronics parts library

`gantrel-parts` with the pinned `codepawl/kicad-3d-glb` revision (`a0781948aa2016bf76cd04011dc1f7f6950d7b6a`, 1,449 parts, CC-BY-SA-4.0, fetched on demand with `--yes`) and Gantrel Studio's plain glTF 2.0 binary overlay (`glb.js`). Details in [docs/PARTS.md](docs/PARTS.md).

| Part | Proven |
|---|---|
| `doctor` reports missing/verified cache without network; `fetch` without `--yes` downloads nothing; tampered SHA256, corrupt GLBs, off-host URLs/redirects, path traversal, and symlinks are refused | Local HTTP stub (`tests/parts/test_parts.py`) plus live fetch against Hugging Face in a scratch cache (1,449 parts, SHA256 verified, USB-C `engine` GLB 297,280 bytes). |
| Offline search, Z-up CAD axis mapping, FDM/SLA/CNC panel cutouts and keepouts, and `.kicad_pcb` footprint/model matching (including Y-axis flip and `B.Cu` heights) | Unit tests (`tests/parts/test_parts.py`, `tests/parts/test_pcb.py`). |
| Gantrel Studio `/api/component/<tier>/<part_id>.glb` security gates, watcher reload, and Three.js `glb.js` PBR rendering | Server tests (`tests/studio/test_components.py`) and headless Chromium Playwright check at 1280 and 390 px with 3 live `codepawl/kicad-3d-glb` GLBs inside an enclosure STL (0 errors, 0 overflow). |

Not checked yet: `/parts` inside Local Studio on a local model (1.7B to 31B), and live physical enclosure prints sized from `gantrel-parts match-pcb`.

### Printer packs

`gantrel-printer pack check|show|export|import|list|remove`, and `slice`, `plan` and `check` with `--printer pack:<id>`. Details in [docs/PRINTERS.md](docs/PRINTERS.md#sharing-a-printer-setup). Everything here is tested with fixtures only (`tests/packs/`): no pack has been made from a real printer's tuned settings, printed with, or shared through a real pull request yet.

| Part | Proven |
|---|---|
| Schema, ranges and filament rules | Fixtures only: unknown keys at every level, missing and wrong types, out of range numbers, oversize file, strings and G-code, duplicate keys, and materials that break the check rules (temperatures, enclosure, hardened nozzle, direct drive, fan, retraction, flow) are each refused with the field path. |
| Privacy scan | Fixtures only: one test per pattern (IPv4, IPv6, MAC, email, credential URL, three kinds of home path, serial, access code, token, hex, camera URL, local host name, Wi-Fi name, user name), each refused with its field path and the match hidden; ordinary text passes. A password on a one-line unknown macro, an email in a macro's comment, an IP address beside a control character in a pack the schema refuses, and an email used as a key appear nowhere in `pack check`, `pack show`, either with `--json`, or `pack import`'s error. A pattern scan can miss private data written in other shapes, so reviewers still read `pack show`. |
| G-code policy | Fixtures only: every refused command, refused temperatures above the pack's limits, refused heater values that are not a plain number or one placeholder alone (`M104 S+400`, `M104 S{first_layer_temperature[0]}0`) and placeholders glued to digits, signs or other placeholders, a heater's own temperature placeholders only (`M104 S{travel_speed}`, `M140 S{temperature[0]}` and `BED_TEMP={temperature[0]}` refused), `M104`/`M109` `B` held to the hotend limit, macro temperatures in quotes (`START_PRINT EXTRUDER_TEMP="400"`, `START_PRINT "EXTRUDER_TEMP=400"`) or that do not read as a number, every allowed command, and findings for other commands, each with its line number. A backslash (`G28\nSAVE_CONFIG` written as one line) and a line over 200 characters are refused; `G92` with an axis is a finding, `G92 E0` passes. |
| Export, show, import, list, remove | Fixtures only: export from a fake paired K2 holds none of its private fields and never touches the keyring; import refuses a missing or wrong accept code, refusals, unaccepted findings and a different file under the same id; an installed file that changed is refused. A file holding JSON null or any other non-object is refused. Importing the same accepted file again, with or without `--replace`, keeps it and its accepted findings. `pack show` on a pack holding an email, password, token or IP prints neither the private text nor the pack's contents nor an accept code, in text or JSON, and shows every G-code line whole. |
| Slicing and planning with `pack:<id>` | Fixtures only: a fake slicer gets the pack's temperatures, retraction speed and flow ratio; a fake PrusaSlicer and a fake OrcaSlicer each get the material's flow cap (14 mm3/s for the community K2 PLA pack); the fake OrcaSlicer gets the pack's start and end G-code; an empty start or end block reaches both fake slicers as empty, never left out; a pack that keeps the K2's Orca machine with its own bed, height, nozzle, firmware and filament size gets those values in both fake slicers' settings; the sliced file uploads under its own name to a fake Moonraker printer; a PLA-CF pack slices and its file uploads by the exact NEXT line slice printed, recorded as PLA-CF; plan uses the pack's flow cap and speed limit. No real slicer run, no real print. |
| `profiles/community/creality-k2-pla.json` | Built from Gantrel's own K2 profile and PLA defaults; passes `pack check` (also in CI). Not printed as a pack. |
| `/setup-printer` skill | Its commands and flags match the CLI (test). Not yet run by a local model. |

## Not supported yet

- Making a part through `/gantrel` on LFM2.5-8B-A1B or LFM2.5-24B-A2B. In 5 runs the 8B always ran `stone status` first, then lost the request: three times it asked the user what to make, once it ran `stone new` and then wandered through the job files, once it printed the NEXT line as text instead of running it. The 24B on linux-workstation (split across CPU and GPU) never sent a token within Eukhe's 300 and 600 s stream timeouts, in 2 runs straight to Ollama and 2 through the controller.
- The skill's missing-`stone` stop is untested.
- Gantrel Studio inside Local Studio's browser panel, and on macOS.
- Everything in the README's planned list.
