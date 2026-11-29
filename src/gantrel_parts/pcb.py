"""KiCad .kicad_pcb footprint-to-3D matching and shared components.json manifest seam.

Pure Python standard library. Converts KiCad Y-down board coordinates into right-handed Z-up CAD
millimeters, parses (model offset/rotate/scale/hide) transforms, computes exact circular arc
Edge.Cuts bounds, and provides one symlink-safe manifest resolver shared by CLI, Studio, and MCP.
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
ORIGIN_NOTE = (
    "codepawl/kicad-3d-glb meshes are bounding-box centered in X/Z and grounded at y=0 "
    "(so through-hole lead protrusion is included in height_y_mm); verify seating-plane "
    "and Pin-1 origin alignment visually in Gantrel Studio."
)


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


def _xyz_of(parent: list[Any], tag: str, default: tuple[float, float, float]) -> list[float]:
    sub = _child(parent, tag)
    xyz = _child(sub, "xyz") if sub else None
    if xyz and len(xyz) >= 4:
        vals = [_flt(xyz[1]), _flt(xyz[2]), _flt(xyz[3])]
        if all(v is not None for v in vals):
            return [round(float(v), 3) for v in vals]  # type: ignore[arg-type]
    return list(default)


def _model_hidden(model_node: list[Any]) -> bool:
    for item in model_node[2:]:
        if item == "hide":
            return True
        if isinstance(item, list) and item and item[0] == "hide":
            return len(item) == 1 or str(item[1]).lower() not in ("no", "false", "0")
    return False


def _parse_fp_models(fp: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in _children(fp, "model"):
        if len(m) < 2:
            continue
        out.append({
            "path": str(m[1]),
            "hidden": _model_hidden(m),
            "offset_mm": _xyz_of(m, "offset", (0.0, 0.0, 0.0)),
            "rotate_deg": _xyz_of(m, "rotate", (0.0, 0.0, 0.0)),
            "scale": _xyz_of(m, "scale", (1.0, 1.0, 1.0)),
        })
    return out


def _norm_model_key(raw_path: str) -> str:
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


def _angle_on_sweep(theta: float, a0: float, sweep: float) -> bool:
    """Return True if angle `theta` lies on the arc starting at `a0` sweeping `sweep` radians."""
    two_pi = 2.0 * math.pi
    if abs(sweep) >= two_pi - 1e-9:
        return True
    if sweep >= 0:
        delta = (theta - a0) % two_pi
        return delta <= sweep + 1e-9
    delta = (a0 - theta) % two_pi
    return delta <= (-sweep) + 1e-9


def _arc_points(item: list[Any]) -> list[tuple[float, float]]:
    """Compute exact bounding points (endpoints + any swept cardinal extrema) for KiCad 5 and 6+ gr_arc."""
    st, en, mid = _child(item, "start"), _child(item, "end"), _child(item, "mid")
    ang_node = _child(item, "angle")
    if not (st and en and len(st) >= 3 and len(en) >= 3):
        return []
    x1, y1, x2, y2 = _flt(st[1]), _flt(st[2]), _flt(en[1]), _flt(en[2])
    if None in (x1, y1, x2, y2):
        return []
    assert x1 is not None and y1 is not None and x2 is not None and y2 is not None

    if mid and len(mid) >= 3:
        xm, ym = _flt(mid[1]), _flt(mid[2])
        if xm is None or ym is None:
            return [(x1, y1), (x2, y2)]
        pts = [(x1, y1), (xm, ym), (x2, y2)]
        d = 2.0 * (x1 * (ym - y2) + xm * (y2 - y1) + x2 * (y1 - ym))
        if abs(d) < 1e-9:
            return pts
        ux = ((x1 * x1 + y1 * y1) * (ym - y2) + (xm * xm + ym * ym) * (y2 - y1) + (x2 * x2 + y2 * y2) * (y1 - ym)) / d
        uy = ((x1 * x1 + y1 * y1) * (x2 - xm) + (xm * xm + ym * ym) * (x1 - x2) + (x2 * x2 + y2 * y2) * (xm - x1)) / d
        r = math.hypot(x1 - ux, y1 - uy)
        a1 = math.atan2(y1 - uy, x1 - ux)
        am = math.atan2(ym - uy, xm - ux)
        a2 = math.atan2(y2 - uy, x2 - ux)
        two_pi = 2.0 * math.pi
        ccw_2 = (a2 - a1) % two_pi
        ccw_m = (am - a1) % two_pi
        sweep = ccw_2 if ccw_m <= ccw_2 + 1e-9 else ccw_2 - two_pi
        for card in (0.0, math.pi / 2.0, math.pi, 1.5 * math.pi):
            if _angle_on_sweep(card, a1, sweep):
                pts.append((ux + r * math.cos(card), uy + r * math.sin(card)))
        return pts

    if ang_node and len(ang_node) >= 2 and _flt(ang_node[1]) is not None:
        # KiCad 5: start = center, end = arc start point, angle = signed sweep in degrees.
        deg = float(ang_node[1])
        r = math.hypot(x2 - x1, y2 - y1)
        a0 = math.atan2(y2 - y1, x2 - x1)
        sweep = math.radians(deg)
        a1 = a0 + sweep
        pts = [(x2, y2), (x1 + r * math.cos(a1), y1 + r * math.sin(a1))]
        for card in (0.0, math.pi / 2.0, math.pi, 1.5 * math.pi):
            if _angle_on_sweep(card, a0, sweep):
                pts.append((x1 + r * math.cos(card), y1 + r * math.sin(card)))
        return pts

    return [(x1, y1), (x2, y2)]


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
        if tag in ("gr_rect", "gr_line"):
            for k in ("start", "end"):
                pt = _child(item, k)
                if pt and len(pt) >= 3:
                    x, y = _flt(pt[1]), _flt(pt[2])
                    if x is not None and y is not None:
                        xs.append(x)
                        ys.append(y)
        elif tag == "gr_arc":
            for x, y in _arc_points(item):
                xs.append(x)
                ys.append(y)
        elif tag == "gr_circle":
            ct, en = _child(item, "center"), _child(item, "end")
            if ct and en and len(ct) >= 3 and len(en) >= 3:
                cx, cy, ex, ey = _flt(ct[1]), _flt(ct[2]), _flt(en[1]), _flt(en[2])
                if None not in (cx, cy, ex, ey):
                    r = math.hypot(ex - cx, ey - cy)  # type: ignore[operator]
                    xs.extend([cx - r, cx + r])  # type: ignore[operator]
                    ys.extend([cy - r, cy + r])  # type: ignore[operator]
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
    """Match `.kicad_pcb` footprints and visible `(model ...)` entries to the pinned KiCad 3D catalog."""
    proc, fit_key = process.lower(), fit.lower()
    if proc not in catalog.CLEARANCE_MM:
        raise catalog.Refused(f"process must be one of {', '.join(catalog.CLEARANCE_MM)}, got {process!r}")
    if fit_key not in catalog.CLEARANCE_MM[proc]:
        raise catalog.Refused(f"fit must be one of {', '.join(catalog.CLEARANCE_MM[proc])}, got {fit!r}")
    if not pcb_path.is_file():
        raise catalog.PartsError(f"KiCad PCB file not found: {pcb_path}")

    trees = _parse_sexpr(pcb_path.read_text(encoding="utf-8", errors="replace"))
    pcb_node = next((t for t in trees if isinstance(t, list) and t and t[0] == "kicad_pcb"), None)
    if pcb_node is None:
        raise catalog.Refused(f"{pcb_path.name} is not a KiCad PCB file (missing kicad_pcb root)")

    root = cache or catalog.data_dir()
    by_model, by_stem = _build_indexes(catalog.load_catalog(root))

    thickness_mm = 1.6
    gen = _child(pcb_node, "general")
    if gen:
        th = _child(gen, "thickness")
        if th and len(th) >= 2 and _flt(th[1]) is not None:
            thickness_mm = round(float(th[1]), 3)

    bounds = _edge_bounds(pcb_node)
    matched: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    max_top, max_bottom = 0.0, 0.0

    for fp in _children(pcb_node, "footprint") + _children(pcb_node, "module"):
        fp_name = str(fp[1]) if len(fp) >= 2 else ""
        ref, val = _fp_ref_and_value(fp)
        lay_node = _child(fp, "layer")
        layer = str(lay_node[1]) if lay_node and len(lay_node) >= 2 else "F.Cu"
        at = _child(fp, "at")
        fx = _flt(at[1]) if at and len(at) >= 3 else 0.0
        fy = _flt(at[2]) if at and len(at) >= 3 else 0.0
        rot = _flt(at[3]) if at and len(at) >= 4 else 0.0
        parsed_models = _parse_fp_models(fp)
        visible_models = [m for m in parsed_models if not m["hidden"]]

        hit, quality, matched_model = None, "", None
        for m in visible_models:
            k = _norm_model_key(m["path"])
            if k in by_model:
                hit, quality, matched_model = by_model[k], "exact_model", m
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

        # Compose footprint position with any KiCad (model (offset ...)) and (model (rotate ...)).
        off_x, off_y, off_z = (matched_model["offset_mm"] if matched_model else [0.0, 0.0, 0.0])
        m_rot = (matched_model["rotate_deg"] if matched_model else [0.0, 0.0, 0.0])
        rad = math.radians(rot or 0.0)
        cad_dx = off_x * math.cos(rad) - off_y * math.sin(rad)
        cad_dy = off_x * math.sin(rad) + off_y * math.cos(rad)
        composed_rz = round(((rot or 0.0) - m_rot[2]) % 360.0, 3)

        board_xy = (
            [round((fx or 0.0) - bounds["min_x"] + cad_dx, 3), round(bounds["max_y"] - (fy or 0.0) + cad_dy, 3)]
            if bounds
            else None
        )
        centered_xy = (
            [
                round((fx or 0.0) - (bounds["min_x"] + bounds["max_x"]) / 2.0 + cad_dx, 3),
                round((bounds["min_y"] + bounds["max_y"]) / 2.0 - (fy or 0.0) + cad_dy, 3),
            ]
            if bounds
            else None
        )
        if hit is None:
            unmatched.append({
                "reference": ref,
                "value": val,
                "footprint": fp_name,
                "layer": layer,
                "models": [m["path"] for m in visible_models],
            })
            continue

        h = catalog.axis_dims(hit)["height_y_mm"] or 0.0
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
            "model_offset_mm": [off_x, off_y, off_z],
            "model_rotate_deg": m_rot,
            "composed_rz_deg": composed_rz,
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
        "origin_note": ORIGIN_NOTE,
        "matched": matched,
        "unmatched": unmatched,
        "license": pin.LICENSE,
        "attribution": pin.ATTRIBUTION,
    }


# ---------------------------------------------------------------- shared components.json manifest seam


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
        # Only honor $PWD when it resolves to the exact same physical directory as cwd.
        pwd_str = os.environ.get("PWD")
        if not pwd_str:
            raise catalog.Refused(f"job path {job!r} must be inside the current working folder") from None
        pwd = Path(pwd_str)
        try:
            if pwd.resolve() != cwd:
                raise catalog.Refused(f"job path {job!r} must be inside the current working folder") from None
            rel = target.relative_to(pwd)
        except (OSError, ValueError):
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


def _read_manifest_raw(job_dir: Path) -> dict[str, Any] | None:
    manifest = job_dir / "components.json"
    if manifest.is_symlink():
        raise catalog.Refused(f"refused symlink {manifest}")
    if not manifest.is_file():
        return None
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise catalog.PartsError(f"could not read {manifest}: {exc}") from None
    if not isinstance(data, dict):
        raise catalog.PartsError(f"{manifest} must contain a JSON object")
    return data


def _read_placed(job_dir: Path) -> list[dict[str, Any]]:
    data = _read_manifest_raw(job_dir)
    if data is None:
        return []
    items = data.get("components")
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
    try:
        catalog.atomic_write_bytes(manifest, (json.dumps(payload, indent=2) + "\n").encode("utf-8"))
    except OSError as exc:
        raise catalog.PartsError(f"could not write {manifest}: {exc}") from None
    return manifest


def _clean_vec3(raw: Any, default: list[float] | None) -> list[float] | None:
    if not isinstance(raw, list) or len(raw) != 3:
        return default
    out: list[float] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return default
        v = float(item)
        if not math.isfinite(v) or abs(v) > MAX_COORD_MM:
            return default
        out.append(round(v, 3))
    return out


def resolve_manifest(
    job_dir: Path,
    *,
    cache: Path | None = None,
    rows_by_id: dict[str, dict[str, Any]] | None = None,
    catalog_error: str | None = None,
) -> dict[str, Any]:
    """Read `<job>/components.json` safely and resolve each entry against the pinned catalog cache.

    Single seam shared by CLI, Gantrel Studio, and MCP: refuses symlink manifests, validates
    coordinates/tiers/bounds, surfaces explicit per-component status (`cached`, `not_fetched`,
    `disallowed_tier`, `invalid_glb`, `catalog_error`, `unknown_part`), and returns verified GLB
    paths keyed by stable `(tier, part_id)` tuples.
    """
    try:
        data = _read_manifest_raw(job_dir)
    except catalog.PartsError as exc:
        return {
            "exists": False,
            "error": str(exc),
            "attribution": None,
            "components": [],
            "glb_paths": {},
            "watched_glbs": [],
        }
    if data is None:
        return {
            "exists": False,
            "error": None,
            "attribution": None,
            "components": [],
            "glb_paths": {},
            "watched_glbs": [],
        }

    root = cache or catalog.data_dir()
    cat_err = catalog_error
    if rows_by_id is None and cat_err is None:
        try:
            rows_by_id = {r["id"]: r for r in catalog.load_catalog(root)} if catalog.metadata_path(root).is_file() else {}
        except catalog.PartsError as exc:
            rows_by_id = {}
            cat_err = str(exc)
    rows_by_id = rows_by_id or {}

    raw_items = data.get("components")
    if not isinstance(raw_items, list):
        raw_items = []

    resolved: list[dict[str, Any]] = []
    glb_paths: dict[tuple[str, str], Path] = {}
    watched_glbs: list[Path] = []
    for item in raw_items[:MAX_PLACED]:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("id") or "")
        tier = str(item.get("tier") or "engine")
        pos = _clean_vec3(item.get("position_mm"), [0.0, 0.0, 0.0]) or [0.0, 0.0, 0.0]
        try:
            rz = float(item.get("rotation_z_deg") or 0.0)
            if not math.isfinite(rz) or abs(rz) > MAX_COORD_MM:
                rz = 0.0
        except (TypeError, ValueError):
            rz = 0.0
        size_mm = _clean_vec3(item.get("size_mm"), None)
        cad_zup = _clean_vec3(item.get("cad_zup_mm"), None)

        status = "not_fetched"
        status_error: str | None = None
        glb_mtime_ns: int | None = None

        if tier not in STUDIO_TIERS:
            status = "disallowed_tier"
            status_error = f"tier {tier!r} is not plain glTF 2.0 (use engine or collision)"
        elif cat_err is not None:
            status = "catalog_error"
            status_error = cat_err
        elif pid not in rows_by_id:
            status = "unknown_part"
            status_error = "part id not in verified catalog"
        else:
            row = rows_by_id[pid]
            try:
                expected_path = catalog.cached_glb_path(row, tier, root)
                watched_glbs.append(expected_path)
            except catalog.PartsError as exc:
                status = "invalid_glb"
                status_error = str(exc)
                expected_path = None
            if expected_path is not None:
                chk = catalog.verify_cached_glb(row, tier, root)
                if chk is None:
                    status = "not_fetched"
                elif chk["valid"]:
                    glb = Path(chk["path"])
                    glb_paths[(tier, pid)] = glb
                    glb_mtime_ns = glb.stat().st_mtime_ns
                    status = "cached"
                else:
                    status = "invalid_glb"
                    status_error = chk.get("error")

        resolved.append({
            "label": str(item.get("label") or pid[:24]),
            "id": pid,
            "title": str(item.get("title") or ""),
            "kind": str(item.get("kind") or ""),
            "package": str(item.get("package") or ""),
            "tier": tier,
            "position_mm": pos,
            "rotation_z_deg": round(rz, 3),
            "flip_x": bool(item.get("flip_x", False)),
            "size_mm": size_mm,
            "cad_zup_mm": cad_zup,
            "cached": status == "cached",
            "status": status,
            "status_error": status_error,
            "glb_mtime_ns": glb_mtime_ns,
            "license": str(item.get("license") or pin.LICENSE),
        })

    attribution = data.get("attribution")
    return {
        "exists": True,
        "error": cat_err,
        "attribution": attribution if isinstance(attribution, str) else pin.ATTRIBUTION,
        "components": resolved,
        "glb_paths": glb_paths,
        "watched_glbs": watched_glbs,
    }


def _build_entry(
    row: dict[str, Any],
    *,
    x_mm: float,
    y_mm: float,
    z_mm: float,
    rz_deg: float,
    flip_x: bool,
    label: str | None,
    tier: str,
) -> dict[str, Any]:
    tag = re.sub(r"[^A-Za-z0-9_.-]+", "_", label or row.get("package") or row["id"][:32]).strip("_") or "part"
    if not LABEL_RE.fullmatch(tag):
        raise catalog.Refused(f"invalid component label {label!r}")
    dims = catalog.axis_dims(row)
    return {
        "label": tag,
        "id": row["id"],
        "title": row.get("title") or "",
        "kind": row.get("kind") or "",
        "package": row.get("package") or "",
        "tier": tier,
        "position_mm": [round(float(x_mm), 3), round(float(y_mm), 3), round(float(z_mm), 3)],
        "rotation_z_deg": round(float(rz_deg), 3),
        "flip_x": bool(flip_x),
        "size_mm": row.get("size_mm"),
        "cad_zup_mm": dims["cad_zup_mm"],
        "source_file": row.get("source_file") or "",
        "license": row.get("license") or pin.LICENSE,
    }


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
    entry = _build_entry(
        row, x_mm=x_mm, y_mm=y_mm, z_mm=z_mm, rz_deg=rz_deg, flip_x=flip_x, label=label, tier=tier
    )
    updated = [c for c in items if c.get("label") != entry["label"]]
    if len(updated) >= MAX_PLACED:
        raise catalog.Refused(f"at most {MAX_PLACED} placed components per job")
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
    append: bool = False,
    cache: Path | None = None,
) -> dict[str, Any]:
    """Match a `.kicad_pcb` and stage all matched components centered in `<job>/components.json`.

    Replaces prior staged components by default so revised PCBs never leave stale ghost parts;
    pass `append=True` to merge into existing placements.
    """
    if tier not in STUDIO_TIERS:
        raise catalog.Refused("Studio overlay tier must be 'engine' or 'collision' (plain glTF 2.0)")
    if not math.isfinite(z_mm) or abs(z_mm) > MAX_COORD_MM:
        raise catalog.Refused(f"z_mm must be finite and within +/-{MAX_COORD_MM:.0f}")
    job_dir = checked_job_dir(job)
    root = cache or catalog.data_dir()
    res = match_pcb(pcb_path, cache=root)
    rows_by_id = {r["id"]: r for r in catalog.load_catalog(root)}
    board_thickness = float(res["board_mm"][2]) if res.get("board_mm") else 1.6

    existing = _read_placed(job_dir) if append else []
    staged: list[dict[str, Any]] = []
    missing_glbs: list[str] = []
    for idx, item in enumerate(res["matched"], 1):
        xy = item["centered_xy_mm"] or [0.0, 0.0]
        off_z = float((item.get("model_offset_mm") or [0.0, 0.0, 0.0])[2])
        label = item["reference"] or f"P{idx}"
        rz = float(item.get("composed_rz_deg", item["kicad_at_mm"][2]))
        is_bottom = str(item.get("layer", "F.Cu")).startswith("B.")
        z_pos = round(z_mm - board_thickness - off_z, 3) if is_bottom else round(z_mm + off_z, 3)
        row = rows_by_id[item["part"]["id"]]
        entry = _build_entry(
            row, x_mm=xy[0], y_mm=xy[1], z_mm=z_pos, rz_deg=rz, flip_x=is_bottom, label=label, tier=tier
        )
        existing = [c for c in existing if c.get("label") != entry["label"]]
        if len(existing) >= MAX_PLACED:
            raise catalog.Refused(f"at most {MAX_PLACED} placed components per job")
        existing.append(entry)
        staged.append(entry)
        chk = catalog.verify_cached_glb(row, tier, root)
        if not (chk and chk["valid"]):
            missing_glbs.append(row["id"])

    manifest = _write_placed(job_dir, existing)
    return {
        "ok": True,
        "pcb": str(pcb_path),
        "manifest": str(manifest),
        "replaced": not append,
        "staged_count": len(staged),
        "total_count": len(existing),
        "unmatched_count": res["unmatched_count"],
        "missing_glbs": sorted(set(missing_glbs)),
        "board_mm": res["board_mm"],
        "recommended_min_internal_height_mm": res["recommended_min_internal_height_mm"],
        "origin_note": ORIGIN_NOTE,
    }


def unplace_part(job: str | Path, target: str | None = None, *, remove_all: bool = False) -> dict[str, Any]:
    job_dir = checked_job_dir(job)
    items = _read_placed(job_dir)
    if remove_all:
        manifest = _write_placed(job_dir, [])
        return {"ok": True, "manifest": str(manifest), "removed": len(items), "count": 0}
    if not target:
        raise catalog.Refused("pass a component label/id or --all to unplace")
    kept = [c for c in items if c.get("label") != target and c.get("id") != target]
    removed = len(items) - len(kept)
    if removed == 0:
        raise catalog.PartsError(f"no placed component matching {target!r} in {job_dir / 'components.json'}")
    manifest = _write_placed(job_dir, kept)
    return {"ok": True, "manifest": str(manifest), "removed": removed, "count": len(kept)}


def list_placed(job: str | Path, cache: Path | None = None) -> dict[str, Any]:
    job_dir = checked_job_dir(job)
    if (job_dir / "components.json").is_symlink():
        raise catalog.Refused(f"refused symlink {job_dir / 'components.json'}")
    res = resolve_manifest(job_dir, cache=cache)
    if res["error"] and not res["exists"]:
        raise catalog.PartsError(res["error"])
    items = [{**c, "glb_cached": c["cached"]} for c in res["components"]]
    return {"ok": True, "job": str(job_dir), "count": len(items), "components": items}
