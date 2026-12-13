"""Millimeter unit normalization for Forma's exported 3MF, STEP, GLB, and SVG blueprints.

Forma writes raw geometry coordinates to STL and tags 3MF, STEP, and SVG with meters. Gantrel scripts are
authored in millimeters (matching Smoothstone, SolidCraft, Studio, and slicers), so STL is already in mm,
3MF/STEP/SVG are re-tagged to millimeters, and GLB nodes receive a 0.001 scale to satisfy glTF 2.0 meters.
"""

from __future__ import annotations

import io
import json
import re
import struct
import zipfile

_GLB_MAGIC = b"glTF"
_CHUNK_JSON = 0x4E4F534A
_SVG_DIM = re.compile(r">(-?\d+\.\d+)\s+m</text>")
_SVG_SIZE = re.compile(r"(SIZE:\s*-?\d+\.\d+\s*x\s*-?\d+\.\d+\s*x\s*-?\d+\.\d+)\s+m</text>")
_SVG_VOL = re.compile(r"(VOL:\s*-?\d+\.\d+)\s+m\^3")


def normalize_3mf_mm(data: bytes) -> bytes:
    """Change Forma's 3MF model unit from meter to millimeter without altering mesh geometry."""
    src = io.BytesIO(data)
    dst = io.BytesIO()
    patched = False
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            body = zin.read(info.filename)
            if info.filename == "3D/3dmodel.model":
                text = body.decode("utf-8")
                if 'unit="meter"' in text:
                    text = text.replace('unit="meter"', 'unit="millimeter"', 1)
                    patched = True
                elif 'unit="millimeter"' in text:
                    patched = True
                body = text.encode("utf-8")
            zout.writestr(info, body)
    if not patched:
        raise ValueError("3MF archive lacked 3D/3dmodel.model with a meter or millimeter unit")
    return dst.getvalue()


def normalize_step_mm(text: str) -> str:
    """Change Forma's STEP SI_UNIT from meters to millimeters."""
    if "SI_UNIT(.MILLI.,.METRE.)" in text:
        return text
    if "SI_UNIT($,.METRE.)" not in text:
        raise ValueError("STEP file lacked SI_UNIT($,.METRE.)")
    return text.replace("SI_UNIT($,.METRE.)", "SI_UNIT(.MILLI.,.METRE.)", 1)


def normalize_glb_mm(data: bytes) -> bytes:
    """Scale root glTF scene nodes by 0.001 so millimeter vertices conform to glTF 2.0 meters."""
    if len(data) < 20 or data[:4] != _GLB_MAGIC:
        raise ValueError("not a valid GLB binary container")
    version, total_len = struct.unpack_from("<II", data, 4)
    if version != 2 or total_len > len(data):
        raise ValueError("unsupported or truncated GLB v2 header")
    json_len, json_type = struct.unpack_from("<II", data, 12)
    if json_type != _CHUNK_JSON or 20 + json_len > len(data):
        raise ValueError("GLB missing valid JSON chunk")
    doc = json.loads(data[20:20 + json_len].decode("utf-8"))
    rest = data[20 + json_len:total_len]

    nodes = doc.get("nodes") or []
    scenes = doc.get("scenes") or []
    roots = scenes[doc.get("scene", 0)].get("nodes", []) if scenes else range(len(nodes))
    for idx in roots:
        if 0 <= idx < len(nodes) and "matrix" not in nodes[idx]:
            s = nodes[idx].get("scale", [1.0, 1.0, 1.0])
            nodes[idx]["scale"] = [round(v * 0.001, 9) for v in s]

    raw = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    pad = (-len(raw)) % 4
    padded = raw + (b" " * pad)
    new_total = 12 + 8 + len(padded) + len(rest)
    return struct.pack("<4sIIII", _GLB_MAGIC, 2, new_total, len(padded), _CHUNK_JSON) + padded + rest


def normalize_svg_mm(text: str) -> str:
    """Relabel Forma's orthographic blueprint dimension and volume readouts from m to mm."""
    text = _SVG_DIM.sub(lambda m: f">{float(m[1]):.2f} mm</text>", text)
    text = _SVG_SIZE.sub(r"\1 mm</text>", text)
    text = _SVG_VOL.sub(r"\1 mm^3", text)
    return text
