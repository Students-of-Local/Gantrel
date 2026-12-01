"""Production export for a product that passes its check (`gantrel-parts product export`).

It writes a bill of materials and the buy links the library cites. Every value comes from the library;
nothing is guessed, and Gantrel never orders, quotes or pays: the person opens the links.
"""

from __future__ import annotations

import csv
import io
import os
import re
import secrets
from pathlib import Path

from . import product
from .catalog import PartsError, Refused

COLUMNS = ("line", "qty", "kind", "item", "name", "manufacturer", "mpn", "lcsc", "refs", "source")
FORMULA = ("=", "+", "-", "@", "\t", "\r")  # a spreadsheet runs a cell that starts with one of these
LCSC_URL = "https://www.lcsc.com/product-detail/{}.html"  # the form the library's own LCSC sources use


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
    """Check the product, then write DIR/bom.csv and DIR/links.md. A failing product writes nothing."""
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
                "findings": errors}
    if (target.exists() or target.is_symlink()) and not target.is_dir():
        raise Refused(f"export: {target} is not a folder")
    lines, links, own = bom(lib, prod, checked)
    try:
        target.mkdir(parents=True, exist_ok=True)
        _write_all({files[0]: bom_csv(lines), files[1]: links_md(prod["name"], links)})
    except OSError as exc:
        raise PartsError(f"export: could not write to {target}: {exc.strerror or exc}") from None
    findings = [f for f in checked["findings"] if f["level"] != "error"] + own
    findings.sort(key=lambda f: (product.LEVELS.index(f["level"]), f["bus"] or 0, f["text"]))
    return {"ok": True, "result": "exported", "name": prod["name"], "bom": lines, "links": links,
            "files": [str(f) for f in files], "findings": findings}
