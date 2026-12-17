# Gantrel's MCP server

`gantrel-mcp` lets an assistant that speaks MCP (Local Studio's agents, Claude Code, Codex, Grok Bot)
plan, slice, upload and watch prints on the person's paired printers, and ask the person to start
one. It runs over stdio only. Source: `src/gantrel_mcp/`. Launcher: `bin/gantrel-mcp`.

Core safety rule (2026-11-22): Gantrel must print to printers, and "this process needs to be
secure and reviewable". So a print starts only when the person clicks Start print on a card in Local
Studio, and every attempt is written to a log the person can read.

## Tools

Every tool returns JSON text with a `next` field saying what to do next. An error is one plain
sentence: `REFUSED: ...` for a safety rule (do not retry around it), `ERROR (<code>): ...` for
anything else.

| Tool | Arguments | What it does |
|---|---|---|
| `printers` | none | Paired printers: name, type, address, model. Read-only. |
| `printer_status` | `printer` | State, file, progress, temperatures. Read-only. |
| `filaments` | `printer` | Loaded filament in each slot: family, color, amount left. Read-only. |
| `jobs` | none | Files uploaded with Gantrel (job records). Read-only. |
| `camera_snapshot` | `printer` | One camera frame, as an image (8 MB cap). Read-only. |
| `plan` | `path`, `printer`, `material`, `goal`, `load_axis` | Orientation, supports, settings, time, filament and check for an STL or 3MF. Returns a `plan_id`. Contacts no printer. |
| `check` | `settings`, `printer`, `material`, `model_path`, `goal` | Checks a settings object against the printer, filament and part. Pass the whole `plan` result to check the part turned the plan's way. Contacts no printer. |
| `risk` | `path`, `printer`, `material`, `supports`, `brim_mm`, `orient`, `plan` | Predicts whether an STL or 3MF will fail to print, and why: twelve rules and a verdict, as `gantrel-printer risk --json` returns them ([PRINTERS.md](PRINTERS.md#predicting-failure)). Pass the whole `plan` result to judge the part turned the plan's way. Contacts no printer and slices nothing. Read-only. |
| `slice` | `path`, `printer`, `material`, `quality` | Slices with the printer's profile; writes the G-code next to the model. A slice still running after 45 s is stopped (the slicer and every process it started) and refused: the person slices it in their slicer app. |
| `upload` | `path`, `printer`, `material`, `plan_id` | Sends a sliced file and records the job. Never starts it. The file's own `; filament_type` is the job's material; a `material` of another family (PLA-CF is not PLA) is refused, and `material` is used only when the file names none. With `plan_id`, the job keeps that plan's summary. It holds the printer's lock (step 6 below) for the whole upload, so a second upload, start or resume on that printer is refused meanwhile. Over USB serial, a file whose G-code lines can't be sent in 35 s, at a quarter of the baud rate, is refused before the port opens. |
| `pause` | `printer` | Pauses now. Needs no permission. |
| `cancel` | `printer` | Cancels the current print. |
| `emergency_stop` | `printer` | The strongest stop the printer offers over the network. |
| `print_start` | `job_id` | Asks the person to start the job, on a Local Studio card. |
| `print_resume` | `printer` | Asks the person to resume a paused print Gantrel uploaded, on a Local Studio card. |
| `solid_build` | `design`, `job` | Builds a SolidCraft design (a JSON file of modeling commands) into `<job>/build/` (STEP, STL, 3MF) and runs the print checks, as `gantrel-solid build` does. `job` must be inside the working folder. Stopped and refused after 50 s. Contacts no printer. |
| `solid_measure` | `path` | Bounding box size in mm and volume of a STEP, STL or 3MF. Read-only. |
| `parts_doctor` | none | Checks the local KiCad 3D electronics catalog cache (`codepawl/kicad-3d-glb`, CC-BY-SA-4.0). Read-only, offline. |
| `parts_search` | `query`, `kind`, `category`, `package`, `max_x_mm`, `max_y_mm`, `max_z_mm`, `limit` | Searches the cached 1,449-part KiCad 3D library offline. Read-only. |
| `parts_show` | `part_id`, `process`, `fit`, `clearance_mm` | Exact part dimensions (mm), Z-up CAD keepout, DFM panel cutout, and CC-BY-SA-4.0 SolidCraft citation. Read-only. |
| `parts_match_pcb` | `path`, `process`, `fit` | Matches a `.kicad_pcb` file's footprints and `(model ...)` entries to KiCad 3D parts, heights, and connector cutouts. Read-only. |
| `parts_place` | `part_id`, `job`, `x_mm`, `y_mm`, `z_mm`, `rz_deg`, `flip_x`, `label`, `tier` | Stages a KiCad 3D component in `<job>/components.json` for live 3D overlay in Gantrel Studio. Never downloads files or touches a printer. |
| `parts_unplace` | `target`, `job` | Removes a staged component (by label or part id) from `<job>/components.json`. |
| `parts_devices` | `kind` | Lists the device library: boards, sensors, displays and modules, with port ids. Read-only. |
| `parts_device` | `device_id` | One device's ports, connector, logic and power voltages, I2C addresses, and the pages each fact comes from. Read-only. |
| `parts_compat` | `a`, `b` | Whether two `device:port`s join directly, by a listed cable, through an adapter (wiring or a level shifter), or not, with pin-by-pin wiring and reasons. A `no` is an answer, not an error. Read-only. |
| `parts_product_check` | `path` | Checks a whole `product.json`: each connection, then each bus's I2C addresses, power source, voltages, current budget and logic levels. A `fail` is an answer with each error in `findings`; a malformed file is an error. Read-only. |
| `parts_product_export` | `path`, `out` | Checks the product, then writes `bom.csv` and `links.md` into `out` (default `export`), a folder inside the product's folder reached through no `..` and no link, and runs the molding check on its enclosure. A `fail` writes nothing and is an answer with each error in `findings`. Never orders, quotes or pays: the links open supplier pages for the person. Writes local files only, and replaces an earlier `bom.csv` and `links.md` in that folder, so it is marked destructive and a client asks first. |
| `backplane_doctor` | none | Checks whether `backplane-hub`, `backplane`, and `kicad-cli` are installed. Installs nothing. Read-only. |
| `backplane_inspect` | `path` | Inspects a Backplane/KiCad/RTL/firmware hardware project folder: PCB `Edge.Cuts`, mounting holes, fab DFM, `.fab.json` checks, Tiny Tapeout/RTL static checks, and firmware manifests. Read-only. |
| `backplane_fab_check` | `path` | Validates Backplane `.fab.json` manufacturing specs against option rules and live `.kicad_pcb` geometry. Read-only; never orders or spends money. |
| `backplane_gate` | `checkpoint` | Verifies a Backplane/KiCad hardware checkpoint JSON report (`ERC=0`, `DRC=0`, `open_links=0`, refilled zones, fab minimums, 3D enclosure clearance). Read-only. |
| `backplane_enclosure` | `path`, `out`, `clearance`, `wall`, `height`, `boss_height` | Generates a SolidCraft enclosure `design.json` sized to a `.kicad_pcb`'s outline and mounting holes. Writes only inside the working folder; contacts no printer and places no order. |

File arguments (`path`, `model_path`, `design`) must name an existing regular file whose real location, after
following links, is inside the person's home folder or the server's working folder (never `/` itself).
A link inside home that points outside it is refused. Models are capped at 200 MB, sliced files at
500 MB, KiCad PCBs at 32 MB, SolidCraft designs and product files at 1 MB.

## How a print starts

`print_start(job_id)`, in `src/gantrel_mcp/start.py`:

1. Load the job record and connect to its printer. Refuse unless the printer is idle (or complete or
   cancelled), the printer name still points at the printer the file went to, the local file is
   unchanged, and the printer's copy has the size and time recorded at upload. Printers whose API
   can't start a stored file (Snapmaker, UltiMaker) are refused here.
2. If `LOCAL_STUDIO_ASK`, `LOCAL_STUDIO_ASK_TOKEN` or `LOCAL_STUDIO_ASK_PID` is missing, stop. The
   reply is "not confirmed: Gantrel starts a print only after the person confirms it in Local Studio"
   with where to start it on the printer.
3. Build the card from Gantrel's own records only: the paired printer's name and model, the file name
   on the printer, the first 12 hex of the file's SHA-256, the material and slot recorded at upload,
   and the plan summary (time range, grams, check pass, warn and fail counts) when the upload named a
   plan. Control characters are removed and each field is capped. It ends "Check the bed is clear and
   the right filament is loaded." The choices are exactly Start print and Don't start.
4. Connect to Local Studio's ask socket, check that the process serving it is `LOCAL_STUDIO_ASK_PID`
   (SO_PEERCRED on Linux, LOCAL_PEERPID on macOS) before sending anything, send the question, and wait.
   One 50 second budget covers the whole call, under the 60 seconds an MCP call gets: the wait gets
   what is left after the step 1 checks, minus 15 seconds kept for the checks and the start after the
   answer. If the step 1 checks leave no time to wait, no card is shown. On a timeout the connection
   closes, which takes the card away.
5. Only the exact answer Start print goes on. Typed text, Don't start, Stop (cancelled), a refusal, a
   different process on the socket, or no answer: nothing starts.
6. Take the printer's lock: a file per printer, `locks/<printer>.lock` in Gantrel's state folder
   (`~/.local/state/gantrel-printer/`, or `state/` under `$GANTREL_PRINTER_HOME`), held with `flock`
   from here to the printer's reply to the start. Local Studio runs one server per thread, so the
   lock is shared by every Gantrel server on the computer, and two cards answered together can't both
   find the printer idle. If another start, resume or upload holds it past the budget, nothing starts
   and the outcome is `timeout`. Check step 1 again, because the printer may have changed while the
   card was open. The start repeats those checks, so if the re-check took longer than what is left of
   the budget, nothing starts and the outcome is `timeout`. Then mint a single-use token in this
   process, bound to this job, its file's SHA-256 and the printer's identity, and spend it at once on
   the start. The token is never returned, printed or logged.
7. Append one line to `prints.log`.

While a card is open, the server still answers other calls: mcp 2.3 runs each sync tool on a worker
thread, so `pause`, `cancel` and `emergency_stop` never wait behind a card.

`print_resume(printer)` is the same flow for a paused print. The printer must be paused on a file
Gantrel uploaded (a job record whose content-hash name matches); a print started some other way can't
be resumed here. Its card asks "Resume this paused print?" with the choices Resume print and Don't
resume, and its token binds to that job record.

The upload names the file on the printer from the file's own name (letters, digits, dot, dash and
underscore only, up to 100 characters) plus the content hash. That name is the one card field the
assistant can shape, by choosing the file; a name with anything else in it is refused at upload. The
plan summary on the card is Gantrel's own numbers, but which plan is attached is the assistant's
choice at upload; upload refuses a plan made for another printer model or another filament.

## What is logged

`prints.log` in Gantrel's config folder (`~/.config/gantrel-printer/`, or `$GANTREL_PRINTER_HOME`),
mode 0600, one JSON line per attempt: time (UTC), action (start or resume), job id, printer, the first
12 hex of the file's SHA-256, the outcome (`started`, `declined`, `timeout`, `not_in_local_studio`,
`refused`, `error`), a short reason, and `LOCAL_STUDIO_CALLER` when Local Studio set one. A job id that
isn't one is logged as `(not a job id)`, never as the text the assistant sent. No token, ask token or
printer secret is ever written.

Read it with `gantrel-printer prints` (a table) or `gantrel-printer prints --json`.

## What this does not guarantee

From Local Studio's own guarantee (local-studio `docs/plugins.md`, "Questions from plugins" and
"Caller identity"): the protocol gives the model no way to answer the card, because the socket takes
only questions and only the person's click or typed text, in the app or on a paired phone, settles
one. A server the model puts in place of the socket gets no token and gives no answer to a plugin
that checks the peer pid, which Gantrel does.

Until Local Studio's per-session sandboxing ([local-studio#33](https://github.com/Students-of-Local/local-studio/issues/33))
lands, the model's bash runs as the same user as Local Studio and Gantrel. A model that attacks the
system itself is outside this guarantee: one that drives the desktop app, pairs a device, kills or
traces processes, reads the server's environment (`ps eww`) to take its ask token and raise questions
as Gantrel, writes Gantrel's state files, or calls the printer's own API with curl. The card protects
the honest path and makes every start reviewable; it is not a sandbox.

The card also can't tell what is on the bed. The person checks that.

## Registering the server

Point the client at the absolute path of `bin/gantrel-mcp` in your Gantrel checkout. It needs `uv`
on `PATH`; it keeps its Python environment in `${XDG_CACHE_HOME:-~/.cache}/gantrel/venv-<key>`, where
`<key>` is the `cksum` of the checkout's resolved path, so each checkout gets its own environment, and
it writes nothing in the checkout.

- **Local Studio:** nothing to do. The plugin's `plugin.toml` asks for `mcp-server` and `ask-user`;
  grant both on the consent sheet, and Local Studio starts the server for each thread with the ask
  variables. This is the only place `print_start` can start a print. The plugin's printers skill
  uploads with the `upload` tool there, whose `next` names `print_start`. The model's shell gets none
  of the ask variables, so the CLI's `upload` NEXT line names both routes: `print_start <job id>` in
  Local Studio, the printer anywhere else.
- **Claude Code:** `claude mcp add --scope user gantrel -- /path/to/Gantrel/bin/gantrel-mcp`
- **Codex:** `codex mcp add gantrel -- /path/to/Gantrel/bin/gantrel-mcp`
- **Grok Bot (grok CLI):** `grok mcp add --scope user gantrel /path/to/Gantrel/bin/gantrel-mcp`

In Claude Code, Codex and Grok Bot every tool works except that `print_start` and `print_resume`
answer "not confirmed": those clients have no Local Studio card, so the person starts the print on the
printer's screen or web page, as the reply says.

There is no HTTP transport. Reaching Gantrel from away from home waits on Local Studio's public-tools
consent ([local-studio#13](https://github.com/Students-of-Local/local-studio/issues/13)) and the tunnel rule in
[DIRECTION.md](DIRECTION.md).

## Proof

`tests/mcp/` drives the real server through the MCP SDK's in-process client against the fake printers
in `tests/printers/fakes.py` and a fake Local Studio ask socket. What is proven, and how, is in
[SUPPORTED.md](../SUPPORTED.md#mcp-server).
