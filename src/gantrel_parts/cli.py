"""gantrel-parts: pinned KiCad 3D electronic component catalog, search, and DFM cutout math."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import catalog, devices, export, manifest, pcb, pin, product


def emit(data: dict) -> None:
    print(json.dumps(data), flush=True)


def _cmd_doctor(args) -> int:
    info = catalog.doctor()
    if args.json:
        emit(info)
    elif info["cached"]:
        state = "verified" if info["verified"] else "modified"
        print(
            f"kicad-3d catalog {state}: {info['part_count']} parts at {info['metadata_path']} "
            f"(cached GLBs: {sum(info['cached_glbs'].values())})"
        )
        if not info["verified"]:
            print(f"Re-fetch pinned revision with: {info['fetch']['command']}")
    else:
        print(f"kicad-3d catalog not fetched ({info['metadata_path']})")
        print(f"Run: {info['fetch']['command']}")
        print(f"URL: {info['fetch']['url']}")
        print(f"SHA256: {info['fetch']['sha256']}")
    return 0 if info["ok"] else 1


def _cmd_fetch(args) -> int:
    if args.id is not None:
        res = catalog.fetch_part(args.id, tier=args.tier or "engine", yes=args.yes)
    else:
        if args.tier is not None:
            raise catalog.Refused("--tier requires --id <part_id>")
        res = catalog.fetch_catalog(yes=args.yes)
    emit(res)
    return 0


def _cmd_search(args) -> int:
    query = " ".join(args.query) if isinstance(args.query, list) else args.query
    res = catalog.search_parts(
        query,
        kind=args.kind,
        category=args.category,
        package=args.package,
        max_x_mm=args.max_x,
        max_y_mm=args.max_y,
        max_z_mm=args.max_z,
        limit=args.limit,
    )
    if args.json:
        emit(res)
    else:
        print(f"{res['shown']} of {res['total_matches']} matches ({pin.LICENSE}):")
        for p in res["parts"]:
            print(
                f"  {p['id']}  [{p['kind']}]  "
                f"{p['width_x_mm']}x{p['height_y_mm']}x{p['depth_z_mm']} mm (WxHxD)  {p['title']}"
            )
    return 0


def _cmd_show(args) -> int:
    res = catalog.show_part(
        args.id,
        process=args.process,
        fit=args.fit,
        clearance_mm=args.clearance,
    )
    if args.json:
        emit(res)
    else:
        p = res["part"]
        c = res["cutout"]
        print(f"{p['title']} ({p['id']})")
        print(f"  Size (W x H x D, Y-up): {p['width_x_mm']} x {p['height_y_mm']} x {p['depth_z_mm']} mm")
        print(f"  Z-up CAD keepout:       {c['keepout_cad_zup_mm']} mm ({c['process']} {c['fit']})")
        print(f"  Panel cutout (W x H):   {c['panel_cutout_mm']} mm")
        print(f"  Citation:               {c['citation']}")
    return 0


def _cmd_match_pcb(args) -> int:
    emit(pcb.match_pcb(Path(args.pcb), process=args.process, fit=args.fit))
    return 0


def _cmd_place(args) -> int:
    emit(
        manifest.place_part(
            args.job,
            args.id,
            x_mm=args.x,
            y_mm=args.y,
            z_mm=args.z,
            rz_deg=args.rz,
            flip_x=args.flip_x,
            label=args.label,
            tier=args.tier,
        )
    )
    return 0


def _cmd_place_pcb(args) -> int:
    emit(pcb.place_pcb(Path(args.pcb), args.job, z_mm=args.z, tier=args.tier, append=args.append))
    return 0


def _cmd_unplace(args) -> int:
    emit(manifest.unplace_part(args.job, args.target, remove_all=args.all))
    return 0


def _cmd_placed(args) -> int:
    res = manifest.list_placed(args.job)
    emit(res)
    return 0 if res["ok"] else 1


def _cmd_devices(args) -> int:
    lib = devices.load()
    rows = [{"id": i, "name": d["name"], "kind": d["kind"], "manufacturer": d.get("manufacturer"), "mpn": d.get("mpn"),
             "ports": [p["id"] for p in d["ports"]]}
            for i, d in sorted(lib["devices"].items()) if args.kind in (None, d["kind"])]
    if args.json:
        emit({"ok": True, "devices": rows})
    else:
        for r in rows:
            print(f"{r['id']:<16} {r['kind']:<8} {r['name']} (ports: {', '.join(r['ports'])})")
    return 0


def _cmd_device(args) -> int:
    lib = devices.load()
    d = lib["devices"].get(args.id)
    if d is None:
        raise catalog.Refused(f"unknown device {args.id!r}; see gantrel-parts devices")
    keys = sorted(set(devices.cite_keys(d)) | {d["datasheet"]})
    info = {"ok": True, "id": args.id, **d, "sources": {k: lib["sources"][k] for k in keys}}
    if args.json:
        emit(info)
        return 0
    chip = d.get("chip") or "not published"
    print(f"{args.id}: {d['name']} ({d['kind']}), {d.get('manufacturer')} {d.get('mpn')}, chip {chip}")
    for p in d["ports"]:
        pw = p.get("power") or {}
        power = f", {pw['role']} {pw.get('v', pw.get('range'))} V on {pw['signal']}" if pw else ""
        power += f", max {pw['max_ma']:g} mA" if pw.get("max_ma") else ""
        addr = f", I2C {' '.join(p['i2c_addresses'])}" if p.get("i2c_addresses") else ""
        logic = f"{p['logic_v']} V" if p.get("logic_v") else "not published"
        print(f"  port {p['id']}: {p['connector']}, pinout {p['pinout']}, logic {logic}{power}{addr}")
    print(f"  data sheet: {lib['sources'][d['datasheet']]}")
    return 0


def _cmd_product(args) -> int:
    lib = devices.load()
    if args.product_cmd == "export":
        r = export.export(args.path, lib, args.out)
        if args.json:
            emit(r)
        else:
            print(f"{r['name']}: {r['result']}")
            for f in r["files"]:
                print(f"  wrote {f}")
            if r["dfm"]:
                d = r["dfm"]
                print(f"  molding: {d['verdict']} on the {d['pull']} pull ({d['source']})")
            for f in r["findings"]:
                print(f"  {f['level']}: {f['text']}")
        return 1 if r["result"] == "fail" else 0
    # The enclosure sits next to the real product file, after links, as the MCP tool sees it.
    r = product.check(lib, product.load(args.path, lib), Path(os.path.realpath(args.path)).parent)
    if args.json:
        emit(r)
    else:
        print(f"{r['name']}: {r['result']}")
        for f in r["findings"]:
            print(f"  {f['level']}: {f['text']}")
        for n, bus in enumerate(r["buses"], 1):
            i2c = ", ".join(f"{i} {a}" for i, a in bus["i2c"].items())
            power = ", ".join(f"{s} from {w['source']} ({w['draw_ma']:g} mA known"
                              + (f" of {w['max_ma']:g})" if w["max_ma"] else ")") for s, w in bus["power"].items())
            print(f"  bus {n}: {' '.join(bus['ports'])}" + (f"; I2C {i2c}" if i2c else "")
                  + (f"; {power}" if power else ""))
    return 1 if r["result"] == "fail" else 0


def _cmd_compat(args) -> int:
    r = devices.compat(devices.load(), args.a, args.b)
    if args.json:
        emit(r)
    else:
        print(f"{r['a']} to {r['b']}: {r['result']}" + (f" via {r['via']}" if r["via"] else ""))
        for w in r["wiring"]:
            print(f"  {w['a_pin']} {w['a_signal']} -> {w['b_pin']} {w['b_signal']}")
        for label in ("needs", "reasons", "notes"):
            for line in r[label]:
                print(f"  {label[:-1]}: {line}")
    return 1 if r["result"] == "no" else 0


def make_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gantrel-parts",
        description=f"KiCad 3D electronics parts library ({pin.DATASET} @ {pin.REVISION[:12]}, {pin.LICENSE}).",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("doctor", help="check local catalog cache and pinned revision")
    d.add_argument("--json", action="store_true")

    f = sub.add_parser("fetch", help="download pinned catalog metadata or one part GLB (requires --yes)")
    f.add_argument("--yes", action="store_true", help="confirm the download")
    f.add_argument("--id", default=None, help="fetch a single part GLB by id instead of metadata.jsonl")
    f.add_argument("--tier", choices=pin.TIERS, default=None, help="GLB tier when --id is set (default: engine)")
    f.add_argument("--json", action="store_true", help="output JSON (always emitted by fetch)")

    s = sub.add_parser("search", help=f"search the cached {pin.PART_COUNT}-part KiCad 3D catalog offline")
    s.add_argument("query", nargs="*", default=[], help="free-text search query")
    s.add_argument("--kind", help="filter by kind (connector, ic-package, switch, rf-module, ...)")
    s.add_argument("--category", help="filter by KiCad category substring")
    s.add_argument("--package", help="filter by package substring (USB-C, RJ45, DIP-16, ...)")
    s.add_argument("--max-x", type=float, help="maximum width_x_mm")
    s.add_argument("--max-y", type=float, help="maximum height_y_mm")
    s.add_argument("--max-z", type=float, help="maximum depth_z_mm")
    s.add_argument("--limit", type=int, default=20, help="maximum results (1..100)")
    s.add_argument("--json", action="store_true")

    sh = sub.add_parser("show", help="show exact part dimensions, DFM cutout/keepout, and citation")
    sh.add_argument("id", help="exact part id")
    sh.add_argument("--process", choices=tuple(catalog.CLEARANCE_MM), default="fdm")
    sh.add_argument("--fit", choices=("snug", "clearance", "loose"), default="clearance")
    sh.add_argument("--clearance", type=float, default=None, help="override per-side clearance in mm")
    sh.add_argument("--json", action="store_true")

    mp = sub.add_parser("match-pcb", help="match .kicad_pcb footprints to 3D parts and compute heights/cutouts")
    mp.add_argument("pcb", help="path to a .kicad_pcb file")
    mp.add_argument("--process", choices=tuple(catalog.CLEARANCE_MM), default="fdm")
    mp.add_argument("--fit", choices=("snug", "clearance", "loose"), default="clearance")
    mp.add_argument("--json", action="store_true", help="output JSON (always emitted)")

    pl = sub.add_parser("place", help="stage one 3D part in <job>/components.json for Gantrel Studio")
    pl.add_argument("id", help="exact part id")
    pl.add_argument("--job", required=True, help="job directory inside the working folder")
    pl.add_argument("--x", type=float, default=0.0, help="X position in mm")
    pl.add_argument("--y", type=float, default=0.0, help="Y position in mm")
    pl.add_argument("--z", type=float, default=0.0, help="Z position in mm")
    pl.add_argument("--rz", type=float, default=0.0, help="Z rotation in degrees")
    pl.add_argument("--flip-x", action="store_true", help="mount upside down (for B.Cu underside parts)")
    pl.add_argument("--label", default=None, help="short component label (e.g. J1, U1)")
    pl.add_argument("--tier", choices=manifest.STUDIO_TIERS, default="engine")
    pl.add_argument("--json", action="store_true", help="output JSON (always emitted)")

    pp = sub.add_parser("place-pcb", help="match a .kicad_pcb and stage all matched parts in <job>/components.json")
    pp.add_argument("pcb", help="path to a .kicad_pcb file")
    pp.add_argument("--job", required=True, help="job directory inside the working folder")
    pp.add_argument("--z", type=float, default=0.0, help="top PCB surface Z height in mm")
    pp.add_argument("--tier", choices=manifest.STUDIO_TIERS, default="engine")
    pp.add_argument("--append", action="store_true", help="keep existing staged components instead of replacing")
    pp.add_argument("--json", action="store_true", help="output JSON (always emitted)")

    up = sub.add_parser("unplace", help="remove one or all staged components from <job>/components.json")
    up.add_argument("target", nargs="?", default=None, help="component label or part id")
    up.add_argument("--all", action="store_true", help="remove all staged components")
    up.add_argument("--job", required=True, help="job directory inside the working folder")
    up.add_argument("--json", action="store_true", help="output JSON (always emitted)")

    lp = sub.add_parser("placed", help="list staged components in <job>/components.json")
    lp.add_argument("--job", required=True, help="job directory inside the working folder")
    lp.add_argument("--json", action="store_true", help="output JSON (always emitted)")

    dv = sub.add_parser("devices", help="list the device library (boards, sensors, displays, modules)")
    dv.add_argument("--kind", choices=devices.KINDS, default=None)
    dv.add_argument("--json", action="store_true")

    de = sub.add_parser("device", help="show one device's ports, voltages, I2C addresses and sources")
    de.add_argument("id", help="device id from gantrel-parts devices")
    de.add_argument("--json", action="store_true")

    cp = sub.add_parser("compat", help="say whether two ports connect directly, by cable, by adapter, or not")
    cp.add_argument("a", help="DEVICE:PORT")
    cp.add_argument("b", help="DEVICE:PORT")
    cp.add_argument("--json", action="store_true")

    pr = sub.add_parser("product", help="check a product.json: connections, I2C addresses, power on every bus")
    prs = pr.add_subparsers(dest="product_cmd", required=True)
    pc = prs.add_parser("check", help="judge every connection and bus; exit 0 pass, 1 fail, 2 refused")
    pc.add_argument("path", help="product.json")
    pc.add_argument("--json", action="store_true")
    pe = prs.add_parser("export", help="write bom.csv and links.md for a product that passes; never orders")
    pe.add_argument("path", help="product.json")
    pe.add_argument("--out", help="folder for the files (default: export next to the product file)")
    pe.add_argument("--json", action="store_true")

    return p


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    handlers = {
        "doctor": _cmd_doctor,
        "fetch": _cmd_fetch,
        "search": _cmd_search,
        "show": _cmd_show,
        "match-pcb": _cmd_match_pcb,
        "place": _cmd_place,
        "place-pcb": _cmd_place_pcb,
        "unplace": _cmd_unplace,
        "placed": _cmd_placed,
        "devices": _cmd_devices,
        "device": _cmd_device,
        "compat": _cmd_compat,
        "product": _cmd_product,
    }
    try:
        return handlers[args.cmd](args)
    except catalog.Refused as exc:
        emit({"ok": False, "error": str(exc)})
        return 2
    except catalog.PartsError as exc:
        emit({"ok": False, "error": str(exc)})
        return 1


if __name__ == "__main__":
    sys.exit(main())
