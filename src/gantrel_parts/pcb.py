"""KiCad .kicad_pcb footprint-to-3D matching and PCB batch staging.

Pure Python standard library. Parses KiCad 6+ (and legacy KiCad 5 `module`/`gr_arc`) S-expressions,
composes visible `(model (offset/rotate))` transforms with proper B.Cu Rx(180) conjugation, computes
exact circular `gr_arc` bounds, and delegates manifest persistence to `gantrel_parts.manifest`.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from . import catalog, manifest, pin

CONNECTOR_KINDS = frozenset({"connector", "switch", "display", "battery-holder"})
ORIGIN_NOTE = (
    "codepawl/kicad-3d-glb meshes are bounding-box centered in X/Z and grounded at y=0 "
    "(so through-hole lead protrusion is included in height_y_mm); verify seating-plane "
    "and Pin-1 origin alignment visually in Gantrel Studio."
)
MAX_BOARD_THICKNESS_MM = 20.0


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


def _xyz_of(
    parent: list[Any], tag: str, default: tuple[float, float, float], *, scale: float = 1.0
) -> list[float]:
    sub = _child(parent, tag)
    xyz = _child(sub, "xyz") if sub else None
    if xyz and len(xyz) >= 4:
        vals = [_flt(xyz[1]), _flt(xyz[2]), _flt(xyz[3])]
        if all(v is not None for v in vals):
            return [round(float(v) * scale, 3) for v in vals]  # type: ignore[arg-type]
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
        # KiCad 6+ uses (offset (xyz mm)); KiCad 5 used (at (xyz inches)).
        if _child(m, "offset") is not None:
            offset_mm = _xyz_of(m, "offset", (0.0, 0.0, 0.0))
        elif _child(m, "at") is not None:
            offset_mm = _xyz_of(m, "at", (0.0, 0.0, 0.0), scale=25.4)
        else:
            offset_mm = [0.0, 0.0, 0.0]
        out.append({
            "path": str(m[1]),
            "hidden": _model_hidden(m),
            "offset_mm": offset_mm,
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
    two_pi = 2.0 * math.pi
    if abs(sweep) >= two_pi - 1e-9:
        return True
    if sweep >= 0:
        return ((theta - a0) % two_pi) <= sweep + 1e-9
    return ((a0 - theta) % two_pi) <= (-sweep) + 1e-9


def _arc_points(item: list[Any]) -> list[tuple[float, float]]:
    """Compute exact bounding points (endpoints + swept cardinal extrema) for KiCad 5 and 6+ gr_arc."""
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
        a1, am, a2 = math.atan2(y1 - uy, x1 - ux), math.atan2(ym - uy, xm - ux), math.atan2(y2 - uy, x2 - ux)
        two_pi = 2.0 * math.pi
        ccw_2, ccw_m = (a2 - a1) % two_pi, (am - a1) % two_pi
        sweep = ccw_2 if ccw_m <= ccw_2 + 1e-9 else ccw_2 - two_pi
        for card in (0.0, math.pi / 2.0, math.pi, 1.5 * math.pi):
            if _angle_on_sweep(card, a1, sweep):
                pts.append((ux + r * math.cos(card), uy + r * math.sin(card)))
        return pts

    if ang_node and len(ang_node) >= 2 and _flt(ang_node[1]) is not None:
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


def _edge_bounds(pcb_node: list[Any]) -> dict[str, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    for item in pcb_node[1:]:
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


def _match_pcb_core(
    pcb_path: Path,
    *,
    process: str,
    fit: str,
    root: Path,
    rows: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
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

    by_model, by_stem = _build_indexes(rows)
    rows_by_id = {r["id"]: r for r in rows}

    thickness_mm = 1.6
    gen = _child(pcb_node, "general")
    if gen:
        th = _child(gen, "thickness")
        if th and len(th) >= 2:
            t_val = _flt(th[1])
            if t_val is None or not (0.0 < t_val <= MAX_BOARD_THICKNESS_MM):
                raise catalog.Refused(f"invalid PCB thickness {th[1]!r} (expected 0 < mm <= {MAX_BOARD_THICKNESS_MM})")
            thickness_mm = round(t_val, 3)

    bounds = _edge_bounds(pcb_node)
    matched: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    warnings: list[str] = []
    max_top, max_bottom = 0.0, 0.0

    for fp in _children(pcb_node, "footprint") + _children(pcb_node, "module"):
        fp_name = str(fp[1]) if len(fp) >= 2 else ""
        ref, val = _fp_ref_and_value(fp)
        lay_node = _child(fp, "layer")
        layer = str(lay_node[1]) if lay_node and len(lay_node) >= 2 else "F.Cu"
        is_bottom = layer.startswith("B.")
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
        if hit is None:
            for m in visible_models:
                stem = _norm_model_key(m["path"]).split("/", 1)[-1]
                cands = by_stem.get(stem) or []
                if len(cands) == 1:
                    hit, quality, matched_model = cands[0], "exact_model_stem", m
                    break
        # Only fall back to footprint name when the footprint declared NO (model ...) entries.
        if hit is None and not parsed_models and ":" in fp_name:
            lib, stem = fp_name.split(":", 1)
            k = f"{lib}/{stem}".lower()
            if k in by_model:
                hit, quality = by_model[k], "exact_footprint"
        if hit is None and not parsed_models:
            cands = by_stem.get(fp_name.split(":", 1)[-1].lower()) or []
            if len(cands) == 1:
                hit, quality = cands[0], "exact_stem"

        # Compose footprint position with (model (offset/rotate)); B.Cu applies Rx(180) conjugation.
        off_x, off_y, off_z = (matched_model["offset_mm"] if matched_model else [0.0, 0.0, 0.0])
        m_rot = (matched_model["rotate_deg"] if matched_model else [0.0, 0.0, 0.0])
        m_scale = (matched_model["scale"] if matched_model else [1.0, 1.0, 1.0])
        eff_y = -off_y if is_bottom else off_y
        rad = math.radians(rot or 0.0)
        cad_dx = off_x * math.cos(rad) - eff_y * math.sin(rad)
        cad_dy = off_x * math.sin(rad) + eff_y * math.cos(rad)
        composed_rz = round(((rot or 0.0) + m_rot[2] if is_bottom else (rot or 0.0) - m_rot[2]) % 360.0, 3)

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

        if len(visible_models) > 1:
            warnings.append(
                f"{ref or fp_name}: footprint declares {len(visible_models)} visible 3D models; "
                f"matched {matched_model['path']!r} and skipped {len(visible_models) - 1} additional model(s)"
            )
        if abs(m_rot[0]) > 1e-6 or abs(m_rot[1]) > 1e-6:
            warnings.append(
                f"{ref or fp_name}: non-planar model rotation (rx={m_rot[0]}, ry={m_rot[1]} deg) "
                "is not represented by rotation_z_deg + flip_x; verify orientation and height manually"
            )
        if any(abs(s - 1.0) > 1e-4 for s in m_scale):
            warnings.append(
                f"{ref or fp_name}: non-unit model scale ({m_scale}) is not applied to catalog mesh; "
                "verify clearance height and Studio overlay manually"
            )

        h = catalog.axis_dims(hit)["height_y_mm"] or 0.0
        protrusion = max(0.0, h + off_z)
        if is_bottom:
            max_bottom = max(max_bottom, protrusion)
        else:
            max_top = max(max_top, protrusion)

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
    result = {
        "ok": True,
        "pcb": str(pcb_path),
        "board_thickness_mm": thickness_mm,
        "board_mm": [bounds["width_mm"], bounds["height_mm"], thickness_mm] if bounds else None,
        "matched_count": len(matched),
        "unmatched_count": len(unmatched),
        "max_top_height_mm": round(max_top, 3),
        "max_bottom_height_mm": round(max_bottom, 3),
        "recommended_min_internal_height_mm": round(max_bottom + thickness_mm + max_top + 2.0 * c, 3),
        "rotation_order": manifest.ROTATION_ORDER,
        "origin_note": ORIGIN_NOTE,
        "warnings": warnings,
        "matched": matched,
        "unmatched": unmatched,
        "license": pin.LICENSE,
        "attribution": pin.ATTRIBUTION,
    }
    return result, rows_by_id


def match_pcb(
    pcb_path: Path,
    *,
    process: str = "fdm",
    fit: str = "clearance",
    cache: Path | None = None,
) -> dict[str, Any]:
    """Match `.kicad_pcb` footprints and visible `(model ...)` entries to the pinned KiCad 3D catalog."""
    root = cache or catalog.data_dir()
    rows = catalog.load_catalog(root)
    result, _ = _match_pcb_core(pcb_path, process=process, fit=fit, root=root, rows=rows)
    return result


def place_pcb(
    pcb_path: Path,
    job: str | Path,
    *,
    z_mm: float = 0.0,
    tier: str = "engine",
    append: bool = False,
    cache: Path | None = None,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    """Match a `.kicad_pcb` and stage all matched components centered in `<job>/components.json`."""
    if tier not in manifest.STUDIO_TIERS:
        raise catalog.Refused("Studio overlay tier must be 'engine' or 'collision' (plain glTF 2.0)")
    if isinstance(z_mm, bool) or not isinstance(z_mm, (int, float)) or not math.isfinite(z_mm) or abs(z_mm) > manifest.MAX_COORD_MM:
        raise catalog.Refused(f"z_mm must be finite and within +/-{manifest.MAX_COORD_MM:.0f}")
    manifest.checked_job_dir(job, workspace_root=workspace_root)
    root = cache or catalog.data_dir()
    rows = catalog.load_catalog(root)
    res, rows_by_id = _match_pcb_core(pcb_path, process="fdm", fit="clearance", root=root, rows=rows)
    if res["matched"] and res["board_mm"] is None:
        raise catalog.Refused(f"{pcb_path.name} has no Edge.Cuts outline; cannot center components in Studio")

    board_thickness = float(res["board_thickness_mm"])
    used_labels: set[str] = set()
    entries: list[dict[str, Any]] = []
    checked_parts: dict[str, bool] = {}
    missing_glbs: list[str] = []

    for idx, item in enumerate(res["matched"], 1):
        xy = item["centered_xy_mm"]
        assert xy is not None
        off_z = float((item.get("model_offset_mm") or [0.0, 0.0, 0.0])[2])
        raw_label = item["reference"] or f"P{idx}"
        base_tag = manifest.sanitize_auto_label(raw_label, f"P{idx}")
        tag = base_tag
        suffix = 2
        while tag in used_labels:
            tag = f"{base_tag[:58]}_{suffix}"
            suffix += 1
        used_labels.add(tag)

        rz = float(item.get("composed_rz_deg", item["kicad_at_mm"][2]))
        is_bottom = str(item.get("layer", "F.Cu")).startswith("B.")
        z_pos = round(z_mm - board_thickness - off_z, 3) if is_bottom else round(z_mm + off_z, 3)
        row = rows_by_id[item["part"]["id"]]
        entry = manifest.build_entry(
            row, x_mm=xy[0], y_mm=xy[1], z_mm=z_pos, rz_deg=rz, flip_x=is_bottom, label=tag, tier=tier, auto_label=True
        )
        entries.append(entry)
        pid = row["id"]
        if pid not in checked_parts:
            chk = catalog.verify_cached_glb(row, tier, root)
            checked_parts[pid] = bool(chk and chk["valid"])
        if not checked_parts[pid]:
            missing_glbs.append(pid)

    manifest_path, total_items = manifest.stage_batch(job, entries, append=append, workspace_root=workspace_root)
    return {
        "ok": True,
        "pcb": str(pcb_path),
        "manifest": str(manifest_path),
        "replaced": not append,
        "staged_count": len(entries),
        "total_count": len(total_items),
        "unmatched_count": res["unmatched_count"],
        "missing_glbs": sorted(set(missing_glbs)),
        "board_mm": res["board_mm"],
        "recommended_min_internal_height_mm": res["recommended_min_internal_height_mm"],
        "warnings": res["warnings"],
        "origin_note": ORIGIN_NOTE,
    }
