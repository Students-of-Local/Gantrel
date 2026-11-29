"""Pinned KiCad 3D parts catalog: verified cache, GLB checks, search, and DFM cutout math.

Pure Python standard library. No CC-BY-SA-4.0 assets are shipped in the repo; `fetch_catalog` and
`fetch_part` require explicit confirmation (`yes=True`), validate every path, redirect, byte count,
and GLB binary header against the pinned revision, and write a local `LICENSES.md` attribution.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import re
import struct
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import pin

NET_TIMEOUT = 60
GLB_MAGIC = b"glTF"
GLB_JSON_CHUNK = b"JSON"
GLB_BIN_CHUNK = b"BIN\x00"
GLB_VERSION = 2
MAX_LIMIT = 100

# Per-side clearance (mm) aligned with Gantrel's dfm-accommodation and parametric-cad-dfm rules.
CLEARANCE_MM: dict[str, dict[str, float]] = {
    "fdm": {"snug": 0.15, "clearance": 0.30, "loose": 0.50},
    "sla": {"snug": 0.08, "clearance": 0.15, "loose": 0.30},
    "cnc": {"snug": 0.05, "clearance": 0.10, "loose": 0.25},
}
MIN_CUSTOM_CLEARANCE_MM = 0.05
MAX_CUSTOM_CLEARANCE_MM = 5.0
AXES_NOTE = (
    "glTF Y-up in metres (grounded at y=0, centred in X/Z, connector opening forward); "
    "in Z-up CAD (SolidCraft/Studio): X=width_x_mm, Y=depth_z_mm, Z=height_y_mm"
)
PART_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]{1,127}$")
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
PANEL_KINDS = frozenset({"connector", "switch", "display"})
PANEL_CUTOUT_NOTE = (
    "Outer 3D bounding-box X x Y projection (includes PCB pins or mounting ears if present); "
    "verify connector shell aperture and cable overmold clearance against the datasheet."
)


class PartsError(Exception):
    """Operational error (missing cache, network failure, corrupt catalog)."""


class Refused(PartsError):
    """Safety or validation refusal (CLI exit code 2)."""


# ---------------------------------------------------------------- paths & network safety


def data_dir() -> Path:
    env = os.environ.get("GANTREL_PARTS_HOME")
    if env:
        return Path(env) / pin.REVISION
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "gantrel" / "kicad-3d" / pin.REVISION


def base_url() -> str:
    raw = os.environ.get("GANTREL_PARTS_BASE_URL", pin.BASE_URL).strip().rstrip("/")
    parsed = urllib.parse.urlsplit(raw)
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and host == "huggingface.co":
        return raw
    if parsed.scheme == "http" and host in LOOPBACK_HOSTS:
        return raw
    raise Refused(
        f"refused GANTREL_PARTS_BASE_URL {raw!r}: use https://huggingface.co or a loopback http://127.0.0.1 stub"
    )


def reject_symlink_chain(root: Path, rel: Path) -> Path:
    """Resolve `root / rel`, refusing any symlink anywhere inside `root` or escape outside `root`."""
    env = os.environ.get("GANTREL_PARTS_HOME")
    if root.is_symlink() or (env and Path(env).is_symlink()):
        raise Refused(f"cache directory {root} must not be a symlink")
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise Refused(f"refused symlink inside cache: {cur}")
    if not cur.resolve().is_relative_to(root.resolve()):
        raise Refused(f"path escapes cache directory: {rel}")
    return cur


def validate_rel_path(rel: str, tier: str) -> Path:
    if tier not in pin.TIER_PREFIX:
        raise Refused(f"tier must be one of {', '.join(pin.TIERS)}, got {tier!r}")
    if not isinstance(rel, str) or not rel or "\\" in rel or "\x00" in rel or rel.startswith("/"):
        raise Refused(f"invalid dataset file path: {rel!r}")
    parts = rel.split("/")
    if len(parts) < 2 or any(seg in ("", ".", "..") for seg in parts):
        raise Refused(f"unsafe dataset file path: {rel!r}")
    if parts[0] != pin.TIER_PREFIX[tier] or not parts[-1].endswith(".glb"):
        raise Refused(f"unexpected {tier} path {rel!r} (expected {pin.TIER_PREFIX[tier]}/.../*.glb)")
    return Path(*parts)


def atomic_write_bytes(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", dir=dest.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Block scheme downgrades (https -> http/file) and off-loopback redirects from test stubs."""

    def __init__(self, *, loopback_only: bool):
        self.loopback_only = loopback_only

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        parsed = urllib.parse.urlsplit(target)
        host = (parsed.hostname or "").lower()
        if self.loopback_only:
            if parsed.scheme != "http" or host not in LOOPBACK_HOSTS:
                raise Refused(f"refused non-loopback redirect to {target!r}")
        elif parsed.scheme != "https" or not host:
            raise Refused(f"refused non-HTTPS redirect to {target!r}")
        return super().redirect_request(req, fp, code, msg, headers, target)


def _download_capped(url: str, max_bytes: int) -> tuple[bytes, str]:
    parsed = urllib.parse.urlsplit(url)
    loopback_only = parsed.scheme == "http" and (parsed.hostname or "").lower() in LOOPBACK_HOSTS
    opener = urllib.request.OpenerDirector()
    for handler in (
        urllib.request.HTTPHandler(),
        urllib.request.HTTPSHandler(),
        urllib.request.HTTPDefaultErrorHandler(),
        _SafeRedirectHandler(loopback_only=loopback_only),
        urllib.request.HTTPErrorProcessor(),
    ):
        opener.add_handler(handler)

    buf = bytearray()
    h = hashlib.sha256()
    with opener.open(url, timeout=NET_TIMEOUT) as resp:
        while True:
            chunk = resp.read(1 << 16)
            if not chunk:
                break
            if len(buf) + len(chunk) > max_bytes:
                raise Refused(f"download from {url} exceeded {max_bytes} byte safety limit")
            buf.extend(chunk)
            h.update(chunk)
    return bytes(buf), h.hexdigest()


# ---------------------------------------------------------------- GLB binary verification


def inspect_glb(path: Path) -> dict[str, Any]:
    """Validate a glTF 2.0 binary (.glb) file and extract its POSITION bounding box in mm."""
    try:
        st = path.stat()
        if st.st_size > pin.MAX_GLB_BYTES:
            raise Refused(f"{path.name} exceeds {pin.MAX_GLB_BYTES} byte GLB safety limit")
        raw = path.read_bytes()
    except OSError as exc:
        raise PartsError(f"could not read GLB {path}: {exc}") from None
    return inspect_glb_bytes(raw, label=path.name)


def _expect_list(val: Any, name: str, label: str) -> list[Any]:
    if val is None:
        return []
    if not isinstance(val, list):
        raise Refused(f"{label} field {name!r} must be a list")
    return val


def _finite_vec3(val: Any, name: str, label: str) -> list[float]:
    if not isinstance(val, list) or len(val) != 3:
        raise Refused(f"{label} accessor {name!r} must be a 3-number list")
    out: list[float] = []
    for item in val:
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(float(item)):
            raise Refused(f"{label} accessor {name!r} contains non-numeric bound {item!r}")
        out.append(float(item))
    return out


def inspect_glb_bytes(data: bytes, label: str = "model.glb") -> dict[str, Any]:
    if len(data) < 20:
        raise Refused(f"{label} is too short ({len(data)} bytes) to be a valid GLB")
    magic, version, total_len = struct.unpack_from("<4sII", data, 0)
    if magic != GLB_MAGIC:
        raise Refused(f"{label} is not a GLB file (magic {magic!r})")
    if version != GLB_VERSION:
        raise Refused(f"{label} uses unsupported glTF version {version}")
    if total_len != len(data):
        raise Refused(f"{label} header length {total_len} does not match file size {len(data)}")
    chunk_len, chunk_type = struct.unpack_from("<I4s", data, 12)
    if chunk_type != GLB_JSON_CHUNK or chunk_len % 4 != 0 or 20 + chunk_len > len(data):
        raise Refused(f"{label} has a malformed JSON chunk")
    try:
        doc = json.loads(data[20 : 20 + chunk_len].decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise Refused(f"{label} JSON chunk is invalid: {exc}") from None
    if not isinstance(doc, dict):
        raise Refused(f"{label} JSON root must be an object")

    bin_len = 0
    bin_off = 20 + chunk_len
    if bin_off < len(data):
        if bin_off + 8 > len(data):
            raise Refused(f"{label} has a truncated BIN chunk header")
        b_len, b_type = struct.unpack_from("<I4s", data, bin_off)
        if b_type != GLB_BIN_CHUNK or bin_off + 8 + b_len != len(data):
            raise Refused(f"{label} has a malformed or truncated BIN chunk")
        bin_len = b_len

    asset = doc.get("asset")
    if asset is not None and not isinstance(asset, dict):
        raise Refused(f"{label} field 'asset' must be an object")
    ext_used = _expect_list(doc.get("extensionsUsed"), "extensionsUsed", label)
    ext_req = _expect_list(doc.get("extensionsRequired"), "extensionsRequired", label)
    buffers = _expect_list(doc.get("buffers"), "buffers", label)
    images = _expect_list(doc.get("images"), "images", label)
    for buf in buffers:
        if not isinstance(buf, dict) or "uri" in buf:
            raise Refused(f"{label} contains an external or invalid buffer entry")
        bl = buf.get("byteLength")
        if isinstance(bl, bool) or not isinstance(bl, int) or bl < 0 or bl > bin_len:
            raise Refused(f"{label} buffer byteLength exceeds embedded BIN chunk")
    for img in images:
        if not isinstance(img, dict) or "uri" in img:
            raise Refused(f"{label} contains an external or invalid image entry")

    accessors = _expect_list(doc.get("accessors"), "accessors", label)
    meshes = _expect_list(doc.get("meshes"), "meshes", label)
    nodes = _expect_list(doc.get("nodes"), "nodes", label)

    pos_indices: set[int] = set()
    for mesh in meshes:
        if not isinstance(mesh, dict):
            raise Refused(f"{label} contains a non-object mesh entry")
        for prim in _expect_list(mesh.get("primitives"), "primitives", label):
            if not isinstance(prim, dict):
                raise Refused(f"{label} contains a non-object primitive entry")
            attrs = prim.get("attributes")
            if attrs is not None and not isinstance(attrs, dict):
                raise Refused(f"{label} primitive attributes must be an object")
            if isinstance(attrs, dict) and "POSITION" in attrs:
                idx = attrs["POSITION"]
                if isinstance(idx, bool) or not isinstance(idx, int) or not (0 <= idx < len(accessors)):
                    raise Refused(f"{label} has an out-of-range POSITION accessor index")
                pos_indices.add(idx)

    # Omit mesh-local bbox_mm when quantized or node-transformed so wrong bounds are never reported.
    has_node_transform = False
    kicad3d = None
    for node in nodes:
        if not isinstance(node, dict):
            raise Refused(f"{label} contains a non-object node entry")
        if any(k in node for k in ("matrix", "translation", "rotation", "scale")):
            has_node_transform = True
        if kicad3d is None and isinstance(node.get("extras"), dict):
            extra = node["extras"].get("kicad3d")
            if isinstance(extra, dict):
                kicad3d = extra

    bbox_mm = None
    if pos_indices and not has_node_transform and "KHR_mesh_quantization" not in ext_used:
        mins: list[list[float]] = []
        maxs: list[list[float]] = []
        for idx in sorted(pos_indices):
            acc = accessors[idx]
            if not isinstance(acc, dict):
                raise Refused(f"{label} accessor {idx} must be an object")
            if acc.get("type") == "VEC3" and "min" in acc and "max" in acc:
                mins.append(_finite_vec3(acc["min"], "min", label))
                maxs.append(_finite_vec3(acc["max"], "max", label))
        if mins:
            lo = [min(p[i] for p in mins) for i in range(3)]
            hi = [max(p[i] for p in maxs) for i in range(3)]
            bbox_mm = [round((hi[i] - lo[i]) * 1000.0, 3) for i in range(3)]

    return {
        "bytes": len(data),
        "gltf_version": asset.get("version") if isinstance(asset, dict) else None,
        "extensions_used": ext_used,
        "extensions_required": ext_req,
        "bbox_mm": bbox_mm,
        "kicad3d": kicad3d,
    }


# ---------------------------------------------------------------- cache, fetch & lookup


def _license_notice() -> bytes:
    return (
        "# KiCad 3D Electronics GLB Cache Attribution\n\n"
        f"{pin.ATTRIBUTION}\n\n"
        f"License: {pin.LICENSE} ({pin.LICENSE_URL})\n"
        f"Dataset revision: {pin.REVISION}\n"
        f"Upstream KiCad commit: {pin.KICAD_UPSTREAM_COMMIT}\n"
    ).encode("utf-8")


def metadata_path(cache: Path | None = None) -> Path:
    return reject_symlink_chain(cache or data_dir(), Path(pin.METADATA_FILE))


def cached_glb_path(row: dict[str, Any], tier: str = "engine", cache: Path | None = None) -> Path:
    rel = validate_rel_path((row.get("files") or {}).get(tier, ""), tier)
    return reject_symlink_chain(cache or data_dir(), rel)


def load_catalog(cache: Path | None = None, *, verify: bool = True) -> list[dict[str, Any]]:
    meta = metadata_path(cache)
    if not meta.is_file():
        raise PartsError(
            f"KiCad 3D catalog not fetched yet ({meta} missing). Run: gantrel-parts fetch --yes"
        )
    try:
        raw = meta.read_bytes()
    except OSError as exc:
        raise PartsError(f"could not read catalog {meta}: {exc}") from None
    if verify:
        got_sha = hashlib.sha256(raw).hexdigest()
        if len(raw) != pin.METADATA_BYTES or got_sha != pin.METADATA_SHA256:
            raise Refused(
                f"{meta} does not match pinned {pin.REVISION[:12]} "
                f"(SHA256 {got_sha}, expected {pin.METADATA_SHA256}); run: gantrel-parts fetch --yes"
            )
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PartsError(f"could not decode catalog {meta}: {exc}") from None
    rows: list[dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError as exc:
            raise PartsError(f"corrupt catalog at line {lineno}: {exc}") from None
        if isinstance(row, dict) and isinstance(row.get("id"), str):
            rows.append(row)
    return rows


def verify_cached_glb(row: dict[str, Any], tier: str, cache: Path) -> dict[str, Any] | None:
    """Verify a cached GLB against row[f'{tier}_bytes'] and glTF 2.0 header rules; None if not cached."""
    if not (row.get("files") or {}).get(tier):
        return None
    p = cached_glb_path(row, tier, cache)
    if not p.is_file():
        return None
    expected = int(row.get(f"{tier}_bytes") or 0)
    try:
        st = p.stat()
    except OSError as exc:
        return {"path": str(p), "valid": False, "error": str(exc)}
    if expected <= 0 or expected > pin.MAX_GLB_BYTES or st.st_size != expected:
        return {
            "path": str(p),
            "valid": False,
            "error": f"cached size {st.st_size} bytes does not match expected {expected} bytes",
        }
    try:
        info = inspect_glb(p)
    except PartsError as exc:
        return {"path": str(p), "valid": False, "error": str(exc)}
    return {"path": str(p), "valid": True, "glb": info}


def find_by_id(part_id: str, cache: Path | None = None) -> dict[str, Any]:
    if not PART_ID_RE.fullmatch(part_id):
        raise Refused(f"invalid part id {part_id!r}")
    for row in load_catalog(cache):
        if row["id"] == part_id:
            return row
    raise PartsError(f"part id not found in catalog: {part_id}")


def doctor(cache: Path | None = None) -> dict[str, Any]:
    root = cache or data_dir()
    meta = reject_symlink_chain(root, Path(pin.METADATA_FILE))
    cached = meta.is_file()
    sha = None
    if cached:
        try:
            raw = meta.read_bytes()
        except OSError as exc:
            raise PartsError(f"could not read catalog {meta}: {exc}") from None
        sha = hashlib.sha256(raw).hexdigest()
    verified = cached and sha == pin.METADATA_SHA256
    rows: list[dict[str, Any]] = []
    if cached:
        try:
            rows = load_catalog(root, verify=False)
        except PartsError:
            rows = []

    expected_by_rel: dict[str, tuple[dict[str, Any], str]] = {}
    for row in rows:
        files = row.get("files") or {}
        for tier in pin.TIERS:
            rel = files.get(tier)
            if isinstance(rel, str) and rel:
                expected_by_rel[rel] = (row, tier)

    tier_counts: dict[str, int] = {t: 0 for t in pin.TIERS}
    tier_bytes: dict[str, int] = {t: 0 for t in pin.TIERS}
    invalid_glbs: list[dict[str, str]] = []
    if cached:
        for tier, prefix in pin.TIER_PREFIX.items():
            tdir = root / prefix
            if tdir.is_dir() and not tdir.is_symlink():
                for glb in tdir.rglob("*.glb"):
                    if not glb.is_file() or glb.is_symlink():
                        continue
                    rel_str = glb.relative_to(root).as_posix()
                    entry = expected_by_rel.get(rel_str)
                    if entry is None:
                        invalid_glbs.append({"path": str(glb), "error": "unlisted GLB not in pinned catalog"})
                        continue
                    chk = verify_cached_glb(entry[0], entry[1], root)
                    if chk and chk["valid"]:
                        tier_counts[tier] += 1
                        tier_bytes[tier] += chk["glb"]["bytes"]
                    else:
                        invalid_glbs.append({"path": str(glb), "error": (chk or {}).get("error", "invalid GLB")})

    out: dict[str, Any] = {
        "ok": verified and not invalid_glbs,
        "cached": cached,
        "verified": verified,
        "dataset": pin.DATASET,
        "revision": pin.REVISION,
        "license": pin.LICENSE,
        "attribution": pin.ATTRIBUTION,
        "cache_dir": str(root),
        "metadata_path": str(meta),
        "metadata_sha256": sha,
        "pinned_sha256": pin.METADATA_SHA256,
        "part_count": len(rows),
        "cached_glbs": tier_counts,
        "cached_bytes": sum(tier_bytes.values()),
        "invalid_glbs": invalid_glbs,
    }
    if not verified:
        out["fetch"] = {
            "command": "gantrel-parts fetch --yes",
            "url": f"{pin.BASE_URL}/{pin.METADATA_FILE}",
            "sha256": pin.METADATA_SHA256,
            "bytes": pin.METADATA_BYTES,
        }
    return out


def fetch_catalog(*, yes: bool, cache: Path | None = None) -> dict[str, Any]:
    url = f"{base_url()}/{pin.METADATA_FILE}"
    if not yes:
        raise Refused(
            f"nothing downloaded: pass --yes to fetch {pin.METADATA_FILE} "
            f"({pin.METADATA_BYTES} bytes, SHA256 {pin.METADATA_SHA256}) from {url}"
        )
    root = cache or data_dir()
    dest = reject_symlink_chain(root, Path(pin.METADATA_FILE))
    licenses_dest = reject_symlink_chain(root, Path("LICENSES.md"))

    try:
        raw, got_sha = _download_capped(url, pin.METADATA_BYTES + 1)
    except (OSError, http.client.HTTPException) as exc:
        raise PartsError(f"failed to fetch {url}: {exc}") from None

    if got_sha != pin.METADATA_SHA256:
        raise Refused(
            f"{pin.METADATA_FILE} SHA256 {got_sha} does not match pinned {pin.METADATA_SHA256}; nothing written"
        )
    if len(raw) != pin.METADATA_BYTES:
        raise Refused(
            f"{pin.METADATA_FILE} size {len(raw)} bytes does not match pinned {pin.METADATA_BYTES}"
        )

    parsed = 0
    for ln in raw.decode("utf-8").splitlines():
        if ln.strip():
            obj = json.loads(ln)
            if isinstance(obj, dict) and isinstance(obj.get("id"), str):
                parsed += 1
    if parsed == 0:
        raise Refused(f"{pin.METADATA_FILE} contained no valid part records")

    try:
        root.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(dest, raw)
        atomic_write_bytes(licenses_dest, _license_notice())
    except OSError as exc:
        raise PartsError(f"could not write catalog cache at {root}: {exc}") from None
    return {
        "ok": True,
        "path": str(dest),
        "bytes": len(raw),
        "sha256": got_sha,
        "part_count": parsed,
        "revision": pin.REVISION,
        "license": pin.LICENSE,
        "attribution": pin.ATTRIBUTION,
    }


def fetch_part(
    part_id: str,
    *,
    tier: str = "engine",
    yes: bool,
    cache: Path | None = None,
) -> dict[str, Any]:
    if tier not in pin.TIER_PREFIX:
        raise Refused(f"tier must be one of {', '.join(pin.TIERS)}, got {tier!r}")
    root = cache or data_dir()
    row = find_by_id(part_id, root)
    rel = validate_rel_path((row.get("files") or {}).get(tier, ""), tier)
    url = f"{base_url()}/{urllib.parse.quote(rel.as_posix(), safe='/')}"
    expected_bytes = int(row.get(f"{tier}_bytes") or 0)
    if expected_bytes <= 0 or expected_bytes > pin.MAX_GLB_BYTES:
        raise Refused(f"part {part_id} has invalid expected {tier}_bytes ({expected_bytes})")

    dest = reject_symlink_chain(root, rel)
    licenses_dest = reject_symlink_chain(root, Path("LICENSES.md"))
    if not yes:
        raise Refused(
            f"nothing downloaded: pass --yes to fetch {part_id} ({tier}, {expected_bytes} bytes) from {url}"
        )

    try:
        raw, sha = _download_capped(url, expected_bytes + 1)
    except (OSError, http.client.HTTPException) as exc:
        raise PartsError(f"failed to fetch {url}: {exc}") from None

    if len(raw) != expected_bytes:
        raise Refused(
            f"{part_id} ({tier}) returned {len(raw)} bytes, expected {expected_bytes}; nothing written"
        )
    glb_info = inspect_glb_bytes(raw, label=rel.name)
    try:
        atomic_write_bytes(dest, raw)
        atomic_write_bytes(licenses_dest, _license_notice())
    except OSError as exc:
        raise PartsError(f"could not write GLB cache at {dest}: {exc}") from None
    return {
        "ok": True,
        "id": part_id,
        "tier": tier,
        "path": str(dest),
        "bytes": len(raw),
        "sha256": sha,
        "glb": glb_info,
        "license": row.get("license") or pin.LICENSE,
        "attribution": pin.ATTRIBUTION,
    }


# ---------------------------------------------------------------- search, cutouts & citations


def _valid_size_mm(row: dict[str, Any]) -> tuple[float, float, float] | None:
    sz = row.get("size_mm")
    if not isinstance(sz, list) or len(sz) != 3:
        return None
    vals: list[float] = []
    for item in sz:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        v = float(item)
        if not math.isfinite(v) or v <= 0:
            return None
        vals.append(round(v, 3))
    return (vals[0], vals[1], vals[2])


def axis_dims(row: dict[str, Any]) -> dict[str, Any]:
    valid = _valid_size_mm(row)
    if valid is None:
        return {"width_x_mm": None, "height_y_mm": None, "depth_z_mm": None, "cad_zup_mm": None}
    wx, hy, dz = valid
    return {"width_x_mm": wx, "height_y_mm": hy, "depth_z_mm": dz, "cad_zup_mm": [wx, dz, hy]}


def part_summary(row: dict[str, Any], cache: Path) -> dict[str, Any]:
    cached = []
    for tier in pin.TIERS:
        chk = verify_cached_glb(row, tier, cache)
        if chk and chk["valid"]:
            cached.append(tier)
    return {
        "id": row["id"],
        "title": row.get("title") or "",
        "kind": row.get("kind") or "",
        "category": row.get("category") or "",
        "package": row.get("package") or "",
        "size_mm": row.get("size_mm"),
        **axis_dims(row),
        "source_file": row.get("source_file") or "",
        "triangles": row.get("triangles", 0),
        "web_bytes": row.get("web_bytes", 0),
        "engine_bytes": row.get("engine_bytes", 0),
        "collision_bytes": row.get("collision_bytes", 0),
        "cached_tiers": cached,
        "license": row.get("license") or pin.LICENSE,
    }


def _fmt_mm(val: float) -> str:
    s = f"{val:.3f}"
    return s[:-1] if s.endswith("0") else s


def cutout_spec(
    row: dict[str, Any],
    *,
    process: str = "fdm",
    fit: str = "clearance",
    clearance_mm: float | None = None,
) -> dict[str, Any]:
    """Compute DFM Z-up CAD keepout, optional panel cutout estimate, and ready SolidCraft citation."""
    proc, fit_key = process.lower(), fit.lower()
    if proc not in CLEARANCE_MM:
        raise Refused(f"process must be one of {', '.join(CLEARANCE_MM)}, got {process!r}")
    if fit_key not in CLEARANCE_MM[proc]:
        raise Refused(f"fit must be one of {', '.join(CLEARANCE_MM[proc])}, got {fit!r}")
    if clearance_mm is not None:
        if not math.isfinite(clearance_mm) or not (MIN_CUSTOM_CLEARANCE_MM <= clearance_mm <= MAX_CUSTOM_CLEARANCE_MM):
            raise Refused(
                f"clearance_mm must be between {MIN_CUSTOM_CLEARANCE_MM} and {MAX_CUSTOM_CLEARANCE_MM} mm"
            )
        c = round(float(clearance_mm), 3)
        fit_label = "custom"
    else:
        c = CLEARANCE_MM[proc][fit_key]
        fit_label = fit_key

    valid = _valid_size_mm(row)
    if valid is None:
        raise Refused(f"part {row.get('id')!r} lacks valid positive size_mm dimensions")
    wx, hy, dz = valid
    keepout = [round(wx + 2.0 * c, 3), round(dz + 2.0 * c, 3), round(hy + c, 3)]
    is_panel = (row.get("kind") or "").lower() in PANEL_KINDS
    panel_cutout = [round(wx + 2.0 * c, 3), round(hy + 2.0 * c, 3)] if is_panel else None
    src_file = row.get("source_file") or row["id"]
    if panel_cutout is not None:
        detail = f"cutout {panel_cutout[0]} x {panel_cutout[1]} mm (outer bbox X x Y)"
    else:
        detail = f"keepout {keepout[0]} x {keepout[1]} x {keepout[2]} mm (Z-up CAD)"
    citation = (
        f"{pin.DATASET}@{pin.REVISION[:8]} ({row.get('license') or pin.LICENSE}, KiCad kicad-packages3D): "
        f"{src_file} = {wx} x {hy} x {dz} mm (W x H x D); "
        f"{proc.upper()} {fit_label} +{_fmt_mm(c)} mm/side -> {detail}"
    )
    return {
        "process": proc,
        "fit": fit_label,
        "clearance_per_side_mm": c,
        "panel_cutout_mm": panel_cutout,
        "panel_cutout_note": PANEL_CUTOUT_NOTE if is_panel else None,
        "keepout_cad_zup_mm": keepout,
        "axes_note": AXES_NOTE,
        "citation": citation,
    }


def search_parts(
    query: str = "",
    *,
    kind: str | None = None,
    category: str | None = None,
    package: str | None = None,
    max_x_mm: float | None = None,
    max_y_mm: float | None = None,
    max_z_mm: float | None = None,
    limit: int = 20,
    cache: Path | None = None,
) -> dict[str, Any]:
    if limit < 1 or limit > MAX_LIMIT:
        raise Refused(f"limit must be between 1 and {MAX_LIMIT}, got {limit}")
    for flag, bound in (("max_x_mm", max_x_mm), ("max_y_mm", max_y_mm), ("max_z_mm", max_z_mm)):
        if bound is not None and (not math.isfinite(bound) or bound <= 0):
            raise Refused(f"{flag} must be a positive finite number, got {bound!r}")
    root = cache or data_dir()
    rows = load_catalog(root)
    tokens = [t for t in re.split(r"[\s/_:,-]+", query.strip().lower()) if t]
    qlow = query.strip().lower()
    has_bounds = any(b is not None for b in (max_x_mm, max_y_mm, max_z_mm))

    scored: list[tuple[int, str, dict[str, Any]]] = []
    for row in rows:
        rk = (row.get("kind") or "").lower()
        rc = (row.get("category") or "").lower()
        rp = (row.get("package") or "").lower()
        if kind and rk != kind.lower():
            continue
        if category and category.lower() not in rc:
            continue
        if package and package.lower() not in rp:
            continue
        valid_sz = _valid_size_mm(row)
        if has_bounds:
            if valid_sz is None:
                continue
            if max_x_mm is not None and valid_sz[0] > max_x_mm:
                continue
            if max_y_mm is not None and valid_sz[1] > max_y_mm:
                continue
            if max_z_mm is not None and valid_sz[2] > max_z_mm:
                continue

        score = 0
        if tokens:
            rid = row["id"].lower()
            title = (row.get("title") or "").lower()
            src = (row.get("source_file") or "").lower()
            hay = f"{rid} {title} {rp} {rc} {rk} {src}"
            if not all(tok in hay for tok in tokens):
                continue
            if qlow in (rid, rp):
                score += 100
            if all(tok in rp for tok in tokens):
                score += 40
            if all(tok in title for tok in tokens):
                score += 20
            score += sum(5 for tok in tokens if tok in rc or tok in src)
        scored.append((-score, row["id"], row))

    scored.sort(key=lambda item: (item[0], item[1]))
    results = [part_summary(row, root) for _, _, row in scored[:limit]]
    return {
        "ok": True,
        "query": query,
        "total_matches": len(scored),
        "shown": len(results),
        "axes_note": AXES_NOTE,
        "parts": results,
        "license": pin.LICENSE,
        "attribution": pin.ATTRIBUTION,
    }


def show_part(
    part_id: str,
    *,
    process: str = "fdm",
    fit: str = "clearance",
    clearance_mm: float | None = None,
    cache: Path | None = None,
) -> dict[str, Any]:
    root = cache or data_dir()
    row = find_by_id(part_id, root)
    files = row.get("files") or {}
    cached: dict[str, Any] = {}
    invalid_cached: dict[str, Any] = {}
    for tier in pin.TIERS:
        chk = verify_cached_glb(row, tier, root)
        if chk is None:
            continue
        if chk["valid"]:
            cached[tier] = {"path": chk["path"], "glb": chk["glb"]}
        else:
            invalid_cached[tier] = {"path": chk["path"], "error": chk["error"]}
    return {
        "ok": True,
        "part": part_summary(row, root),
        "cutout": cutout_spec(row, process=process, fit=fit, clearance_mm=clearance_mm),
        "files": files,
        "cached": cached,
        "invalid_cached": invalid_cached,
        "license": row.get("license") or pin.LICENSE,
        "attribution": pin.ATTRIBUTION,
    }
