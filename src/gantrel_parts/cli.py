"""gantrel-parts: pinned KiCad 3D electronic component catalog, search, and DFM cutout math."""

from __future__ import annotations

import argparse
import json
import sys

from . import catalog, pin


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

    return p


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)
    handlers = {
        "doctor": _cmd_doctor,
        "fetch": _cmd_fetch,
        "search": _cmd_search,
        "show": _cmd_show,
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
