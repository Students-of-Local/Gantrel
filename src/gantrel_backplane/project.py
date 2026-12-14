"""Deterministic inspection of Backplane hardware projects: KiCad PCBs, .fab.json specs,
RTL/silicon sources, embedded firmware manifests, and PCB-to-SolidCraft enclosure generation.

Pure Python standard library: runs even when Backplane or KiCad is not installed, never orders
parts, never spends money, and never writes outside the confirmed working folder.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

from gantrel_parts.pcb import _arc_points, _child, _children, _flt, _fp_ref_and_value, _parse_sexpr

# Standard 2/4-layer PCB fab DFM minimums (aligned with gantrel_printer.plan.pcb_verify).
MIN_TRACE_MM = 0.127
MIN_VIA_DRILL_MM = 0.30
MIN_ANNULAR_RING_MM = 0.15
MIN_MOUNTING_DRILL_MM = 1.8
MAX_BOARD_THICKNESS_MM = 20.0
MAX_PCB_BYTES = 32 * 1024 * 1024
MAX_TEXT_BYTES = 1 * 1024 * 1024

FAB_KINDS: dict[str, dict[str, set[Any]]] = {
    "pcb": {
        "layers": {1, 2, 4, 6, 8, 10, 12, 14, 16},
        "thickness_mm": {0.4, 0.6, 0.8, 1.0, 1.2, 1.6, 2.0},
        "finish": {"hasl", "hasl_lead_free", "enig", "osp"},
        "copper_oz": {1, 2},
    },
    "flex": {"layers": {1, 2, 4}},
    "hdi": {"layers": {4, 6, 8, 10, 12, 14, 16}},
    "aluminum": {"thickness_mm": {0.8, 1.0, 1.2, 1.6}, "finish": {"hasl", "hasl_lead_free"}},
    "copper_core": {"thickness_mm": {1.0, 1.2, 1.6}},
    "rogers": {"thickness_mm": {0.51, 0.76, 1.52}, "finish": {"enig", "osp"}},
    "ptfe": {"thickness_mm": {0.76, 1.52}, "finish": {"enig", "osp"}},
    "3dp": {"process": {"mjf", "sla", "sls", "fdm", "slm"}},
    "cnc": {"tolerance": {"standard", 0.1, 0.05, 0.02}},
    "sheetmetal": {},
}

TT_REQUIRED_PORTS = ("ui_in", "uo_out", "uio_in", "uio_out", "uio_oe", "ena", "clk", "rst_n")
SILICON_TOOLS = ("verilator", "yosys", "iverilog", "openroad", "librelane", "sby", "klayout", "magic")
FIRMWARE_TOOLS = ("probe-rs", "arm-none-eabi-gcc", "riscv64-unknown-elf-gcc", "openocd", "cargo")
FIRMWARE_MANIFESTS = ("Cargo.toml", "CMakeLists.txt", "platformio.ini", "prj.conf", "Makefile")

_MH_REF_RE = re.compile(r"^(?:MH|H)\d+$", re.I)
_TOKEN_RE = re.compile(r"\b(?:begin|end|always_ff|always)\b|;")
_CLOCKED_HEAD_RE = re.compile(r"\balways(?:_ff)?\s*@\s*\(([^)]*)\)")
_EDGE_RE = re.compile(r"\b(?:posedge|negedge)\b")


def _read_limited(path: Path, max_bytes: int, *, errors: str = "replace") -> str:
    st = path.stat()
    if st.st_size > max_bytes:
        raise ValueError(f"{path.name} exceeds {max_bytes // (1024 * 1024)} MB size limit")
    return path.read_text(encoding="utf-8", errors=errors)


def _contained(root: Path, path: Path) -> bool:
    try:
        real_root = Path(os.path.realpath(root))
        real_path = Path(os.path.realpath(path))
    except OSError:
        return False
    return real_path == real_root or real_path.is_relative_to(real_root)


def files_under(root: Path, pattern: str) -> list[Path]:
    """Return sorted regular files under root matching pattern, skipping .git and escaping links."""
    real_root = Path(os.path.realpath(root))
    out: list[Path] = []
    for p in sorted(real_root.rglob(pattern)):
        if ".git" in p.relative_to(real_root).parts:
            continue
        if p.is_file() and _contained(real_root, p):
            out.append(p)
    return out


# ---------------------------------------------------------------- KiCad PCB inspection


def _pt_key(x: float, y: float) -> tuple[int, int]:
    return (round(x * 20), round(y * 20))  # 0.05 mm snap for outline closure


def _pad_drill_mm(pad: list[Any]) -> float | None:
    dr = _child(pad, "drill")
    if not dr or len(dr) < 2:
        return None
    if dr[1] == "oval":
        if len(dr) < 4:
            return None
        d1, d2 = _flt(dr[2]), _flt(dr[3])
        if d1 is None or d2 is None or d1 <= 0 or d2 <= 0:
            return None
        return min(d1, d2)
    val = _flt(dr[1])
    return val if (val is not None and val > 0) else None


def parse_kicad_pcb(path: Path) -> dict[str, Any]:
    """Extract board dimensions, layers, mounting holes, and fab DFM metrics from a .kicad_pcb."""
    return _measure_board(path, _read_board(path))[0]


def _read_board(path: Path, *, strict: bool = False) -> list:
    trees = _parse_sexpr(_read_limited(path, MAX_PCB_BYTES, errors="strict" if strict else "replace"))
    if strict and len(trees) != 1:
        raise ValueError("expected exactly one PCB root")
    pcb = next((t for t in trees if isinstance(t, list) and t and t[0] == "kicad_pcb"), None)
    if pcb is None:
        raise ValueError(f"{path.name} is not a KiCad PCB file (missing kicad_pcb root)")

    return pcb


def _measure_board(path: Path, pcb: list) -> tuple[dict[str, Any], tuple[float, float]]:
    thickness_mm = 1.6
    gen = _child(pcb, "general")
    if gen:
        th = _child(gen, "thickness")
        if th and len(th) >= 2:
            t_val = _flt(th[1])
            if t_val is None or not (0.0 < t_val <= MAX_BOARD_THICKNESS_MM):
                raise ValueError(
                    f"invalid PCB thickness {th[1]!r} (expected 0 < mm <= {MAX_BOARD_THICKNESS_MM})"
                )
            thickness_mm = t_val

    copper_layers = 0
    layers_node = _child(pcb, "layers")
    if layers_node:
        for item in layers_node[1:]:
            if isinstance(item, list) and len(item) >= 3 and str(item[1]).endswith(".Cu"):
                copper_layers += 1

    nets = _children(pcb, "net")
    xs: list[float] = []
    ys: list[float] = []
    endpoints: Counter[tuple[int, int]] = Counter()
    closed_primitive = False

    for item in pcb[1:]:
        if not isinstance(item, list) or not item:
            continue
        tag = item[0]
        if tag not in ("gr_line", "gr_rect", "gr_arc", "gr_circle", "gr_poly"):
            continue
        lay = _child(item, "layer")
        if not lay or len(lay) < 2 or lay[1] != "Edge.Cuts":
            continue
        if tag == "gr_rect":
            st, en = _child(item, "start"), _child(item, "end")
            if st and en and len(st) >= 3 and len(en) >= 3:
                x0, y0, x1, y1 = _flt(st[1]), _flt(st[2]), _flt(en[1]), _flt(en[2])
                if None not in (x0, y0, x1, y1):
                    xs.extend([x0, x1])  # type: ignore[list-item]
                    ys.extend([y0, y1])  # type: ignore[list-item]
                    closed_primitive = True
        elif tag == "gr_circle":
            ct, en = _child(item, "center"), _child(item, "end")
            if ct and en and len(ct) >= 3 and len(en) >= 3:
                cx, cy, ex, ey = _flt(ct[1]), _flt(ct[2]), _flt(en[1]), _flt(en[2])
                if None not in (cx, cy, ex, ey):
                    r = math.hypot(ex - cx, ey - cy)  # type: ignore[operator]
                    xs.extend([cx - r, cx + r])  # type: ignore[operator]
                    ys.extend([cy - r, cy + r])  # type: ignore[operator]
                    closed_primitive = True
        elif tag == "gr_line":
            st, en = _child(item, "start"), _child(item, "end")
            if st and en and len(st) >= 3 and len(en) >= 3:
                x0, y0, x1, y1 = _flt(st[1]), _flt(st[2]), _flt(en[1]), _flt(en[2])
                if None not in (x0, y0, x1, y1):
                    xs.extend([x0, x1])  # type: ignore[list-item]
                    ys.extend([y0, y1])  # type: ignore[list-item]
                    endpoints[_pt_key(x0, y0)] += 1  # type: ignore[arg-type]
                    endpoints[_pt_key(x1, y1)] += 1  # type: ignore[arg-type]
        elif tag == "gr_arc":
            pts = _arc_points(item)
            for ax, ay in pts:
                xs.append(ax)
                ys.append(ay)
            if _child(item, "mid") is not None:
                st, en = _child(item, "start"), _child(item, "end")
                if st and en and len(st) >= 3 and len(en) >= 3:
                    x0, y0, x1, y1 = _flt(st[1]), _flt(st[2]), _flt(en[1]), _flt(en[2])
                    if None not in (x0, y0, x1, y1):
                        endpoints[_pt_key(x0, y0)] += 1  # type: ignore[arg-type]
                        endpoints[_pt_key(x1, y1)] += 1  # type: ignore[arg-type]
            elif len(pts) >= 2:
                endpoints[_pt_key(*pts[0])] += 1
                endpoints[_pt_key(*pts[1])] += 1
        elif tag == "gr_poly":
            pts_node = _child(item, "pts")
            poly_pts: list[tuple[float, float]] = []
            if pts_node:
                for xy in _children(pts_node, "xy"):
                    if len(xy) >= 3:
                        px, py = _flt(xy[1]), _flt(xy[2])
                        if px is not None and py is not None:
                            poly_pts.append((px, py))
            if len(poly_pts) >= 3:
                for px, py in poly_pts:
                    xs.append(px)
                    ys.append(py)
                closed_primitive = True

    has_outline = bool(xs and ys)
    open_ok = not endpoints or all(c >= 2 and c % 2 == 0 for c in endpoints.values())
    edge_cuts_closed = has_outline and (closed_primitive or bool(endpoints)) and open_ok
    min_x, max_x = (min(xs), max(xs)) if has_outline else (0.0, 0.0)
    min_y, max_y = (min(ys), max(ys)) if has_outline else (0.0, 0.0)
    width_mm = round(max_x - min_x, 3) if has_outline else 0.0
    height_mm = round(max_y - min_y, 3) if has_outline else 0.0

    trace_widths: list[float] = []
    for seg in _children(pcb, "segment"):
        w = _child(seg, "width")
        if w and len(w) >= 2:
            w_val = _flt(w[1])
            if w_val is not None:
                trace_widths.append(w_val)

    via_drills: list[float] = []
    annulars: list[float] = []
    for via in _children(pcb, "via"):
        sz, dr = _child(via, "size"), _child(via, "drill")
        s_val = _flt(sz[1]) if sz and len(sz) >= 2 else None
        d_val = _flt(dr[1]) if dr and len(dr) >= 2 else None
        if d_val is not None:
            via_drills.append(d_val)
            if s_val is not None:
                annulars.append((s_val - d_val) / 2.0)

    footprints = _children(pcb, "footprint") + _children(pcb, "module")
    mounting_holes: list[dict[str, float | str | bool]] = []
    for fp in footprints:
        fp_name = str(fp[1]) if len(fp) >= 2 else ""
        ref, _ = _fp_ref_and_value(fp)
        at = _child(fp, "at")
        fx = _flt(at[1]) if at and len(at) >= 3 else None
        fy = _flt(at[2]) if at and len(at) >= 3 else None
        rot = _flt(at[3]) if at and len(at) >= 4 else 0.0
        if fx is None or fy is None:
            continue
        rad = math.radians(rot or 0.0)
        cos_r, sin_r = math.cos(rad), math.sin(rad)
        is_mh = (
            "mountinghole" in fp_name.lower()
            or "mounting_hole" in fp_name.lower()
            or bool(_MH_REF_RE.fullmatch(ref.strip()))
        )
        for pad in _children(fp, "pad"):
            pad_type = str(pad[2]) if len(pad) >= 3 else ""
            if pad_type not in ("np_thru_hole", "thru_hole"):
                continue
            d_val = _pad_drill_mm(pad)
            if d_val is None or d_val < MIN_MOUNTING_DRILL_MM:
                continue
            if pad_type == "thru_hole" and not is_mh:
                continue
            pat = _child(pad, "at")
            px = (_flt(pat[1]) if pat and len(pat) >= 3 else 0.0) or 0.0
            py = (_flt(pat[2]) if pat and len(pat) >= 3 else 0.0) or 0.0
            # KiCad screen coords have +Y down and CCW rotation; flip Y to right-handed CAD (+Y up).
            hx = fx + px * cos_r + py * sin_r
            hy = fy - px * sin_r + py * cos_r
            mounting_holes.append({
                "footprint": fp_name,
                "x_mm": round(hx - min_x, 3),
                "y_mm": round(max_y - hy, 3),
                "drill_mm": round(d_val, 3),
                "plated": pad_type == "thru_hole",
            })

    min_trace = round(min(trace_widths), 4) if trace_widths else None
    min_via = round(min(via_drills), 4) if via_drills else None
    min_ring = round(min(annulars), 4) if annulars else None

    fixes: list[str] = []
    if not has_outline:
        fixes.append("Add a closed board outline on Edge.Cuts before fabrication or enclosure sizing")
    elif not edge_cuts_closed:
        fixes.append("Close the Edge.Cuts outline (at least one segment endpoint is unconnected)")
    if min_trace is not None and min_trace < MIN_TRACE_MM:
        fixes.append(f"Minimum trace width {min_trace} mm is under standard {MIN_TRACE_MM} mm (5 mil)")
    if min_via is not None and min_via < MIN_VIA_DRILL_MM:
        fixes.append(f"Minimum via drill {min_via} mm is under standard {MIN_VIA_DRILL_MM} mm")
    if min_ring is not None and min_ring < MIN_ANNULAR_RING_MM:
        fixes.append(f"Minimum via annular ring {min_ring} mm is under standard {MIN_ANNULAR_RING_MM} mm")

    return {
        "file": str(path),
        "width_mm": width_mm,
        "height_mm": height_mm,
        "thickness_mm": round(thickness_mm, 3),
        "origin_mm": [round(min_x, 3), round(min_y, 3)],
        "edge_cuts_closed": edge_cuts_closed,
        "copper_layers": copper_layers,
        "footprint_count": len(footprints),
        "net_count": len(nets),
        "mounting_holes": mounting_holes,
        "min_trace_mm": min_trace,
        "min_via_drill_mm": min_via,
        "min_annular_ring_mm": min_ring,
        "dfm_ok": len(fixes) == 0,
        "fixes": fixes,
    }, (min_x, max_y)


# ---------------------------------------------------------------- .fab.json validation


def _safe_under(root: Path, rel: str) -> Path | None:
    if not isinstance(rel, str) or not rel.strip() or "\x00" in rel:
        return None
    if Path(rel).is_absolute():
        return None
    base = Path(os.path.realpath(root))
    cand = Path(os.path.realpath(base / rel))
    return cand if (cand == base or cand.is_relative_to(base)) else None


def check_fab_file(fab_path: Path, project_root: Path | None = None) -> dict[str, Any]:
    """Validate one Backplane .fab.json file against fab-spec options and live PCB geometry."""
    del project_root
    issues: list[str] = []
    try:
        data = json.loads(_read_limited(fab_path, MAX_TEXT_BYTES))
    except (OSError, ValueError) as e:
        return {"file": str(fab_path), "ok": False, "issues": [f"cannot read JSON: {e}"]}
    if not isinstance(data, dict):
        return {"file": str(fab_path), "ok": False, "issues": ["fab.json root must be a JSON object"]}

    kind = data.get("kind")
    if kind not in FAB_KINDS:
        issues.append(f"unknown kind {kind!r}; expected one of {', '.join(sorted(FAB_KINDS))}")
    qty = data.get("qty")
    if isinstance(qty, bool) or not isinstance(qty, int) or qty < 1:
        issues.append("qty must be a positive integer")

    options = data.get("options") if "options" in data else {}
    if not isinstance(options, dict):
        issues.append("options must be an object")
        options = {}
    elif kind in FAB_KINDS:
        for opt, allowed in FAB_KINDS[kind].items():
            if opt in options:
                val = options[opt]
                if isinstance(val, bool) or val not in allowed:
                    issues.append(f"{kind} option {opt}={val!r} not in {sorted(allowed, key=str)}")
        if kind == "sheetmetal" and "thickness_mm" in options:
            raw_th = options["thickness_mm"]
            th = None if isinstance(raw_th, bool) else _flt(raw_th)
            if th is None or not (0.5 <= th <= 6.0):
                issues.append("sheetmetal thickness_mm must be between 0.5 and 6.0 mm")

    source_rel = data.get("source")
    source_path: Path | None = None
    if not isinstance(source_rel, str) or not source_rel.strip():
        issues.append("missing source file path")
    else:
        source_path = _safe_under(fab_path.parent, source_rel)
        if source_path is None:
            issues.append(f"source {source_rel!r} escapes the fab file folder")
        elif not source_path.is_file():
            issues.append(f"source file not found: {source_rel}")

    features = data.get("features") if "features" in data else {}
    if not isinstance(features, dict):
        issues.append("features must be an object")
        features = {}
    elif source_path and source_path.is_file() and source_path.suffix == ".kicad_pcb":
        try:
            board = parse_kicad_pcb(source_path)
            for key in ("width_mm", "height_mm"):
                raw_f = features.get(key)
                fval = None if isinstance(raw_f, bool) else _flt(raw_f)
                if fval is None:
                    issues.append(f"PCB fab.json is missing measured features.{key}")
                elif abs(fval - board[key]) > 0.25:
                    issues.append(f"stale features.{key}={fval} mm != board {board[key]} mm")
            if board["min_via_drill_mm"] is not None:
                raw_md = features.get("min_drill_mm")
                md = None if isinstance(raw_md, bool) else _flt(raw_md)
                if md is None:
                    issues.append("PCB fab.json is missing measured features.min_drill_mm")
                elif abs(md - board["min_via_drill_mm"]) > 0.02:
                    issues.append(
                        f"stale features.min_drill_mm={md} mm != board {board['min_via_drill_mm']} mm"
                    )
        except ValueError as e:
            issues.append(str(e))

    return {"file": str(fab_path), "kind": kind, "name": data.get("name"), "ok": not issues, "issues": issues}


# ---------------------------------------------------------------- Silicon / RTL & Firmware checks


def _strip_hdl_noise(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//.*", "", text)
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', text)


def _skip_ws(text: str, pos: int) -> int:
    n = len(text)
    while pos < n and text[pos].isspace():
        pos += 1
    return pos


def _skip_balanced_parens(text: str, pos: int) -> int:
    n = len(text)
    pos = _skip_ws(text, pos)
    if pos >= n or text[pos] != "(":
        return pos
    depth = 0
    while pos < n:
        ch = text[pos]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return pos + 1
        pos += 1
    return n


def _consume_hdl_statement(clean: str, pos: int, rec: int = 0) -> int:
    """Return the end index of one complete Verilog/SystemVerilog statement starting at pos."""
    n = len(clean)
    pos = _skip_ws(clean, pos)
    if pos >= n:
        return n
    if rec > 64:
        semi = clean.find(";", pos)
        return semi + 1 if semi != -1 else n

    mod = re.match(r"(?:unique0|unique|priority)\b", clean[pos:])
    if mod:
        pos = _skip_ws(clean, pos + mod.end())
        if pos >= n:
            return n

    m = re.match(r"[A-Za-z_]\w*", clean[pos:])
    kw = m.group(0) if m else ""
    if kw == "begin":
        depth = 0
        for tok in _TOKEN_RE.finditer(clean, pos):
            word = tok.group(0)
            if word == "begin":
                depth += 1
            elif word == "end":
                depth -= 1
                if depth == 0:
                    return tok.end()
        return n
    if kw in ("case", "casex", "casez"):
        depth = 0
        for tok in re.finditer(r"\b(?:casex|casez|case|endcase)\b", clean[pos:]):
            word = tok.group(0)
            if word == "endcase":
                depth -= 1
                if depth == 0:
                    return pos + tok.end()
            else:
                depth += 1
        return n
    if kw == "if":
        after_cond = _skip_balanced_parens(clean, pos + len(kw))
        end = _consume_hdl_statement(clean, after_cond, rec + 1)
        nxt = _skip_ws(clean, end)
        if re.match(r"else\b", clean[nxt:]):
            return _consume_hdl_statement(clean, nxt + 4, rec + 1)
        return end
    if kw in ("for", "while", "repeat"):
        after_hdr = _skip_balanced_parens(clean, pos + len(kw))
        return _consume_hdl_statement(clean, after_hdr, rec + 1)

    semi = clean.find(";", pos)
    return semi + 1 if semi != -1 else n


def _iter_clocked_always_bodies(clean: str) -> list[str]:
    """Extract full bodies of posedge/negedge always/always_ff blocks, including unbraced if/else/case/for."""
    bodies: list[str] = []
    n = len(clean)
    for m in _CLOCKED_HEAD_RE.finditer(clean):
        if not _EDGE_RE.search(m.group(1)):
            continue
        pos = _skip_ws(clean, m.end())
        if pos >= n:
            continue
        end = _consume_hdl_statement(clean, pos)
        if end > pos:
            bodies.append(clean[pos:end])
    return bodies


def _has_blocking_assignment(body: str) -> bool:
    scrubbed = re.sub(r"\bfor\s*\([^)]*\)", "", body)
    scrubbed = re.sub(r"\b(?:localparam|parameter)\b[^;]*;", "", scrubbed)
    return bool(re.search(r"(?<![<>=!])=(?!=)", scrubbed))


def inspect_silicon(root: Path) -> dict[str, Any]:
    """Detect RTL/Tiny Tapeout/OpenLane files and run deterministic static checks."""
    real_root = Path(os.path.realpath(root))
    hdl_files = sorted(
        p for p in files_under(real_root, "*")
        if p.suffix in (".v", ".sv")
    )
    info_yaml = real_root / "info.yaml"
    sby_files = files_under(real_root, "*.sby")
    issues: list[str] = []
    modules: list[str] = []

    for hdl in hdl_files[:50]:
        try:
            text = _read_limited(hdl, MAX_TEXT_BYTES)
        except (OSError, ValueError) as e:
            issues.append(f"{hdl.name}: {e}")
            continue
        clean = _strip_hdl_noise(text)
        found_mods = re.findall(r"\bmodule\s+([A-Za-z_]\w*)", clean)
        modules.extend(found_mods)
        for mod in re.finditer(r"\bmodule\s+(tt_um_[A-Za-z0-9_]*)\b(.*?)\bendmodule\b", clean, re.S):
            missing = [p for p in TT_REQUIRED_PORTS if not re.search(rf"\b{p}\b", mod.group(2))]
            if missing:
                issues.append(f"{hdl.name}: Tiny Tapeout top module missing ports: {', '.join(missing)}")
        for body in _iter_clocked_always_bodies(clean):
            if _has_blocking_assignment(body):
                issues.append(f"{hdl.name}: blocking assignment '=' inside clocked always block (use '<=')")
                break

    present = bool(hdl_files or info_yaml.is_file() or sby_files)
    return {
        "present": present,
        "hdl_files": [str(p.relative_to(real_root)) for p in hdl_files[:25]],
        "modules": modules[:25],
        "tiny_tapeout": info_yaml.is_file() or any(m.startswith("tt_um_") for m in modules),
        "formal_specs": [str(p.relative_to(real_root)) for p in sby_files[:10]],
        "tools": {t: shutil.which(t) for t in SILICON_TOOLS if shutil.which(t)},
        "ok": not issues,
        "issues": issues,
    }


def inspect_firmware(root: Path) -> dict[str, Any]:
    """Detect embedded firmware manifests alongside the hardware project."""
    real_root = Path(os.path.realpath(root))
    found: list[str] = []
    for base in (real_root, real_root / "firmware", real_root / "fw"):
        if not base.is_dir() or not _contained(real_root, base):
            continue
        for name in FIRMWARE_MANIFESTS:
            cand = base / name
            if cand.is_file() and _contained(real_root, cand):
                found.append(str(cand.relative_to(real_root)))
    return {
        "present": bool(found),
        "manifests": sorted(set(found)),
        "tools": {t: shutil.which(t) for t in FIRMWARE_TOOLS if shutil.which(t)},
    }


def inspect_project(project_dir: Path) -> dict[str, Any]:
    """Inspect a Backplane / KiCad / RTL / firmware hardware project directory."""
    root = Path(os.path.realpath(project_dir))
    if not root.is_dir():
        raise FileNotFoundError(f"project folder not found: {project_dir}")

    pcbs = files_under(root, "*.kicad_pcb")
    schs = files_under(root, "*.kicad_sch")
    steps = files_under(root, "*.step")
    fabs = files_under(root, "*.fab.json")

    boards = [parse_kicad_pcb(p) for p in pcbs[:10]]
    fab_results = [check_fab_file(f, root) for f in fabs[:20]]
    silicon = inspect_silicon(root)
    firmware = inspect_firmware(root)
    review_md = root / ".backplane" / "review.md"

    fixes: list[str] = []
    for b in boards:
        fixes.extend(b["fixes"])
    for fr in fab_results:
        fixes.extend(f"{Path(fr['file']).name}: {iss}" for iss in fr["issues"])
    fixes.extend(silicon["issues"])

    return {
        "ok": len(fixes) == 0,
        "project": str(root),
        "boards": boards,
        "schematics": [str(p.relative_to(root)) for p in schs[:20]],
        "step_models": [str(p.relative_to(root)) for p in steps[:20]],
        "fab_checks": fab_results,
        "silicon": silicon,
        "firmware": firmware,
        "review_md": str(review_md) if review_md.is_file() and _contained(root, review_md) else None,
        "fixes": fixes,
    }


# ---------------------------------------------------------------- PCB-to-SolidCraft enclosure


def _finite_param(name: str, val: float) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise ValueError(f"{name} must be a finite number")
    return float(val)


def build_enclosure_design(
    pcb_path: Path,
    *,
    clearance_mm: float = 0.5,
    wall_mm: float = 2.4,
    height_mm: float = 14.0,
    boss_height_mm: float = 3.0,
    max_plate_mm: float = 220.0,
    envelopes: Path | None = None,
) -> dict[str, Any]:
    """Generate a single-body SolidCraft design.json for a printable enclosure matching a .kicad_pcb."""
    clearance_mm = _finite_param("clearance_mm", clearance_mm)
    wall_mm = _finite_param("wall_mm", wall_mm)
    height_mm = _finite_param("height_mm", height_mm)
    boss_height_mm = _finite_param("boss_height_mm", boss_height_mm)
    max_plate_mm = _finite_param("max_plate_mm", max_plate_mm)

    if clearance_mm < 0.2:
        raise ValueError("clearance_mm must be at least 0.2 mm for printable board fit")
    if wall_mm < 1.2:
        raise ValueError("wall_mm must be at least 1.2 mm for printable enclosure walls")
    if boss_height_mm < 1.0:
        raise ValueError("boss_height_mm must be at least 1.0 mm for printable standoffs")
    pcb = _read_board(pcb_path, strict=envelopes is not None)
    board, datum = _measure_board(pcb_path, pcb)
    if not board["edge_cuts_closed"] or board["width_mm"] <= 0 or board["height_mm"] <= 0:
        raise ValueError(f"{pcb_path.name} has no closed Edge.Cuts outline to size an enclosure")

    min_height = round(wall_mm + boss_height_mm + board["thickness_mm"] + 2.0, 2)
    if height_mm < min_height:
        raise ValueError(f"height_mm ({height_mm}) is too short for board+boss+wall (need >= {min_height} mm)")

    inner_x = round(board["width_mm"] + 2.0 * clearance_mm, 3)
    inner_y = round(board["height_mm"] + 2.0 * clearance_mm, 3)
    outer_x = round(inner_x + 2.0 * wall_mm, 3)
    outer_y = round(inner_y + 2.0 * wall_mm, 3)
    if outer_x > max_plate_mm or outer_y > max_plate_mm or height_mm > max_plate_mm:
        raise ValueError(
            f"enclosure {outer_x} x {outer_y} x {round(height_mm, 3)} mm exceeds the {max_plate_mm:.0f} mm build plate"
        )

    commands: list[dict[str, Any]] = [
        {
            "command": "solid.box",
            "params": {
                "length": outer_x,
                "width": outer_y,
                "height": round(height_mm, 3),
                "corner": [0, 0, 0],
                "body_name": "Enclosure",
            },
        },
        {
            "command": "solid.shell",
            "params": {
                "faces": [[round(outer_x / 2.0, 3), round(outer_y / 2.0, 3), round(height_mm, 3)]],
                "thickness": round(wall_mm, 3),
                "body": "Enclosure",
            },
        },
    ]

    bosses: list[dict[str, float]] = []
    boss_names: list[str] = []
    pilot_cuts: list[dict[str, Any]] = []
    for idx, mh in enumerate(board["mounting_holes"], 1):
        hx = float(mh["x_mm"])
        hy = float(mh["y_mm"])
        if not (0.0 <= hx <= board["width_mm"] and 0.0 <= hy <= board["height_mm"]):
            continue
        cx = round(wall_mm + clearance_mm + hx, 3)
        cy = round(wall_mm + clearance_mm + hy, 3)
        drill = float(mh["drill_mm"])
        boss_od = round(max(drill + 3.2, 5.5), 3)
        pilot_d = round(max(drill - 0.3, 1.8), 3)
        bname = f"Boss_{idx}"
        boss_names.append(bname)
        commands.append({
            "command": "solid.cylinder",
            "params": {
                "diameter": boss_od,
                "height": round(boss_height_mm, 3),
                "base": [cx, cy, round(wall_mm, 3)],
                "axis": "Z",
                "body_name": bname,
            },
        })
        pilot_cuts.append({
            "command": "solid.cylinder",
            "params": {
                "diameter": pilot_d,
                "height": round(boss_height_mm, 3),
                "base": [cx, cy, round(wall_mm, 3)],
                "axis": "Z",
                "operation": "cut",
                "targets": ["Enclosure"],
            },
        })
        bosses.append({"x_mm": cx, "y_mm": cy, "boss_od_mm": boss_od, "pilot_mm": pilot_d})

    if boss_names:
        commands.append({
            "command": "solid.combine",
            "params": {
                "target": "Enclosure",
                "tools": boss_names,
                "operation": "join",
            },
        })
        commands.extend(pilot_cuts)

    sources = [
        f"PCB Edge.Cuts from {pcb_path.name}: {board['width_mm']} x {board['height_mm']} x {board['thickness_mm']} mm",
        f"Board clearance: +{clearance_mm} mm per side (+{2 * clearance_mm} mm total)",
        f"Wall thickness: {wall_mm} mm; mounting boss height: {boss_height_mm} mm ({len(bosses)} holes, right-handed CAD +Y up)",
    ]
    result = {
        "design": {"sources": sources, "commands": commands},
        "summary": {
            "ok": True,
            "pcb": str(pcb_path),
            "board_mm": [board["width_mm"], board["height_mm"], board["thickness_mm"]],
            "outer_mm": [outer_x, outer_y, round(height_mm, 3)],
            "inner_mm": [inner_x, inner_y, round(height_mm - wall_mm, 3)],
            "boss_count": len(bosses),
            "bosses": bosses,
        },
    }

    if envelopes is not None:
        from .envelopes import check_fit

        summary = result["summary"]
        summary["fit"] = check_fit(
            pcb, datum, summary, boss_names, envelopes, clearance_mm, wall_mm, boss_height_mm
        )
        summary["ok"] = summary["fit"]["ok"]
    return result
