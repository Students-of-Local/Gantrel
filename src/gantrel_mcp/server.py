"""Gantrel's MCP server, stdio only (docs/MCP.md).

Read tools: printers, printer_status, filaments, jobs, camera_snapshot, plan, check, risk, solid_measure.
Safe write tools: slice, upload (never starts), pause, cancel, emergency_stop, solid_build (never touches a
printer).
parts_product_export writes a bill of materials and buy links inside the product's folder and never
orders; it replaces an earlier export there, so it is marked destructive.
print_start and print_resume start or resume a print only after the person answers a Local Studio
card (gantrel_mcp.start). Every tool returns JSON text; an error is one plain sentence.

Nothing here writes to stdout except the MCP SDK: stdout is the protocol.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from gantrel_printer import cli, config, safety, slicing
from gantrel_printer.adapters import adapter_class
from gantrel_printer.errors import ConfigError, PrinterError, Refused, SafetyError

from . import __version__, files, printerlock, start

SNAPSHOT_MAX = 8 * 1024 * 1024
# An MCP call gets 60 s. A slice longer than SLICE_S is stopped, so the slicer never runs on after the
# client gives up. An upload over a slow link (USB serial) that can't send its file in UPLOAD_SEND_S is
# refused before the printer is touched; the rest of the call is kept for connecting and reading back.
SLICE_S = 45.0
UPLOAD_SEND_S = 35.0
# gantrel-solid, gantrel-forma and gantrel-parts calls longer than SUBPROC_S are stopped the same way.
SOLID_S = 50.0
FORMA_S = 50.0
PARTS_S = 50.0
BACKPLANE_S = 50.0
NOT_PLAIN = ("Cc", "Cf", "Cs", "Cn", "Zl", "Zp")   # as gantrel_parts.product: not shown as typed
GOALS = ("quality", "balanced", "speed")

INSTRUCTIONS = """Gantrel: plan, slice, upload and watch 3D prints on the person's paired printers.
Stop requests come first: for fire, smoke, a crash or "stop now" call emergency_stop; for anything
else wrong call pause (no permission needed); "cancel the print" is cancel.
A print starts only through print_start, which shows the person a card in Local Studio; it starts
only when they choose Start print there. Never say a print started unless print_start returned
outcome "started". Outside Local Studio print_start answers "not confirmed": tell the person how to
start it on the printer. Never try to start a print any other way."""

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
STOP = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)
# Writes local files and replaces an earlier bom.csv or links.md in the folder it is given, so a client asks.
REPLACE = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False)
ACT = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)


def dumps(data: dict) -> str:
    return json.dumps(data, indent=2, default=str)


def sentence(err: Exception) -> str:
    if isinstance(err, SafetyError):
        return f"REFUSED: {err}. Do not retry around this; tell the person what was refused."
    if isinstance(err, PrinterError):
        return f"ERROR ({err.code}): {err}. Tell the person this and follow its advice."
    return f"ERROR: {err}"


def plain_errors(fn):
    """Turn the package's errors into one plain sentence the model reads (is_error on the result)."""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except ToolError:
            raise
        except (PrinterError, ValueError) as err:
            raise ToolError(sentence(err)) from None
    return run


def _printer(name: str):
    adapter = cli.open_printer(name)
    return adapter, cli.snapshot_cfg(adapter)


def plan_summary(p: dict) -> dict:
    e, c = p["estimate"], p["check"]
    return {"printer": p["printer"], "material": p["material"], "low_s": e.get("low_seconds"),
            "high_s": e.get("high_seconds"), "grams": e.get("filament_g"),
            "pass": sum(r["status"] == "pass" for r in c["rules"]), "warn": len(c["warns"]),
            "fail": len(c["fails"])}


def solid(*args: str) -> dict:
    """Run gantrel-solid in this Python and return its JSON line. A refusal (exit 2) is an error; a build that
    failed a command or a print check is a result the model reads and fixes."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("LOCAL_STUDIO_ASK")}
    try:
        code, out, err = slicing.run_slicer([sys.executable, "-m", "gantrel_solid", *args], SOLID_S, env=env)
    except subprocess.TimeoutExpired:
        raise Refused(f"gantrel-solid {args[0]} took longer than {SOLID_S:.0f} s, so Gantrel stopped it",
                      f"Run gantrel-solid {args[0]} in a terminal, where the MCP time limit does not apply") from None
    try:
        data = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        data = None
    if not isinstance(data, dict):
        raise PrinterError(f"gantrel-solid {args[0]} printed no result (exit {code})", err.strip()[-300:])
    if code == 2:
        raise Refused(data.get("error", "gantrel-solid refused"))
    return data


def forma(*args: str) -> dict:
    """Run gantrel-forma in this Python and return its JSON line. Never touches a printer."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("LOCAL_STUDIO_ASK")}
    try:
        code, out, err = slicing.run_slicer([sys.executable, "-m", "gantrel_forma", *args], FORMA_S, env=env)
    except subprocess.TimeoutExpired:
        raise Refused(f"gantrel-forma {args[0]} took longer than {FORMA_S:.0f} s, so Gantrel stopped it",
                      f"Run gantrel-forma {args[0]} in a terminal, where the MCP time limit does not apply") from None
    try:
        data = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        data = None
    if not isinstance(data, dict):
        raise PrinterError(f"gantrel-forma {args[0]} printed no result (exit {code})", err.strip()[-300:])
    if code == 2:
        raise Refused(data.get("error", "gantrel-forma refused"))
    return data


def parts(*args: str) -> dict:
    """Run gantrel-parts in this Python and return its JSON line. Never touches a printer or downloads files."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("LOCAL_STUDIO_ASK")}
    try:
        code, out, err = slicing.run_slicer([sys.executable, "-m", "gantrel_parts", *args], PARTS_S, env=env)
    except subprocess.TimeoutExpired:
        raise Refused(
            f"gantrel-parts {args[0]} took longer than {PARTS_S:.0f} s, so Gantrel stopped it",
            f"Run gantrel-parts {args[0]} in a terminal, where the MCP time limit does not apply",
        ) from None
    try:
        data = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        data = None
    if not isinstance(data, dict):
        raise PrinterError(f"gantrel-parts {args[0]} printed no result (exit {code})", err.strip()[-300:])
    if code == 2:
        raise Refused(data.get("error", "gantrel-parts refused"))
    answer = code == 1 and args[0] in ("compat", "product") and "result" in data  # a "no" or "fail" is an answer
    if code != 0 and args[0] != "doctor" and not answer:
        raise PrinterError(data.get("error", f"gantrel-parts {args[0]} failed (exit {code})"))
    return data


def backplane(*args: str) -> dict:
    """Run gantrel-backplane in this Python and return its JSON line. Exit 2 is a refusal; exit 1 with
    a valid JSON object (such as doctor missing a binary or fab-check finding issues) returns that dict."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("LOCAL_STUDIO_ASK")}
    try:
        code, out, err = slicing.run_slicer([sys.executable, "-m", "gantrel_backplane", *args], BACKPLANE_S, env=env)
    except subprocess.TimeoutExpired:
        raise Refused(
            f"gantrel-backplane {args[0]} took longer than {BACKPLANE_S:.0f} s, so Gantrel stopped it",
            f"Run gantrel-backplane {args[0]} in a terminal, where the MCP time limit does not apply",
        ) from None
    try:
        data = json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        data = None
    if not isinstance(data, dict):
        raise PrinterError(f"gantrel-backplane {args[0]} printed no result (exit {code})", err.strip()[-300:])
    if code == 2:
        raise Refused(data.get("error", "gantrel-backplane refused"))
    return data


def export_dir(base: Path, out) -> Path:
    """The folder `out` names inside the product folder `base`: a relative name with no '..' and no link at any
    step, so the files land only where the product lives. ConfigError otherwise."""
    fix = "Give a folder name inside the product's folder, such as export"
    if not isinstance(out, str) or not out.strip() or any(unicodedata.category(c) in NOT_PLAIN for c in out):
        raise ConfigError("the out folder is empty or has control, format or line-separator characters", fix)
    rel = Path(out)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        raise ConfigError(f"out {files.shown(out)} is not a folder inside the product's folder", fix)
    p = base
    for part in rel.parts:
        p = p / part
        if p.is_symlink():
            raise ConfigError(f"out {files.shown(out)} goes through the link {files.shown(p.relative_to(base))}", fix)
    return base / rel


def _product_parts(tool: str, *args: str) -> dict:
    """gantrel-parts product, with a product-file refusal pointing back at `tool`. A timeout or a refusal of
    another kind keeps its own advice."""
    try:
        return parts("product", *args)
    except Refused as err:
        if not str(err).startswith("product:"):
            raise
        raise Refused(str(err), f"Fix that field in the product file, then call {tool} again") from None


def _fail_next(tool: str) -> str:
    return f"Fix each error in findings (parts_device and parts_compat show the facts), then call {tool} again"


def _said(r: dict) -> str:
    """The suffix the product tools add for the warnings and notes in findings."""
    said, text = {f["level"] for f in r.get("findings", [])}, ""
    if "warn" in said:
        text += ". Tell the person each warning before they build it"
    if "note" in said:
        text += ". Pass the notes on to the person: each is a check the library could not make."
    return text
def build() -> MCPServer:
    mcp = MCPServer("Gantrel", instructions=INSTRUCTIONS, version=__version__, log_level="WARNING")

    def tool(annotations):
        def wrap(fn):
            mcp.tool(annotations=annotations, structured_output=False)(plain_errors(fn))
            return fn
        return wrap

    # ------------------------------------------------------------ read

    @tool(READ)
    def printers() -> str:
        """List the paired printers: name, type, address and slicing model."""
        rows = [{"name": p.name, "type": p.type, "host": p.host, "port": p.port or adapter_class(p.type).default_port,
                 "model": p.model} for p in config.load_all().values()]
        return dumps({"printers": rows, "next": "printer_status <name>" if rows else
                      "No printers are paired. The person pairs one with: gantrel-printer pair"})

    @tool(READ)
    def printer_status(printer: str) -> str:
        """Read-only status of one paired printer: state, file, progress, temperatures."""
        adapter, before = _printer(printer)
        st = adapter.status()
        cli.save_if_changed(adapter, before)
        if st.state == "paused":
            nxt = "It is paused. Only the person resumes it: print_resume shows them a card in Local Studio"
        elif st.state == "printing":
            nxt = "Watch it with camera_snapshot. If it looks wrong: pause"
        else:
            nxt = "Check the bed is clear with camera_snapshot"
        return dumps({**st.to_dict(), "summary": st.summary(), "next": nxt})

    @tool(READ)
    def filaments(printer: str) -> str:
        """What filament is loaded in each slot of a printer (read-only): family, color, amount left."""
        adapter, before = _printer(printer)
        slots = adapter.filaments()
        cli.save_if_changed(adapter, before)
        return dumps({"printer": adapter.cfg.name, "slots": [s.to_dict() for s in slots],
                      "next": "Pick the slot whose family matches the print's filament; if two match, none does, "
                              "or the family is unknown, ask the person"})

    @tool(READ)
    def jobs() -> str:
        """Files uploaded with Gantrel (job records): job id, printer, file name, material, plan."""
        return dumps({"jobs": [j.__dict__ for j in safety.list_jobs()],
                      "next": "print_start <job id> asks the person to confirm a start in Local Studio"})

    @tool(READ)
    def camera_snapshot(printer: str) -> Image:
        """One camera frame from the printer, as an image."""
        adapter, before = _printer(printer)
        with tempfile.TemporaryDirectory(prefix="gantrel-cam-") as tmp:
            saved = adapter.snapshot(Path(tmp) / "frame.jpg")
            cli.save_if_changed(adapter, before)
            size = saved.stat().st_size
            if size > SNAPSHOT_MAX:
                raise PrinterError(f"the camera sent {size // 1024} KB, over Gantrel's {SNAPSHOT_MAX // 1024} KB "
                                   "limit for one frame")
            data = saved.read_bytes()
        return Image(data=data, format="png" if saved.suffix == ".png" else "jpeg")

    @tool(READ)
    def plan(path: str, printer: str, material: str, goal: str = "quality", load_axis: str | None = None) -> str:
        """Plan a print of an STL or 3MF: orientation, supports, settings, time, filament and a settings check.

        printer is a paired printer name or a profile key; material is PLA, PLA-CF, PETG, PETG-CF, ABS, ASA,
        TPU, PA, PA-CF, PC, PVA or HIPS. The result has a plan_id; pass it to upload so the person's start
        card shows the plan. Contacts no printer.
        """
        from gantrel_printer.plan import mesh as pmesh, optimize

        if goal not in GOALS:
            raise ValueError(f"goal must be one of {', '.join(GOALS)}")
        if load_axis not in (None, "x", "y", "z"):
            raise ValueError("load_axis must be x, y or z")
        model = files.checked(path, "model")
        prof = cli._plan_printer(printer)
        m = pmesh.load(model)
        try:
            p = optimize.plan(m, prof, material, goal, load_axis)
        except optimize.PlanRefused as err:
            return dumps({"refused": True, "reason": err.message, "fix": err.hint, **err.result,
                          "next": "Tell the person this printer and filament do not go together, and why"})
        p["plan_id"] = safety.save_plan(plan_summary(p))
        p["next"] = m.repair_advice or ("Tell the person the orientation, supports, time and filament. "
                                       f"Slice, then upload with plan_id {p['plan_id']}")
        return dumps(p)

    @tool(READ)
    def check(settings: dict, printer: str, material: str, model_path: str | None = None,
              goal: str | None = None) -> str:
        """Check print settings (the settings object from slice or plan) against the printer, the filament
        and, with model_path, the part. Contacts no printer.

        settings: a settings object, or the whole plan result, whose orientations turn the part the plan's way.
        """
        if goal is not None and goal not in GOALS:
            raise ValueError(f"goal must be one of {', '.join(GOALS)}")
        s = settings.get("settings", settings) if isinstance(settings, dict) else None
        if not isinstance(s, dict):
            raise ValueError("settings must be a settings object, like the one slice or plan returns")
        model = str(files.checked(model_path, "model")) if model_path else None
        prof, fil, g, turned, c = cli.check_settings(s, printer, material, model, goal, settings)
        return dumps({"printer": prof.key, "material": fil.name, "goal": g, "part_orientation": turned, **c,
                      "next": "Fix every failed rule as its advice says, then check again" if not c["ok"] else
                      "The settings pass; tell the person about any warnings"})

    @tool(READ)
    def risk(path: str, printer: str | None = None, material: str = "PLA", supports: str = "auto",
             brim_mm: float = 0.0, orient: str | None = None, plan: dict | None = None) -> str:
        """Predict whether an STL or 3MF will fail to print, and why: twelve rules and a verdict (will_fail,
        at_risk or should_print), as gantrel-printer risk --json does. Contacts no printer and slices nothing.

        printer: a paired printer name or a profile key (default generic-marlin-220). supports: off, auto or on.
        orient: best (the planner's orientation, the default; with supports off, the best verdict of its first
        five) or asis (as drawn). plan: the whole plan result, to judge the original part turned the plan's way
        (then leave orient out).
        """
        from gantrel_printer.plan import risk as prisk

        if supports not in prisk.SUPPORTS:
            raise ValueError(f"supports must be one of {', '.join(prisk.SUPPORTS)}")
        if orient is not None and orient not in prisk.ORIENTS:
            raise ValueError(f"orient must be one of {', '.join(prisk.ORIENTS)}")
        model = files.checked(path, "model")
        rep = cli.risk_for(str(model), printer, material, supports, brim_mm, orient, plan)
        return dumps({**rep, "next": cli.RISK_NEXT[rep["verdict"]]})

    # ------------------------------------------------------------ write, never starts

    @tool(WRITE)
    def slice(path: str, printer: str, material: str = "PLA", quality: str = "standard") -> str:
        """Slice an STL or 3MF for a paired printer with its profile. Writes the G-code next to the model.
        A slice that takes longer than 45 s is stopped and refused: the person slices it in their slicer app."""
        if quality not in slicing.QUALITY:
            raise ValueError(f"quality must be one of {', '.join(slicing.QUALITY)}")
        model = files.checked(path, "model")
        cfg = config.get(printer)
        prof = slicing.profile_for(cfg.model, cfg.type)
        mat = slicing.material(material)
        s = slicing.settings(prof, mat, quality)
        try:
            gcode, used, _ = slicing.slice_model(model, model.parent, prof, s, timeout=SLICE_S)
        except slicing.SliceTimeout:
            raise Refused(f"slicing {model.name} took longer than {SLICE_S:.0f} s, so Gantrel stopped the slicer",
                          "Ask the person to slice it in their slicer app (PrusaSlicer or OrcaSlicer) and save the "
                          "G-code, then upload that file") from None
        facts = slicing.gcode_facts(gcode)
        return dumps({"gcode": str(gcode), "slicer": used, "settings": s, **facts,
                      "next": f"upload {gcode} to {cfg.name} (add the plan_id if you planned it)"})

    @tool(WRITE)
    def upload(path: str, printer: str, material: str | None = None, plan_id: str | None = None) -> str:
        """Send a sliced file to a paired printer and record the job. Never starts the print.

        material: the filament it was sliced for, used only if the file doesn't say. When the file names its
        filament, a different material here is refused. plan_id: from the plan tool, so the person's start
        card shows the plan. One upload at a time per printer; over USB serial, a file too big to send in
        35 s is refused.
        """
        gcode = files.checked(path, "gcode")
        summary = safety.load_plan(plan_id) if plan_id else None
        name = config.get(printer).name
        # One upload, start or resume at a time per printer, across every Gantrel server on this computer:
        # a retry after a client timeout must not open the printer while the first upload still runs.
        try:
            lock = printerlock.acquire(name)
        except printerlock.Busy:
            raise Refused(f"another upload, start or resume on {name} is still running, so nothing was sent",
                          "Wait for it to finish, then call jobs to see whether the file is already there") from None
        try:
            job, adapter = cli.upload_file(name, gcode, None, material, plan=summary, record_slot=True,
                                           max_transfer_s=UPLOAD_SEND_S)
        finally:
            printerlock.release(lock)
        return dumps({"job": job.id, "printer": job.printer, "remote_name": job.remote_name,
                      "sha256": job.sha256, "material": job.material, "slot": job.slot, "plan": job.plan,
                      "started": False,
                      "next": f"It has NOT started. In Local Studio, call print_start {job.id}: the person sees a "
                              f"card and starts it there. Elsewhere: {adapter.start_by_hand(job.remote_name)}"})

    @tool(STOP)
    def pause(printer: str) -> str:
        """Pause the print now. Safe: needs no permission."""
        adapter, _ = _printer(printer)
        adapter.pause()
        return dumps({"paused": adapter.cfg.name, "next": "Tell the person it is paused. Only they resume it "
                      "(print_resume shows them a card in Local Studio)"})

    @tool(STOP)
    def cancel(printer: str) -> str:
        """Cancel the current print."""
        adapter, _ = _printer(printer)
        adapter.cancel()
        return dumps({"cancelled": adapter.cfg.name, "next": f"printer_status {adapter.cfg.name}"})

    @tool(STOP)
    def emergency_stop(printer: str) -> str:
        """Emergency stop: the strongest stop the printer offers over the network. For fire, smoke, a crash."""
        adapter, _ = _printer(printer)
        did = adapter.emergency_stop()
        return dumps({"estop": adapter.cfg.name, "result": did, "next": "Tell the person what happened now"})

    # ------------------------------------------------------------ SolidCraft parts: never touch a printer

    @tool(WRITE)
    def solid_build(design: str, job: str = "solid-job") -> str:
        """Build a SolidCraft design (a JSON file of modeling commands, docs/SOLIDCRAFT.md) into part.step,
        part.stl and part.3mf in <job>/build/, and run the print checks on the STL. job must be a folder inside
        the working folder. A failing command comes back with its index; a failed check with its fix."""
        r = solid("build", str(files.checked(design, "design")), "--job", job)
        if r.get("ok"):
            r["next"] = "solid_measure the part.step and compare size_mm with the asked sizes (within 0.1 mm)"
        elif "index" in r:
            r["next"] = f"Fix commands[{r['index']}] as the error says, write the design again and build again"
        elif r.get("fixes"):
            r["next"] = "Change the design as each fix says and build again"
        else:
            r["next"] = "Tell the person the error"
        return dumps(r)

    @tool(READ)
    def solid_measure(path: str) -> str:
        """Bounding box size in mm and volume of a STEP, STL or 3MF, to check a part against the asked sizes."""
        r = solid("measure", str(files.checked(path, "model")))
        r["next"] = ("Every size_mm value must be within 0.1 mm of the asked size; if one is not, fix the design"
                     if r.get("ok") else "Tell the person the error")
        return dumps(r)

    # ------------------------------------------------------------ Forma parts: pure-Rust/WASM, never touches a printer

    @tool(READ)
    def forma_spec(dialect: str = "pipe", gbnf: bool = False) -> str:
        """Return Forma's compact language reference (~355 tokens) or formal GBNF grammar for constrained decoding."""
        if dialect not in ("pipe", "compact"):
            raise ValueError("dialect must be pipe or compact")
        argv = ["spec", "--dialect", dialect, "--json"]
        if gbnf:
            argv.append("--gbnf")
        r = forma(*argv)
        r["next"] = ("Use the grammar for constrained decoding or write a millimeter .forma script and call forma_build"
                     if r.get("ok") else "Ask the person to run `gantrel-forma doctor`")
        return dumps(r)

    @tool(WRITE)
    def forma_build(design: str, job: str = "forma-job", size: int = 512) -> str:
        """Build a millimeter Forma-Pipe design (.forma) into part.stl, part.3mf, part.step, part.glb, preview.png
        and blueprint.svg in <job>/build/, and run the print checks on the STL. job must be inside the working folder."""
        r = forma("build", str(files.checked(design, "design")), "--job", job, "--size", str(int(size)))
        if r.get("ok"):
            r["next"] = "Call forma_preview to inspect the 4-view PNG and verify size_mm matches the asked sizes"
        elif r.get("fixes"):
            r["next"] = "Change the .forma script as each fix says and call forma_build again"
        else:
            r["next"] = "Fix the reported Forma error in the .forma script or tell the person if Forma is not installed"
        return dumps(r)

    @tool(READ)
    def forma_measure(path: str) -> str:
        """Bounding box size in mm, volume, and Euler genus of a .forma script or STL mesh."""
        kind = "design" if Path(path).suffix.lower() == ".forma" else "model"
        r = forma("measure", str(files.checked(path, kind)))
        r["next"] = ("Compare size_mm and genus against the asked dimensions and through-holes"
                     if r.get("ok") else "Tell the person the error")
        return dumps(r)

    @tool(READ)
    def forma_preview(path: str, size: int = 512) -> Image:
        """Render a zero-GPU 4-view studio PNG (Front, Right, Top, Iso) of a .forma script (or mesh with native forma)."""
        kind = "design" if Path(path).suffix.lower() == ".forma" else "model"
        checked = files.checked(path, kind)
        with tempfile.TemporaryDirectory(prefix="gantrel-forma-") as tmp:
            out_png = Path(tmp) / "preview.png"
            r = forma("preview", str(checked), "--out", str(out_png), "--size", str(int(size)))
            if not r.get("ok") or not out_png.is_file():
                raise PrinterError(r.get("error") or "Forma preview produced no image")
            nbytes = out_png.stat().st_size
            if nbytes > SNAPSHOT_MAX:
                raise PrinterError(f"preview PNG is {nbytes // 1024} KB, over Gantrel's {SNAPSHOT_MAX // 1024} KB limit")
            data = out_png.read_bytes()
        return Image(data=data, format="png")

    # ------------------------------------------------------------ KiCad 3D parts: offline cache, never touches a printer

    @tool(READ)
    def parts_doctor() -> str:
        """Check the local KiCad 3D electronics catalog cache (codepawl/kicad-3d-glb, CC-BY-SA-4.0). Read-only, offline."""
        r = parts("doctor", "--json")
        r["next"] = (
            "Catalog ready: use parts_search, parts_show or parts_match_pcb"
            if r.get("ok")
            else "Ask the person to run `gantrel-parts fetch --yes` to download the pinned catalog metadata"
        )
        return dumps(r)

    @tool(READ)
    def parts_search(
        query: str = "",
        kind: str | None = None,
        category: str | None = None,
        package: str | None = None,
        max_x_mm: float | None = None,
        max_y_mm: float | None = None,
        max_z_mm: float | None = None,
        limit: int = 20,
    ) -> str:
        """Search the cached 1,449-part KiCad 3D electronics library offline (USB-C, RJ45, RF modules, switches, displays, ICs)."""
        argv = ["search", f"--limit={limit}", "--json"]
        for flag, val in (
            ("--kind", kind),
            ("--category", category),
            ("--package", package),
            ("--max-x", max_x_mm),
            ("--max-y", max_y_mm),
            ("--max-z", max_z_mm),
        ):
            if val is not None:
                argv.append(f"{flag}={val}")
        argv.extend(["--", query])
        r = parts(*argv)
        r["next"] = "Call parts_show <id> for exact DFM panel cutout, keepout envelope and SolidCraft citation"
        return dumps(r)

    @tool(READ)
    def parts_show(
        part_id: str,
        process: str = "fdm",
        fit: str = "clearance",
        clearance_mm: float | None = None,
    ) -> str:
        """Exact dimensions (mm), Z-up CAD keepout, DFM panel cutout and CC-BY-SA-4.0 citation for one KiCad 3D part."""
        argv = ["show", f"--process={process}", f"--fit={fit}", "--json"]
        if clearance_mm is not None:
            argv.append(f"--clearance={clearance_mm}")
        argv.extend(["--", part_id])
        r = parts(*argv)
        r["next"] = "Copy cutout.citation into your SolidCraft design sources; use parts_place to preview in Gantrel Studio"
        return dumps(r)

    @tool(READ)
    def parts_match_pcb(path: str, process: str = "fdm", fit: str = "clearance") -> str:
        """Match a .kicad_pcb file's footprints and 3D models to exact KiCad 3D parts, heights and panel cutouts."""
        pcb_file = files.checked(path, "pcb")
        r = parts("match-pcb", f"--process={process}", f"--fit={fit}", "--", str(pcb_file))
        r["next"] = (
            "Use recommended_min_internal_height_mm and each connector's cutout when sizing the enclosure; "
            "stage parts in Gantrel Studio with parts_place or `gantrel-parts place-pcb`"
        )
        return dumps(r)

    @tool(WRITE)
    def parts_place(
        part_id: str,
        job: str = "solid-job",
        x_mm: float = 0.0,
        y_mm: float = 0.0,
        z_mm: float = 0.0,
        rz_deg: float = 0.0,
        flip_x: bool = False,
        label: str | None = None,
        tier: str = "engine",
    ) -> str:
        """Stage a KiCad 3D component in <job>/components.json so Gantrel Studio renders it in 3D alongside the part."""
        argv = [
            "place",
            f"--job={job}",
            f"--x={x_mm}",
            f"--y={y_mm}",
            f"--z={z_mm}",
            f"--rz={rz_deg}",
            f"--tier={tier}",
        ]
        if flip_x:
            argv.append("--flip-x")
        if label is not None:
            argv.append(f"--label={label}")
        argv.extend(["--", part_id])
        r = parts(*argv)
        r["next"] = (
            "Open Gantrel Studio (`gantrel-studio --job <job> --detach`) to inspect the 3D overlay"
            if r.get("glb_cached")
            else f"Ask the person to fetch the GLB first: {r.get('fetch_hint')}"
        )
        return dumps(r)

    @tool(WRITE)
    def parts_unplace(target: str, job: str = "solid-job") -> str:
        """Remove a staged electronic component (by label or part id) from <job>/components.json."""
        r = parts("unplace", f"--job={job}", "--", target)
        r["next"] = "Gantrel Studio reloads automatically when components.json changes"
        return dumps(r)

    # ------------------------------------------------------------ device library: cited facts, never touches a printer

    @tool(READ)
    def parts_devices(kind: str | None = None) -> str:
        """List the device library's boards, sensors, displays and modules, with their port ids."""
        r = parts("devices", "--json", *([f"--kind={kind}"] if kind is not None else []))
        r["next"] = "Call parts_device <id> for its ports and sources, then parts_compat DEV:PORT DEV:PORT"
        return dumps(r)

    @tool(READ)
    def parts_device(device_id: str) -> str:
        """One device's ports, connectors, logic and power voltages, I2C addresses, and the pages they come from."""
        r = parts("device", "--json", "--", device_id)
        r["next"] = "Call parts_compat <this id>:<port> with another device's port to see if they join"
        return dumps(r)

    @tool(READ)
    def parts_compat(a: str, b: str) -> str:
        """Whether two ports ("device:port") join directly, by a listed cable, through an adapter, or not, with
        the pin-by-pin wiring and the reasons."""
        r = parts("compat", "--json", "--", a, b)
        r["next"] = {"direct": "Join them as wiring shows", "cable": "Join them as wiring shows",
                     "adapter": f"Tell the person it needs: {', '.join(r.get('needs', []))}; wiring lists each pin",
                     }.get(r.get("result"), "They do not join as listed: reasons say why. Pick another port or device")
        if r.get("notes"):
            r["next"] += ". Pass the notes on to the person."
        return dumps(r)

    @tool(READ)
    def parts_product_check(path: str) -> str:
        """Check a whole product.json: every connection, then each bus's I2C addresses, power source, voltages,
        current budget and logic levels. A product that fails is an answer, with each error in findings."""
        real = files.checked(path, "product")
        r = _product_parts("parts_product_check", "check", "--json", "--", str(real))
        if r.get("result") == "fail":
            r["next"] = _fail_next("parts_product_check")
        else:
            r["next"] = "It passes"
        r["next"] += _said(r)
        return dumps(r)

    @tool(REPLACE)
    def parts_product_export(path: str, out: str = "export") -> str:
        """Check a product.json, then write bom.csv and links.md into `out`, a folder inside the product's
        folder, and run the molding check on its enclosure. Gantrel never orders, quotes or pays: the links
        open supplier pages for the person. It replaces an earlier bom.csv and links.md in `out`. A product that
        fails writes nothing, with each error in findings."""
        real = files.checked(path, "product")
        target = export_dir(real.parent, out)
        r = _product_parts("parts_product_export", "export", "--json", "--out", str(target), "--", str(real))
        if r.get("result") == "fail":
            r["next"] = _fail_next("parts_product_export")
        else:
            where = target.relative_to(real.parent).as_posix()
            r["next"] = (f"Give the person bom.csv and links.md in {where}; the links open supplier pages and "
                         "Gantrel never orders")
            dfm = r.get("dfm")
            if dfm:
                r["next"] += f". Molding: {dfm['verdict']} on the {dfm['pull']} pull"
                if dfm["verdict"] in ("at_risk", "needs_changes"):
                    r["next"] += ". Tell the person each molding finding before they ask for a quote"
        r["next"] += _said(r)
        return dumps(r)

    # ------------------------------------------------------------ Backplane hardware: never order or touch a printer

    @tool(READ)
    def backplane_doctor() -> str:
        """Check whether Backplane (backplane-hub, backplane) and kicad-cli are installed. Installs nothing."""
        r = backplane("doctor", "--json")
        r["next"] = ("Backplane is ready" if r.get("ok") else
                     "Tell the person the install steps; never install Backplane without their confirmation")
        return dumps(r)

    @tool(READ)
    def backplane_inspect(path: str) -> str:
        """Inspect a Backplane/KiCad/RTL/firmware hardware project: PCB Edge.Cuts, mounting holes, fab DFM,
        .fab.json checks, Tiny Tapeout/RTL static checks, and firmware manifests. Read-only."""
        r = backplane("inspect", "--", str(files.checked_dir(path)))
        r["next"] = ("Project checks passed; use backplane_enclosure to generate a matching SolidCraft case"
                     if r.get("ok") else "Fix the listed items and run backplane_inspect again")
        return dumps(r)

    @tool(READ)
    def backplane_fab_check(path: str) -> str:
        """Validate Backplane .fab.json manufacturing specs against options and live .kicad_pcb geometry.
        Read-only: never places an order or spends money."""
        r = backplane("fab-check", "--", str(files.checked_dir(path, allow_file_kind="fab")))
        r["next"] = ("Fab spec checks passed" if r.get("ok") else "Fix the listed fab spec issues before ordering")
        return dumps(r)

    @tool(READ)
    def backplane_gate(checkpoint: str) -> str:
        """Verify a Backplane/KiCad hardware checkpoint JSON report (ERC=0, DRC=0, open_links=0, refilled
        copper zones, fab minimums, and 3D enclosure clearance) before Gerber or STEP release. Read-only."""
        r = backplane("gate", "--", str(files.checked(checkpoint, "checkpoint")))
        r["next"] = ("Hardware checkpoint gate passed; ready for Gerber/STEP export or enclosure checks"
                     if r.get("ok") else "Fix every failed checkpoint gate item before continuing")
        return dumps(r)

    @tool(WRITE)
    def backplane_enclosure(
        path: str,
        out: str = "solid-job/design.json",
        clearance: float = 0.5,
        wall: float = 2.4,
        height: float = 14.0,
        boss_height: float = 3.0,
    ) -> str:
        """Generate a SolidCraft enclosure design.json sized to a .kicad_pcb's Edge.Cuts and mounting holes.
        Writes only inside the working folder. Contacts no printer and places no order."""
        target = files.checked_dir(path, allow_file_kind="pcb")
        r = backplane(
            "enclosure",
            f"--clearance={clearance}",
            f"--wall={wall}",
            f"--height={height}",
            f"--boss-height={boss_height}",
            f"--out={out}",
            "--",
            str(target),
        )
        r["next"] = (f"Call solid_build with design={r.get('design_path', out)} to build STEP/STL/3MF and run print checks"
                     if r.get("ok") else "Tell the person the error")
        return dumps(r)

    # ------------------------------------------------------------ start and resume: the person decides
    # These stay plain def: mcp 2.3 runs a sync tool on a worker thread, so a card held open here never
    # delays pause, cancel or emergency_stop. An async def would run on the event loop and block them.

    @tool(ACT)
    def print_start(job_id: str) -> str:
        """Ask the person to start an uploaded job. In Local Studio a card appears; the print starts only if
        they choose Start print there. Never say it started unless the result's outcome is "started"."""
        return dumps(start.print_start(job_id))

    @tool(ACT)
    def print_resume(printer: str) -> str:
        """Ask the person to resume a paused print Gantrel uploaded. In Local Studio a card appears; the print
        resumes only if they choose Resume print there."""
        return dumps(start.print_resume(printer))

    return mcp


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.WARNING)
    build().run("stdio")
    return 0
