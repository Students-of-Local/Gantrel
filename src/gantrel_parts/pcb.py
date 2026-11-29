"""KiCad .kicad_pcb footprint-to-3D matching and Gantrel Studio components.json staging.

Pure Python standard library. Converts KiCad Y-down board coordinates into right-handed Z-up CAD
millimeters and enforces strict inside-cwd, no-symlink job directory containment.
"""

from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from typing import Any

from . import catalog, pin

MAX_COORD_MM = 10000.0
MAX_PLACED = 128
LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
CONNECTOR_KINDS = frozenset({"connector", "switch", "display", "battery-holder"})
STUDIO_TIERS = ("engine", "collision")


# ---------------------------------------------------------------- KiCad S-expression parsing


def _parse_sexpr(text: str) -> list[Any]:
    root: list[Any] = []
    stack: list[list[Any]] = [root]
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif c == "(":
            node: list[Any] = []
            stack[-1].append(node)
            stack.append(node)
            i += 1
        elif c == ")":
            if len(stack) > 1:
                stack.pop()
            i += 1
        elif c == '"':
            i += 1
            buf: list[str] = []
            while i < n and text[i] != '"':
                if text[i] == "\\" and i + 1 < n:
                    i += 1
                buf.append(text[i])
                i += 1
            i += 1
            stack[-1].append("".join(buf))
        else:
            start = i
            while i < n and text[i] not in " \t\r\n()\"":
                i += 1
            stack[-1].append(text[start:i])
    return root


def _child(node: list[Any], tag: str) -> list[Any] | None:
    for item in node[1:]:
        if isinstance(item, list) and item and item[0] == tag:
            return item
    return None


def _children(node: list[Any], tag: str) -> list[list[Any]]:
    return [item for item in node[1:] if isinstance(item, list) and item and item[0] == tag]


def _flt(val: Any) -> float | None:
    try:
        v = float(val)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _norm_model_key(raw_path: str) -> str:
    """Normalize `${KICAD8_3DMODEL_DIR}/Connector_USB.3dshapes/Foo.wrl` -> `connector_usb/foo`."""
    cleaned = raw_path.replace("\\", "/").strip()
    cleaned = re.sub(r"^\$\{[^}]+\}/?", "", cleaned)
    parts = [p for p in cleaned.split("/") if p]
    if len(parts) >= 2:
        lib = re.sub(r"\.3dshapes$", "", parts[-2], flags=re.I)
        stem = re.sub(r"\.(step|stp|wrl|glb|gltf)$", "", parts[-1], flags=re.I)
        return f"{lib}/{stem}".lower()
    if parts:
        return re.sub(r"\.(step|stp|wrl|glb|gltf)$", "", parts[-1], flags=re.I).lower()
    return ""


def _build_indexes(rows: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    by_model: dict[str, dict[str, Any]] = {}
    by_stem: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        key = _norm_model_key(row.get("source_file") or "")
        if key:
            by_model[key] = row
            by_stem.setdefault(key.split("/", 1)[-1], []).append(row)
    return by_model, by_stem


def _fp_ref_and_value(fp: list[Any]) -> tuple[str, str]:
    ref, val = "", ""
    for prop in _children(fp, "property"):
        if len(prop) >= 3:
            if prop[1] == "Reference":
                ref = str(prop[2])
            elif prop[1] == "Value":
                val = str(prop[2])
    if not ref or not val:
        for txt in _children(fp, "fp_text"):
            if len(txt) >= 3:
                if txt[1] == "reference" and not ref:
                    ref = str(txt[2])
                elif txt[1] == "value" and not val:
                    val = str(txt[2])
    return ref, val


def _edge_bounds(pcb: list[Any]) -> dict[str, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    for item in pcb[1:]:
        if not isinstance(item, list) or not item:
            continue
        tag = item[0]
        if tag not in ("gr_line", "gr_rect", "gr_arc", "gr_circle", "gr_poly"):
            continue
        lay = _child(item, "layer")
        if not lay or len(lay) < 2 or lay[1] != "Edge.Cuts":
            continue
        if tag in ("gr_rect", "gr_line", "gr_arc"):
            for k in ("start", "end", "mid"):
                pt = _child(item, k)
                if pt and len(pt) >= 3:
                    x, y = _flt(pt[1]), _flt(pt[2])
                    if x is not None and y is not None:
                        xs.append(x)
                        ys.append(y)
        elif tag == "gr_circle":
            ct, en = _child(item, "center"), _child(item, "end")
            if ct and en and len(ct) >= 3 and len(en) >= 3:
                cx, cy, ex, ey = _flt(ct[1]), _flt(ct[2]), _flt(en[1]), _flt(en[2])
                if None not in (cx, cy, ex, ey):
                    r = math.hypot(ex - cx, ey - cy)
                    xs.extend([cx - r, cx + r])
                    ys.extend([cy - r, cy + r])
        elif tag == "gr_poly":
            pts = _child(item, "pts")
            if pts:
                for xy in _children(pts, "xy"):
                    if len(xy) >= 3:
                        x, y = _flt(xy[1]), _flt(xy[2])
                        if x is not None and y is not None:
                            xs.append(x)
                            ys.append(y)
    if not xs or not ys:
        return None
    min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
    return {
        "min_x": min_x,
        "max_x": max_x,
        "min_y": min_y,
        "max_y": max_y,
        "width_mm": round(max_x - min_x, 3),
        "height_mm": round(max_y - min_y, 3),
    }


def match_pcb(
    pcb_path: Path,
    *,
    process: str = "fdm",
    fit: str = "clearance",
    cache: Path | None = None,
) -> dict[str, Any]:
    """Match `.kicad_pcb` footprints and `(model ...)` entries to the cached KiCad 3D catalog."""
    proc, fit_key = process.lower(), fit.lower()
    if proc not in catalog.CLEARANCE_MM:
        raise catalog.Refused(f"process must be one of {', '.join(catalog.CLEARANCE_MM)}, got {process!r}")
    if fit_key not in catalog.CLEARANCE_MM[proc]:
        raise catalog.Refused(f"fit must be one of {', '.join(catalog.CLEARANCE_MM[proc])}, got {fit!r}")
    if not pcb_path.is_file():
        raise catalog.PartsError(f"KiCad PCB file not found: {pcb_path}")

    trees = _parse_sexpr(pcb_path.read_text(encoding="utf-8", errors="replace"))
    pcb = next((t for t in trees if isinstance(t, list) and t and t[0] == "kicad_pcb"), None)
    if pcb is None:
        raise catalog.Refused(f"{pcb_path.name} is not a KiCad PCB file (missing kicad_pcb root)")

    root = cache or catalog.data_dir()
    by_model, by_stem = _build_indexes(catalog.load_catalog(root))

    thickness_mm = 1.6
    gen = _child(pcb, "general")
    if gen:
        th = _child(gen, "thickness")
        if th and len(th) >= 2 and _flt(th[1]) is not None:
            thickness_mm = round(float(th[1]), 3)

    bounds = _edge_bounds(pcb)
    matched: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    max_top, max_bottom = 0.0, 0.0

    for fp in _children(pcb, "footprint") + _children(pcb, "module"):
        fp_name = str(fp[1]) if len(fp) >= 2 else ""
        ref, val = _fp_ref_and_value(fp)
        lay_node = _child(fp, "layer")
        layer = str(lay_node[1]) if lay_node and len(lay_node) >= 2 else "F.Cu"
        at = _child(fp, "at")
        fx = _flt(at[1]) if at and len(at) >= 3 else 0.0
        fy = _flt(at[2]) if at and len(at) >= 3 else 0.0
        rot = _flt(at[3]) if at and len(at) >= 4 else 0.0
        models = [str(m[1]) for m in _children(fp, "model") if len(m) >= 2]

        hit, quality = None, ""
        for mpath in models:
            k = _norm_model_key(mpath)
            if k in by_model:
                hit, quality = by_model[k], "exact_model"
                break
        if hit is None and ":" in fp_name:
            lib, stem = fp_name.split(":", 1)
            k = f"{lib}/{stem}".lower()
            if k in by_model:
                hit, quality = by_model[k], "exact_footprint"
        if hit is None:
            cands = by_stem.get(fp_name.split(":", 1)[-1].lower()) or []
            if len(cands) == 1:
                hit, quality = cands[0], "exact_stem"

        # KiCad PCB Y runs downward; convert to right-handed Z-up CAD XY (origin bottom-left or centered).
        board_xy = (
            [round((fx or 0.0) - bounds["min_x"], 3), round(bounds["max_y"] - (fy or 0.0), 3)]
            if bounds
            else None
        )
        centered_xy = (
            [
                round((fx or 0.0) - (bounds["min_x"] + bounds["max_x"]) / 2.0, 3),
                round((bounds["min_y"] + bounds["max_y"]) / 2.0 - (fy or 0.0), 3),
            ]
            if bounds
            else None
        )
        if hit is None:
            unmatched.append({"reference": ref, "value": val, "footprint": fp_name, "layer": layer, "models": models})
            continue

        h = catalog.axis_dims(hit)["height_y_mm"]
        if layer.startswith("B."):
            max_bottom = max(max_bottom, h)
        else:
            max_top = max(max_top, h)

        entry: dict[str, Any] = {
            "reference": ref,
            "value": val,
            "footprint": fp_name,
            "layer": layer,
            "kicad_at_mm": [round(fx or 0.0, 3), round(fy or 0.0, 3), round(rot or 0.0, 3)],
            "board_xy_mm": board_xy,
            "centered_xy_mm": centered_xy,
            "match_quality": quality,
            "part": catalog.part_summary(hit, root),
        }
        if hit.get("kind") in CONNECTOR_KINDS:
            entry["cutout"] = catalog.cutout_spec(hit, process=proc, fit=fit_key)
        matched.append(entry)

    c = catalog.CLEARANCE_MM[proc][fit_key]
    return {
        "ok": True,
        "pcb": str(pcb_path),
        "board_mm": [bounds["width_mm"], bounds["height_mm"], thickness_mm] if bounds else None,
        "matched_count": len(matched),
        "unmatched_count": len(unmatched),
        "max_top_height_mm": round(max_top, 3),
        "max_bottom_height_mm": round(max_bottom, 3),
        "recommended_min_internal_height_mm": round(max_bottom + thickness_mm + max_top + 2.0 * c, 3),
        "matched": matched,
        "unmatched": unmatched,
        "license": pin.LICENSE,
        "attribution": pin.ATTRIBUTION,
    }


# ---------------------------------------------------------------- Studio components.json staging


def checked_job_dir(job: str | Path) -> Path:
    """Ensure a job directory sits inside the working folder with no `..` or symlinks."""
    raw = Path(job)
    if any(part == ".." for part in raw.parts):
        raise catalog.Refused(f"job path {job!r} must not contain '..'")
    cwd = Path.cwd().resolve()
    target = (cwd / raw) if not raw.is_absolute() else raw
    try:
        rel = target.relative_to(cwd)
    except ValueError:
        pwd = Path(os.environ.get("PWD", str(cwd)))
        try:
            rel = target.relative_to(pwd)
        except ValueError:
            raise catalog.Refused(f"job path {job!r} must be inside the current working folder") from None
    cur = cwd
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise catalog.Refused(f"job path {job!r} passes through a symlink ({cur.name})")
    if not cur.resolve().is_relative_to(cwd):
        raise catalog.Refused(f"job path {job!r} escapes the working folder")
    if cur.exists() and not cur.is_dir():
        raise catalog.Refused(f"job path {job!r} is not a directory")
    return cur


def _read_placed(job_dir: Path) -> list[dict[str, Any]]:
    manifest = job_dir / "components.json"
    if not manifest.is_file():
        return []
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise catalog.PartsError(f"could not read {manifest}: {exc}") from None
    items = data.get("components") if isinstance(data, dict) else None
    return [c for c in items if isinstance(c, dict)] if isinstance(items, list) else []


def _write_placed(job_dir: Path, items: list[dict[str, Any]]) -> Path:
    manifest = job_dir / "components.json"
    if manifest.is_symlink():
        raise catalog.Refused(f"refused symlink {manifest}")
    payload = {
        "dataset": pin.DATASET,
        "revision": pin.REVISION,
        "license": pin.LICENSE,
        "attribution": pin.ATTRIBUTION,
        "components": items,
    }
    catalog.atomic_write_bytes(manifest, (json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    return manifest


def place_part(
    job: str | Path,
    part_id: str,
    *,
    x_mm: float = 0.0,
    y_mm: float = 0.0,
    z_mm: float = 0.0,
    rz_deg: float = 0.0,
    flip_x: bool = False,
    label: str | None = None,
    tier: str = "engine",
    cache: Path | None = None,
) -> dict[str, Any]:
    """Stage one catalog component in `<job>/components.json` for Gantrel Studio 3D inspection."""
    if tier not in STUDIO_TIERS:
        raise catalog.Refused("Studio overlay tier must be 'engine' or 'collision' (plain glTF 2.0)")
    for name, val in (("x_mm", x_mm), ("y_mm", y_mm), ("z_mm", z_mm), ("rz_deg", rz_deg)):
        if not math.isfinite(val) or abs(val) > MAX_COORD_MM:
            raise catalog.Refused(f"{name} must be finite and within +/-{MAX_COORD_MM:.0f}")
    root = cache or catalog.data_dir()
    row = catalog.find_by_id(part_id, root)
    job_dir = checked_job_dir(job)
    items = _read_placed(job_dir)
    if len(items) >= MAX_PLACED:
        raise catalog.Refused(f"at most {MAX_PLACED} placed components per job")

    tag = re.sub(r"[^A-Za-z0-9_.-]+", "_", label or row.get("package") or part_id[:32]).strip("_") or "part"
    if not LABEL_RE.fullmatch(tag):
        raise catalog.Refused(f"invalid component label {label!r}")

    dims = catalog.axis_dims(row)
    entry = {
        "label": tag,
        "id": row["id"],
        "title": row.get("title", ""),
        "kind": row.get("kind", ""),
        "package": row.get("package", ""),
        "tier": tier,
        "position_mm": [round(float(x_mm), 3), round(float(y_mm), 3), round(float(z_mm), 3)],
        "rotation_z_deg": round(float(rz_deg), 3),
        "flip_x": bool(flip_x),
        "size_mm": row.get("size_mm", [0.0, 0.0, 0.0]),
        "cad_zup_mm": dims["cad_zup_mm"],
        "source_file": row.get("source_file", ""),
        "license": row.get("license", pin.LICENSE),
    }
    updated = [c for c in items if c.get("label") != tag]
    updated.append(entry)
    manifest = _write_placed(job_dir, updated)
    chk = catalog.verify_cached_glb(row, tier, root)
    glb_ok = bool(chk and chk["valid"])
    return {
        "ok": True,
        "manifest": str(manifest),
        "placed": entry,
        "count": len(updated),
        "glb_cached": glb_ok,
        "fetch_hint": None if glb_ok else f"gantrel-parts fetch --yes --id {part_id} --tier {tier}",
    }


def place_pcb(
    pcb_path: Path,
    job: str | Path,
    *,
    z_mm: float = 0.0,
    tier: str = "engine",
    cache: Path | None = None,
) -> dict[str, Any]:
    """Match a `.kicad_pcb` and stage all matched components centered in `<job>/components.json`."""
    res = match_pcb(pcb_path, cache=cache)
    board_thickness = float(res["board_mm"][2]) if res.get("board_mm") else 1.6
    staged: list[dict[str, Any]] = []
    missing_glbs: list[str] = []
    for idx, item in enumerate(res["matched"], 1):
        xy = item["centered_xy_mm"] or [0.0, 0.0]
        label = item["reference"] or f"P{idx}"
        rz = float(item["kicad_at_mm"][2])
        is_bottom = str(item.get("layer", "F.Cu")).startswith("B.")
        placed = place_part(
            job,
            item["part"]["id"],
            x_mm=xy[0],
            y_mm=xy[1],
            z_mm=round(z_mm - board_thickness, 3) if is_bottom else z_mm,
            rz_deg=rz,
            flip_x=is_bottom,
            label=label,
            tier=tier,
            cache=cache,
        )
        staged.append(placed["placed"])
        if not placed["glb_cached"]:
            missing_glbs.append(item["part"]["id"])
    return {
        "ok": True,
        "pcb": str(pcb_path),
        "staged_count": len(staged),
        "unmatched_count": res["unmatched_count"],
        "missing_glbs": sorted(set(missing_glbs)),
        "board_mm": res["board_mm"],
        "recommended_min_internal_height_mm": res["recommended_min_internal_height_mm"],
    }


def unplace_part(job: str | Path, target: str) -> dict[str, Any]:
    job_dir = checked_job_dir(job)
    items = _read_placed(job_dir)
    kept = [c for c in items if c.get("label") != target and c.get("id") != target]
    removed = len(items) - len(kept)
    if removed == 0:
        raise catalog.PartsError(f"no placed component matching {target!r} in {job_dir / 'components.json'}")
    manifest = _write_placed(job_dir, kept)
    return {"ok": True, "manifest": str(manifest), "removed": removed, "count": len(kept)}


def list_placed(job: str | Path, cache: Path | None = None) -> dict[str, Any]:
    job_dir = checked_job_dir(job)
    items = _read_placed(job_dir)
    root = cache or catalog.data_dir()
    rows_by_id: dict[str, dict[str, Any]] = {}
    if catalog.metadata_path(root).is_file():
        rows_by_id = {r["id"]: r for r in catalog.load_catalog(root)}
    enriched = []
    for c in items:
        row = rows_by_id.get(c.get("id", ""))
        tier = c.get("tier", "engine")
        chk = catalog.verify_cached_glb(row, tier, root) if (row and tier in STUDIO_TIERS) else None
        cached = bool(chk and chk["valid"])
        enriched.append({**c, "glb_cached": cached})
    return {"ok": True, "job": str(job_dir), "count": len(enriched), "components": enriched}
