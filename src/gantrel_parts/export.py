"""Production export for a product that passes its check (`gantrel-parts product export`).

It writes a bill of materials and the buy links the library cites. Every value comes from the library;
nothing is guessed, and Gantrel never orders, quotes or pays: the person opens the links. When the
enclosure is a mesh or a built SolidCraft design, the molding check runs on it as advice for a quote; it
never stops the export.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import secrets
import shlex
import unicodedata
from pathlib import Path

from . import product
from .catalog import PartsError, Refused

COLUMNS = ("line", "qty", "kind", "item", "name", "manufacturer", "mpn", "lcsc", "refs", "source")
FORMULA = ("=", "+", "-", "@", "\t", "\r")  # a spreadsheet runs a cell that starts with one of these
LCSC_URL = "https://www.lcsc.com/product-detail/{}.html"  # the form the library's own LCSC sources use
MESHES = (".stl", ".3mf")   # enclosure files the molding check reads as they are
DESIGN_MAX = 1 << 20        # bytes read from a design or its stamp, as build caps its results.json


def _source(lib: dict, item: dict) -> str:
    """The URL the library cites for this item's part number, or ""."""
    key = item.get("cite", {}).get("mpn")
    key = key[0] if isinstance(key, list) else key
    return lib["sources"].get(key, "") if key else ""


def _part(lib: dict, kind: str, item_id: str, item: dict, qty: int, refs: list[str], sep: str) -> dict:
    return {"qty": qty, "kind": kind, "item": item_id, "name": item["name"],
            "manufacturer": item.get("manufacturer") or "", "mpn": item.get("mpn") or "",
            "lcsc": item.get("lcsc") or "", "refs": sep.join(refs), "source": _source(lib, item)}


def bom(lib: dict, prod: dict, checked: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """BOM lines, buy links and export's own findings for a product whose check passed."""
    names, findings = prod["devices"], []
    lines = []
    for dev in sorted(set(names.values())):
        insts = sorted(i for i, d in names.items() if d == dev)
        lines.append(_part(lib, "device", dev, lib["devices"][dev], len(insts), insts, " "))
    cables: dict[str, list[str]] = {}
    needs: dict[str, list[str]] = {}
    for c in checked["connections"]:
        ref = f"{c['a']} to {c['b']}"
        if c["result"] == "cable":
            cables.setdefault(c["via"], []).append(ref)
        for n in c["needs"]:
            if n != "wiring":  # wiring is the person's job, not a part
                needs.setdefault(n, []).append(ref)
    for cab in sorted(cables):
        lines.append(_part(lib, "cable", cab, lib["cables"][cab], len(cables[cab]), cables[cab], "; "))
    for n in sorted(needs):
        lines.append({"qty": len(needs[n]), "kind": "needs", "item": n, "name": n, "manufacturer": "", "mpn": "",
                      "lcsc": "", "refs": "; ".join(needs[n]), "source": ""})
    if prod.get("enclosure"):
        lines.append({"qty": 1, "kind": "enclosure", "item": prod["enclosure"], "name": "enclosure",
                      "manufacturer": "", "mpn": "", "lcsc": "", "refs": "", "source": ""})
    links = []
    for i, row in enumerate(lines, 1):
        row["line"] = i
        if row["kind"] not in ("device", "cable"):
            continue
        if row["source"]:
            links.append({"item": row["item"], "kind": "page", "url": row["source"]})
        if row["lcsc"]:
            links.append({"item": row["item"], "kind": "lcsc", "url": LCSC_URL.format(row["lcsc"])})
        if not row["source"] and not row["lcsc"]:
            findings.append({"level": "note", "bus": None, "text": f"no buy link for {row['item']}"})
    return [{k: row[k] for k in COLUMNS} for row in lines], links, findings


def _cell(v) -> str:
    s = str(v)
    return "'" + s if s.startswith(FORMULA) else s


def bom_csv(lines: list[dict]) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(COLUMNS)
    for row in lines:
        w.writerow([_cell(row[k]) for k in COLUMNS])
    return out.getvalue()


def _md_text(s: str) -> str:
    """Escape Markdown and HTML so text from product.json shows as text, never as a link or a tag."""
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~&:])", r"\\\1", s)


def links_md(name: str, links: list[dict]) -> str:
    rows = [f"- {x['item']}: {x['url']}" for x in links]
    return "\n".join([f"# {_md_text(name)}: where to buy", "", *rows, ""])


def _finding(level: str, text: str) -> dict:
    """A molding finding. Text quoted from a file (a 3MF's error, a design's command) has its control, format and
    line-separator characters written as \\uXXXX, so it cannot move the cursor or flip text in a terminal."""
    text = "".join(f"\\u{ord(c):04x}" if unicodedata.category(c) in product.NOT_PLAIN else c for c in text)
    return {"level": level, "bus": None, "text": f"molding: {text}"}


class TooBig(OSError):
    """A file over the size it may have."""


def _read_under(root: Path, rel: Path, limit: int, read_in) -> bytes:
    """A regular file's bytes, at `rel` under the real folder `root`, reached one folder at a time with no link
    followed at any step and no wait on a pipe, through build's own read_in. OSError when a step is a link or the
    file is not a regular one; TooBig when it is over `limit` bytes."""
    from gantrel_printer.plan import mesh
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in rel.parts[:-1]:
            nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        try:
            return read_in(fd, rel.name, limit)[0]
        except mesh.MeshError:
            raise TooBig(f"{rel.name} is over {limit / (1 << 20):.0f} MB") from None
    finally:
        os.close(fd)


def _walks() -> bool:
    """Whether this system can open a file one folder at a time and refuse a link at each step."""
    return all(hasattr(os, f) for f in ("O_DIRECTORY", "O_NOFOLLOW", "O_NONBLOCK")) and os.open in os.supports_dir_fd


def _build_hint(job: Path, design: Path, solid) -> str:
    """The command that builds `design` into `job`'s build folder, where export looks (both relative to the
    product folder, links resolved). Values are quoted for a shell and joined with '=', so a name that starts
    with '-' is not read as an option; --design is left out when build would read that file anyway."""
    if not all(product._plain(p.as_posix()) for p in (job, design)):
        return ("gantrel-solid build, run on that design from the product folder (its real path has characters a "
                "note cannot show)")
    cmd = f"gantrel-solid build --job={shlex.quote(job.as_posix())}"
    if design != job / solid.DESIGN:
        cmd += f" --design={shlex.quote(design.as_posix())}"
    return f"{cmd} (in the product folder)"


def molding(prod: dict, base: Path) -> tuple[dict | None, list[dict]]:
    """Run the molding check on the enclosure: the dfm result (or None) and its findings. `base` is the
    product folder; product.check has already proved the enclosure is a regular file inside it. Each file is
    read by its resolved path under the product folder, one folder at a time with no link followed, so a link
    swapped in after a check is refused, not read."""
    enc = prod.get("enclosure")
    if enc is None:
        return None, []
    # Here, not at the top, so parts commands that never mold load neither package.
    from gantrel_printer.plan import dfm, mesh
    from gantrel_solid import build as solid
    from gantrel_solid.cli import Refused as Unbuildable

    root = Path(os.path.realpath(base))
    suffix = Path(enc).suffix.lower()
    if suffix not in MESHES and suffix != ".json":
        return None, [_finding("note", "the check reads an STL or 3MF enclosure, or a SolidCraft design.json; "
                                       f"{enc} is neither")]
    if not _walks():
        return None, [_finding("note", "this system cannot open a file one folder at a time refusing links, so the "
                                       "check did not run")]
    job = Path(enc).parent
    part, stamp = job / solid.OUT / solid.PART, job / solid.OUT / solid.STAMP
    under = {}
    for p in (Path(enc),) + ((job, part, stamp) if suffix == ".json" else ()):   # a mesh never reads its folder
        real = Path(os.path.realpath(base / p))
        if not real.is_relative_to(root):
            return None, [_finding("warn", f"{p.as_posix()} leads outside the product folder")]
        under[p] = real.relative_to(root)

    def read(p: Path, limit: int) -> bytes:
        return _read_under(root, under[p], limit, solid.read_in)

    if suffix in MESHES:
        rel = Path(enc).as_posix()
        try:
            m = mesh.from_bytes(read(Path(enc), mesh.MAX_BYTES), rel)
        except mesh.MeshError as exc:
            return None, [_finding("warn", f"could not read {rel}: {exc.message}")]
        except OSError as exc:
            return None, [_finding("warn", f"could not read {rel}: {exc.strerror or exc}")]
    else:
        # A SolidCraft design built with `gantrel-solid build --job <its folder>`: the part and the design build
        # ran sit in that folder's build folder. A design built into another job is not found.
        build = _build_hint(under[job], under[Path(enc)], solid)
        try:
            design = solid.parse_design(json.loads(read(Path(enc), DESIGN_MAX)))
        except OSError as exc:
            return None, [_finding("warn", f"could not read {enc}: {exc.strerror or exc}")]
        except (Unbuildable, ValueError, RecursionError) as exc:
            why = str(exc) if isinstance(exc, Unbuildable) else "it is not JSON build can read"
            return None, [_finding("note", f"{enc} is not a design gantrel-solid can build ({why}), so there is no "
                                           "built part to check")]
        rel = part.as_posix()
        stale = (f"{rel} was built from a different design than {enc}; rebuild it with {build} to check the "
                 "current one")
        if not (root / under[part]).exists():
            return None, [_finding("note", f"build the enclosure with {build} to check it for molding")]
        try:
            # build writes stamp(design), about twice the design's compact size; a stamp past that plus the
            # design cap cannot be this design's, so it is a different one, not an unreadable one.
            got = json.loads(read(stamp, len(solid.stamp(design).encode()) + DESIGN_MAX))
        except TooBig:
            return None, [_finding("warn", stale)]
        except (OSError, ValueError, RecursionError):
            return None, [_finding("warn", f"{stamp.as_posix()} is missing or unreadable, so {rel} cannot be matched "
                                           f"to {enc}; rebuild it with {build} to check it")]
        if json.dumps(got, sort_keys=True) != json.dumps(design, sort_keys=True):  # 1 is not true, 60 not 60.0
            return None, [_finding("warn", stale)]
        try:
            m = mesh.read_stl(read(part, mesh.MAX_BYTES))
        except mesh.MeshError as exc:
            return None, [_finding("warn", f"could not read {rel}: {exc.message}")]
        except OSError as exc:
            return None, [_finding("warn", f"could not read {rel}: {exc.strerror or exc}")]
    rep = dfm.report(m, "auto")
    pull, findings, skipped = rep["pull"], [], {}
    for r in rep["rules"]:
        if r["status"] == "fail":
            findings.append(_finding("warn", f"{r['rule']} fails on the {pull} pull: {r['fix']}"))
        elif r["status"] == "warn":
            findings.append(_finding("note", f"{r['rule']} warns on the {pull} pull: {r['fix']}"))
        elif r["status"] == "skip":
            skipped.setdefault(r["values"].get("reason", ""), []).append(r["rule"])
    for reason, rules in skipped.items():
        findings.append(_finding("note", f"{', '.join(rules)} skipped: {reason}"))
    return {"source": rel, "verdict": rep["verdict"], "pull": pull, "rules": rep["rules"]}, findings


def _write_all(texts: dict[Path, str]) -> None:
    """Write every file to a temp file first, then rename each over its target. A failed write leaves the
    old files as they were, and a reader never sees half a file. A rename can still fail after an earlier
    one landed; the error then names the files that were updated."""
    tmps: dict[Path, str] = {}
    try:
        for path, text in texts.items():
            tmp = str(path.parent / f".{path.name}.{secrets.token_hex(8)}")
            # 0666 like a plain open(): the kernel applies the umask, and the person may share this folder.
            # O_BINARY (Windows only) keeps "\n" line ends as written.
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o666)
            tmps[path] = tmp   # only once this call made it, so cleanup never deletes another export's file
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        done: list[str] = []
        for path, tmp in tmps.items():
            try:
                os.replace(tmp, path)
            except OSError as exc:
                if done:
                    raise PartsError(f"export: {', '.join(done)} updated but {path.name} was not "
                                     f"({exc.strerror or exc}), so they no longer match; export again") from None
                raise
            done.append(path.name)
    finally:
        for tmp in tmps.values():
            Path(tmp).unlink(missing_ok=True)


def export(path: str | Path, lib: dict, out: str | Path | None = None) -> dict:
    """Check the product, then write DIR/bom.csv and DIR/links.md and run the molding check on the enclosure.
    A failing product writes nothing and is not checked for molding."""
    real = Path(os.path.realpath(path))
    prod = product.load(path, lib)
    checked = product.check(lib, prod, real.parent)
    target = Path(out) if out is not None else real.parent / "export"
    files = [target / "bom.csv", target / "links.md"]
    if checked["result"] == "fail":
        errors = [f for f in checked["findings"] if f["level"] == "error"]
        old = [f.name for f in files if f.is_file()]
        if old:
            errors.append({"level": "warn", "bus": None, "text": f"{' and '.join(old)} in {target} are from an "
                                                                 "earlier export and do not match this product"})
        return {"ok": True, "result": "fail", "name": prod["name"], "bom": [], "links": [], "files": [],
                "dfm": None, "findings": errors}
    if (target.exists() or target.is_symlink()) and not target.is_dir():
        raise Refused(f"export: {target} is not a folder")
    lines, links, own = bom(lib, prod, checked)
    try:
        target.mkdir(parents=True, exist_ok=True)
        _write_all({files[0]: bom_csv(lines), files[1]: links_md(prod["name"], links)})
    except OSError as exc:
        raise PartsError(f"export: could not write to {target}: {exc.strerror or exc}") from None
    try:
        report, molded = molding(prod, real.parent)
    except Exception as exc:  # noqa: BLE001  advice for a quote: a fault in it must not hide the files just written
        report, molded = None, [_finding("warn", f"the check could not run ({type(exc).__name__}: {exc})")]
    findings = [f for f in checked["findings"] if f["level"] != "error"] + own + molded
    findings.sort(key=lambda f: (product.LEVELS.index(f["level"]), f["bus"] or 0, f["text"]))
    return {"ok": True, "result": "exported", "name": prod["name"], "bom": lines, "links": links,
            "files": [str(f) for f in files], "dfm": report, "findings": findings}
