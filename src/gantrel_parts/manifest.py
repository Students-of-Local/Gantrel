"""Versioned components.json manifest seam shared by CLI, Gantrel Studio, and MCP.

Owns workspace containment, O_NOFOLLOW symlink-safe manifest reads/writes, canonical catalog
hydration, strict entry validation, memoized GLB checks, and staging CRUD.

Orientation contract (`schema_version = 1`, `rotation_order = "Rz_then_Rx180"`):
  1. Model mesh is glTF Y-up in metres, grounded at y=0, centered in X/Z -> scaled by 1000 to mm.
  2. Upright (`flip_x = False`): rotated +90 deg around X (Y-up -> +Z up).
  3. Underside (`flip_x = True`): rotated -90 deg around X (Y-up -> -Z down, i.e. Rx(180) from Z-up).
  4. Yaw `rotation_z_deg` is applied around world +Z AFTER the X flip (`R_z(rz) @ R_x(180)`), then
     translated to `position_mm`.
"""

from __future__ import annotations

import errno
import json
import math
import os
import re
import stat
from pathlib import Path
from typing import Any

from . import catalog, pin

SCHEMA_VERSION = 1
ROTATION_ORDER = "Rz_then_Rx180"
MAX_COORD_MM = 10000.0
MAX_PLACED = 128
LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
STUDIO_TIERS = ("engine", "collision")


# ---------------------------------------------------------------- containment & O_NOFOLLOW IO


def checked_job_dir(job: str | Path, *, workspace_root: Path | None = None) -> Path:
    """Ensure `job` sits inside `workspace_root` (default cwd) with no `..` or symlinks."""
    raw = Path(job)
    if any(part == ".." for part in raw.parts):
        raise catalog.Refused(f"job path {job!r} must not contain '..'")
    root = (workspace_root.resolve() if workspace_root is not None else Path.cwd().resolve())

    if not raw.is_absolute():
        rel = raw
    else:
        # Handle OS-level root aliases (e.g. macOS /var -> /private/var) without trusting stale $PWD.
        try:
            rel = raw.relative_to(root)
        except ValueError:
            rel = None
            raw_parts = raw.parts
            for i in range(1, len(raw_parts) + 1):
                prefix = Path(*raw_parts[:i])
                try:
                    if prefix.resolve() == root:
                        rel = Path(*raw_parts[i:])
                        break
                except OSError:
                    break
            if rel is None:
                raise catalog.Refused(f"job path {job!r} must be inside {root}") from None

    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink():
            raise catalog.Refused(f"job path {job!r} passes through a symlink ({cur.name})")
    if not cur.resolve().is_relative_to(root):
        raise catalog.Refused(f"job path {job!r} escapes {root}")
    if cur.exists() and not cur.is_dir():
        raise catalog.Refused(f"job path {job!r} is not a directory")
    return cur


def _read_manifest_raw(job_dir: Path) -> dict[str, Any] | None:
    """Open `job_dir` and `components.json` with O_NOFOLLOW (race-safe) and parse JSON."""
    if job_dir.is_symlink():
        raise catalog.Refused(f"refused symlink job directory {job_dir}")
    if not job_dir.exists():
        return None
    if not job_dir.is_dir():
        raise catalog.Refused(f"job path {job_dir} is not a directory")

    manifest_path = job_dir / "components.json"
    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    file_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    dir_fd = -1
    file_fd = -1
    try:
        try:
            dir_fd = os.open(job_dir, dir_flags)
        except OSError as exc:
            if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                raise catalog.Refused(f"refused symlink or non-directory {job_dir}") from None
            if exc.errno == errno.ENOENT:
                return None
            raise catalog.PartsError(f"could not open {job_dir}: {exc}") from None
        try:
            file_fd = os.open("components.json", file_flags, dir_fd=dir_fd)
        except OSError as exc:
            if exc.errno == errno.ENOENT:
                return None
            if exc.errno == errno.ELOOP:
                raise catalog.Refused(f"refused symlink {manifest_path}") from None
            raise catalog.PartsError(f"could not open {manifest_path}: {exc}") from None
        st = os.fstat(file_fd)
        if not stat.S_ISREG(st.st_mode):
            raise catalog.Refused(f"{manifest_path} is not a regular file")
        with os.fdopen(file_fd, "rb") as fh:
            file_fd = -1
            raw = fh.read()
    finally:
        if file_fd >= 0:
            os.close(file_fd)
        if dir_fd >= 0:
            os.close(dir_fd)

    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise catalog.PartsError(f"could not parse {manifest_path}: {exc}") from None
    if not isinstance(data, dict):
        raise catalog.PartsError(f"{manifest_path} must contain a JSON object")
    return data


def _write_placed(job_dir: Path, items: list[dict[str, Any]]) -> Path:
    if job_dir.is_symlink():
        raise catalog.Refused(f"refused symlink job directory {job_dir}")
    manifest = job_dir / "components.json"
    if manifest.is_symlink():
        raise catalog.Refused(f"refused symlink {manifest}")
    payload = {
        "schema_version": SCHEMA_VERSION,
        "rotation_order": ROTATION_ORDER,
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


# ---------------------------------------------------------------- entry validation & hydration


def _strict_vec3(raw: Any, *, positive_only: bool = False) -> list[float] | None:
    if not isinstance(raw, list) or len(raw) != 3:
        return None
    out: list[float] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        v = float(item)
        if not math.isfinite(v) or abs(v) > MAX_COORD_MM or (positive_only and v <= 0):
            return None
        out.append(round(v, 3))
    return out


def _strict_num(raw: Any) -> float | None:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    v = float(raw)
    if not math.isfinite(v) or abs(v) > MAX_COORD_MM:
        return None
    return round(v, 3)


def sanitize_auto_label(raw: str, fallback: str) -> str:
    """Turn a KiCad reference or catalog package into a safe LABEL_RE label without aborting."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).lstrip("._-")[:64].rstrip("_")
    if cleaned and LABEL_RE.fullmatch(cleaned):
        return cleaned
    return fallback


def build_entry(
    row: dict[str, Any],
    *,
    x_mm: float,
    y_mm: float,
    z_mm: float,
    rz_deg: float,
    flip_x: bool,
    label: str | None,
    tier: str,
    auto_label: bool = False,
    fallback_label: str = "part",
) -> dict[str, Any]:
    if tier not in STUDIO_TIERS:
        raise catalog.Refused("Studio overlay tier must be 'engine' or 'collision' (plain glTF 2.0)")
    for name, val in (("x_mm", x_mm), ("y_mm", y_mm), ("z_mm", z_mm), ("rz_deg", rz_deg)):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or abs(val) > MAX_COORD_MM:
            raise catalog.Refused(f"{name} must be finite and within +/-{MAX_COORD_MM:.0f}")
    if not isinstance(flip_x, bool):
        raise catalog.Refused("flip_x must be a boolean")

    if label is not None and not auto_label:
        tag = label.strip()
        if not LABEL_RE.fullmatch(tag):
            raise catalog.Refused(f"invalid component label {label!r}")
    else:
        seed = label or row.get("package") or row["id"][:32]
        tag = sanitize_auto_label(str(seed), fallback_label)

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
        "flip_x": flip_x,
        "size_mm": row.get("size_mm"),
        "cad_zup_mm": dims["cad_zup_mm"],
        "source_file": row.get("source_file") or "",
        "license": row.get("license") or pin.LICENSE,
    }


def resolve_manifest(
    job_dir: Path,
    *,
    cache: Path | None = None,
    rows_by_id: dict[str, dict[str, Any]] | None = None,
    catalog_error: str | None = None,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    """Read `<job>/components.json` safely, hydrate from the verified catalog, and check cached GLBs."""
    try:
        if workspace_root is not None:
            job_dir = checked_job_dir(job_dir, workspace_root=workspace_root)
        data = _read_manifest_raw(job_dir)
    except catalog.Refused as exc:
        return {
            "exists": False,
            "refused": True,
            "error": str(exc),
            "schema_version": SCHEMA_VERSION,
            "rotation_order": ROTATION_ORDER,
            "attribution": None,
            "truncated_count": 0,
            "components": [],
            "glb_paths": {},
            "watched_glbs": [],
        }
    except catalog.PartsError as exc:
        return {
            "exists": False,
            "refused": False,
            "error": str(exc),
            "schema_version": SCHEMA_VERSION,
            "rotation_order": ROTATION_ORDER,
            "attribution": None,
            "truncated_count": 0,
            "components": [],
            "glb_paths": {},
            "watched_glbs": [],
        }
    if data is None:
        return {
            "exists": False,
            "refused": False,
            "error": None,
            "schema_version": SCHEMA_VERSION,
            "rotation_order": ROTATION_ORDER,
            "attribution": None,
            "truncated_count": 0,
            "components": [],
            "glb_paths": {},
            "watched_glbs": [],
        }

    sv = data.get("schema_version", SCHEMA_VERSION)
    rot_order = data.get("rotation_order", ROTATION_ORDER)
    if isinstance(sv, bool) or sv != SCHEMA_VERSION:
        return {
            "exists": True,
            "refused": True,
            "error": f"unsupported components.json schema_version {sv!r} (expected {SCHEMA_VERSION})",
            "schema_version": sv,
            "rotation_order": rot_order,
            "attribution": None,
            "truncated_count": 0,
            "components": [],
            "glb_paths": {},
            "watched_glbs": [],
        }
    if rot_order != ROTATION_ORDER:
        return {
            "exists": True,
            "refused": True,
            "error": f"unsupported components.json rotation_order {rot_order!r} (expected {ROTATION_ORDER!r})",
            "schema_version": sv,
            "rotation_order": rot_order,
            "attribution": None,
            "truncated_count": 0,
            "components": [],
            "glb_paths": {},
            "watched_glbs": [],
        }

    root = cache or catalog.data_dir()
    cat_err = catalog_error
    if rows_by_id is None and cat_err is None:
        try:
            rows_by_id = {r["id"]: r for r in catalog.load_catalog(root)}
        except catalog.PartsError as exc:
            rows_by_id = {}
            cat_err = str(exc)
    rows_by_id = rows_by_id or {}

    raw_items = data.get("components")
    if not isinstance(raw_items, list):
        raw_items = []
    truncated_count = max(0, len(raw_items) - MAX_PLACED)

    resolved: list[dict[str, Any]] = []
    glb_paths: dict[tuple[str, str], Path] = {}
    watched_glbs: list[Path] = []
    watched_seen: set[Path] = set()
    verify_memo: dict[tuple[str, str], tuple[str, str | None, Path | None, int | None]] = {}

    for item in raw_items[:MAX_PLACED]:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("id") or "")
        tier = str(item.get("tier") or "engine")

        pos_raw = item.get("position_mm")
        pos = [0.0, 0.0, 0.0] if pos_raw is None else _strict_vec3(pos_raw)
        rz_raw = item.get("rotation_z_deg")
        rz = 0.0 if rz_raw is None else _strict_num(rz_raw)
        flip_raw = item.get("flip_x", False)
        entry_err: str | None = None
        if pos is None:
            entry_err = "invalid position_mm"
            pos = [0.0, 0.0, 0.0]
        elif rz is None:
            entry_err = "invalid rotation_z_deg"
            rz = 0.0
        elif not isinstance(flip_raw, bool):
            entry_err = "flip_x must be boolean"
            flip_raw = False

        row = rows_by_id.get(pid)
        # Always hydrate canonical metadata from the verified catalog when available.
        if row is not None:
            dims = catalog.axis_dims(row)
            title = row.get("title") or ""
            kind = row.get("kind") or ""
            package = row.get("package") or ""
            size_mm = _strict_vec3(row.get("size_mm"), positive_only=True)
            cad_zup = dims["cad_zup_mm"]
            lic = row.get("license") or pin.LICENSE
        else:
            title = str(item.get("title") or "")
            kind = str(item.get("kind") or "")
            package = str(item.get("package") or "")
            size_mm = _strict_vec3(item.get("size_mm"), positive_only=True)
            cad_zup = _strict_vec3(item.get("cad_zup_mm"), positive_only=True)
            lic = str(item.get("license") or pin.LICENSE)

        status = "not_fetched"
        status_error: str | None = None
        glb_mtime_ns: int | None = None

        if entry_err is not None:
            status, status_error = "invalid_entry", entry_err
        elif tier not in STUDIO_TIERS:
            status = "disallowed_tier"
            status_error = f"tier {tier!r} is not plain glTF 2.0 (use engine or collision)"
        elif cat_err is not None:
            status, status_error = "catalog_error", cat_err
        elif row is None:
            status, status_error = "unknown_part", "part id not in verified catalog"
        else:
            memo_key = (tier, pid)
            if memo_key not in verify_memo:
                try:
                    expected_path = catalog.cached_glb_path(row, tier, root)
                except catalog.PartsError as exc:
                    verify_memo[memo_key] = ("invalid_glb", str(exc), None, None)
                else:
                    if expected_path not in watched_seen:
                        watched_seen.add(expected_path)
                        watched_glbs.append(expected_path)
                    chk = catalog.verify_cached_glb(row, tier, root)
                    if chk is None:
                        verify_memo[memo_key] = ("not_fetched", None, None, None)
                    elif chk["valid"]:
                        glb = Path(chk["path"])
                        try:
                            mtime_ns = glb.stat().st_mtime_ns
                            verify_memo[memo_key] = ("cached", None, glb, mtime_ns)
                        except OSError:
                            verify_memo[memo_key] = ("not_fetched", None, None, None)
                    else:
                        verify_memo[memo_key] = ("invalid_glb", chk.get("error"), None, None)
            status, status_error, glb, glb_mtime_ns = verify_memo[memo_key]
            if status == "cached" and glb is not None:
                glb_paths[memo_key] = glb

        resolved.append({
            "label": str(item.get("label") or pid[:24]),
            "id": pid,
            "title": title,
            "kind": kind,
            "package": package,
            "tier": tier,
            "position_mm": pos,
            "rotation_z_deg": rz,
            "flip_x": flip_raw,
            "size_mm": size_mm,
            "cad_zup_mm": cad_zup,
            "cached": status == "cached",
            "status": status,
            "status_error": status_error,
            "glb_mtime_ns": glb_mtime_ns,
            "license": lic,
        })

    attribution = data.get("attribution")
    return {
        "exists": True,
        "refused": False,
        "error": cat_err,
        "schema_version": data.get("schema_version", SCHEMA_VERSION),
        "rotation_order": data.get("rotation_order", ROTATION_ORDER),
        "attribution": attribution if isinstance(attribution, str) else pin.ATTRIBUTION,
        "truncated_count": truncated_count,
        "components": resolved,
        "glb_paths": glb_paths,
        "watched_glbs": watched_glbs,
    }


# ---------------------------------------------------------------- staging CRUD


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
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    """Stage one catalog component in `<job>/components.json` for Gantrel Studio 3D inspection."""
    root = cache or catalog.data_dir()
    row = catalog.find_by_id(part_id, root)
    job_dir = checked_job_dir(job, workspace_root=workspace_root)
    existing = _read_manifest_raw(job_dir)
    items = [c for c in (existing.get("components") if existing and isinstance(existing.get("components"), list) else []) if isinstance(c, dict)]
    entry = build_entry(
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


def stage_batch(
    job: str | Path,
    entries: list[dict[str, Any]],
    *,
    append: bool = False,
    workspace_root: Path | None = None,
) -> tuple[Path, list[dict[str, Any]]]:
    """Atomically write a batch of validated entries into `<job>/components.json`."""
    job_dir = checked_job_dir(job, workspace_root=workspace_root)
    existing_raw = _read_manifest_raw(job_dir)
    items = (
        [c for c in (existing_raw.get("components") if existing_raw and isinstance(existing_raw.get("components"), list) else []) if isinstance(c, dict)]
        if append
        else []
    )
    for entry in entries:
        items = [c for c in items if c.get("label") != entry["label"]]
        if len(items) >= MAX_PLACED:
            raise catalog.Refused(f"at most {MAX_PLACED} placed components per job")
        items.append(entry)
    return _write_placed(job_dir, items), items


def unplace_part(
    job: str | Path,
    target: str | None = None,
    *,
    remove_all: bool = False,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    if remove_all and target:
        raise catalog.Refused("pass either a component label/id or --all, not both")
    if not remove_all and not target:
        raise catalog.Refused("pass a component label/id or --all to unplace")
    job_dir = checked_job_dir(job, workspace_root=workspace_root)
    existing = _read_manifest_raw(job_dir)
    if existing is None:
        if remove_all:
            return {"ok": True, "manifest": str(job_dir / "components.json"), "removed": 0, "count": 0}
        raise catalog.PartsError(f"no placed component matching {target!r} in {job_dir / 'components.json'}")
    items = [c for c in (existing.get("components") if isinstance(existing.get("components"), list) else []) if isinstance(c, dict)]
    if remove_all:
        manifest = _write_placed(job_dir, [])
        return {"ok": True, "manifest": str(manifest), "removed": len(items), "count": 0}
    kept = [c for c in items if c.get("label") != target and c.get("id") != target]
    removed = len(items) - len(kept)
    if removed == 0:
        raise catalog.PartsError(f"no placed component matching {target!r} in {job_dir / 'components.json'}")
    manifest = _write_placed(job_dir, kept)
    return {"ok": True, "manifest": str(manifest), "removed": removed, "count": len(kept)}


def list_placed(
    job: str | Path,
    *,
    cache: Path | None = None,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    job_dir = checked_job_dir(job, workspace_root=workspace_root)
    res = resolve_manifest(job_dir, cache=cache)
    if res["refused"]:
        raise catalog.Refused(res["error"])
    if res["error"] and not res["exists"]:
        raise catalog.PartsError(res["error"])
    return {
        "ok": res["error"] is None,
        "error": res["error"],
        "job": str(job_dir),
        "schema_version": res["schema_version"],
        "rotation_order": res["rotation_order"],
        "count": len(res["components"]),
        "truncated_count": res["truncated_count"],
        "components": res["components"],
    }
