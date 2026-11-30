"""Lock-protected KiCad 3D component manifest cache, watcher seam, and verified GLB reader for Gantrel Studio."""

from __future__ import annotations

import os
import stat
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

_Sig = tuple[int, int, int, int]  # (S_IFMT, st_ino, st_mtime_ns, st_size)


def _empty(*, exists: bool = False, error: str | None = None) -> dict[str, Any]:
    return {
        "exists": exists,
        "error": error,
        "attribution": None,
        "components": [],
        "glb_paths": {},
        "glb_sigs": {},
        "watched_glbs": [],
    }


def lstat_sig(path: Path) -> _Sig | None:
    try:
        st = os.lstat(path)
        return (stat.S_IFMT(st.st_mode), st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def read_verified_glb(path: Path, expected_sig: _Sig | None = None) -> bytes | None:
    """Read a verified regular GLB with O_NOFOLLOW | O_NONBLOCK | O_BINARY and fstat identity verification."""
    has_nofollow = hasattr(os, "O_NOFOLLOW")
    pre_sig: _Sig | None = None
    if not has_nofollow:
        pre_sig = lstat_sig(path)
        if pre_sig is None or not stat.S_ISREG(pre_sig[0]):
            return None

    flags = (
        os.O_RDONLY
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_NONBLOCK", 0)
    )
    fd = -1
    try:
        fd = os.open(path, flags)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return None
        actual_sig: _Sig = (stat.S_IFMT(st.st_mode), st.st_ino, st.st_mtime_ns, st.st_size)
        if not has_nofollow and (actual_sig != pre_sig or lstat_sig(path) != actual_sig):
            return None
        if expected_sig is not None and actual_sig != expected_sig:
            return None
        expected_size = expected_sig[3] if expected_sig is not None else st.st_size
        with os.fdopen(fd, "rb") as fh:
            fd = -1
            data = fh.read(expected_size + 1)
        if len(data) != expected_size:
            return None
        return data
    except OSError:
        return None
    finally:
        if fd >= 0:
            os.close(fd)


class ComponentStore:
    """Single lock-protected cache for `<job>/components.json`, the pinned catalog, and watched GLBs."""

    def __init__(self, job: Path):
        self.job = job
        self._lock = threading.Lock()
        self._catalog_cache: tuple[str, _Sig, dict[str, dict[str, Any]], str | None] | None = None
        self._manifest_cache: tuple[_Sig, str, _Sig | None, tuple[tuple[str, _Sig | None], ...], dict[str, Any]] | None = None
        self._known_watched: set[Path] = set()

    def _load_catalog_locked(self, pcat, meta_path: Path, meta_sig: _Sig | None) -> tuple[dict[str, dict[str, Any]], str | None]:
        if meta_sig is None:
            self._catalog_cache = None
            return {}, f"KiCad 3D catalog not fetched at {meta_path} (run: gantrel-parts fetch --yes)"
        if not stat.S_ISREG(meta_sig[0]):
            self._catalog_cache = None
            return {}, f"refused non-regular catalog file {meta_path}"
        meta_key = str(meta_path)
        if self._catalog_cache and self._catalog_cache[0] == meta_key and self._catalog_cache[1] == meta_sig:
            return self._catalog_cache[2], self._catalog_cache[3]
        try:
            rows = {r["id"]: r for r in pcat.load_catalog()}
            err = None
        except Exception as exc:
            rows = {}
            err = str(exc)
        if lstat_sig(meta_path) == meta_sig:
            self._catalog_cache = (meta_key, meta_sig, rows, err)
        else:
            self._catalog_cache = None
        return rows, err

    def _resolve_locked(self) -> tuple[dict[str, Any], tuple[tuple[str, Any], ...]]:
        comp_path = self.job / "components.json"
        for attempt in range(2):
            comp_sig = lstat_sig(comp_path)
            if comp_sig is None:
                self._manifest_cache = None
                self._known_watched.clear()
                return _empty(), (("components.json", None),)
            if not stat.S_ISREG(comp_sig[0]):
                self._manifest_cache = None
                self._known_watched.clear()
                err = f"refused non-regular components manifest {comp_path}"
                return _empty(exists=True, error=err), (("components.json", comp_sig),)

            try:
                from gantrel_parts import catalog as pcat
                from gantrel_parts import manifest as pmanifest
            except Exception as exc:
                err = f"gantrel_parts unavailable: {exc}"
                self._manifest_cache = None
                return _empty(exists=True, error=err), (("components.json", comp_sig), ("gantrel_parts_error", err))

            try:
                meta_path: Path | None = pcat.metadata_path()
                meta_err: str | None = None
            except Exception as exc:
                meta_path = None
                meta_err = str(exc)

            meta_sig = lstat_sig(meta_path) if meta_path is not None else None
            meta_key = str(meta_path) if meta_path is not None else f"err:{meta_err}"

            cached = self._manifest_cache
            if cached is not None:
                c_comp, c_meta_key, c_meta_sig, c_glb_sigs, c_res = cached
                if c_comp == comp_sig and c_meta_key == meta_key and c_meta_sig == meta_sig:
                    cur_glb_sigs = tuple((str(p), lstat_sig(p)) for p in c_res["watched_glbs"])
                    if cur_glb_sigs == c_glb_sigs:
                        snap = (("components.json", comp_sig), (meta_key, meta_sig), *cur_glb_sigs)
                        return c_res, snap

            pre_watched = {str(p): lstat_sig(p) for p in self._known_watched}
            if meta_err is not None or meta_path is None:
                rows, cat_err = {}, meta_err
            else:
                rows, cat_err = self._load_catalog_locked(pcat, meta_path, meta_sig)

            try:
                res = pmanifest.resolve_manifest(
                    self.job, rows_by_id=rows, catalog_error=cat_err, workspace_root=self.job
                )
            except Exception as exc:
                err = f"manifest resolution failed: {exc}"
                self._manifest_cache = None
                return _empty(exists=True, error=err), (("components.json", comp_sig), ("manifest_error", err))

            post_comp = lstat_sig(comp_path)
            post_meta = lstat_sig(meta_path) if meta_path is not None else None
            post_glb_map = {str(p): lstat_sig(p) for p in res["watched_glbs"]}
            post_glb_sigs = tuple((str(p), post_glb_map[str(p)]) for p in res["watched_glbs"])

            manifest_stable = post_comp == comp_sig and post_meta == meta_sig
            sig_consistent = manifest_stable
            glb_sigs: dict[tuple[str, str], _Sig] = {}
            for item in res["components"]:
                key = (item["tier"], item["id"])
                glb = res["glb_paths"].get(key)
                if glb is None:
                    continue
                glb_key = str(glb)
                sig = post_glb_map.get(glb_key)
                if (
                    not manifest_stable
                    or sig is None
                    or not stat.S_ISREG(sig[0])
                    or sig[2] != item.get("glb_mtime_ns")
                    or (glb_key in pre_watched and pre_watched[glb_key] != sig)
                ):
                    sig_consistent = False
                else:
                    glb_sigs[key] = sig

            if not sig_consistent and attempt == 0:
                self._known_watched = set(res["watched_glbs"])
                self._manifest_cache = None
                continue

            items_out: list[dict[str, Any]] = []
            for item in res["components"]:
                key = (item["tier"], item["id"])
                ready = bool(item["cached"] and item.get("glb_mtime_ns") is not None and key in glb_sigs)
                url = (
                    f"/api/component/{quote(item['tier'], safe='')}/{quote(item['id'], safe='')}.glb?v={item['glb_mtime_ns']}"
                    if ready
                    else None
                )
                row_out = {**item, "url": url}
                if item["cached"] and not ready:
                    row_out["cached"] = False
                    row_out["status"] = "not_fetched"
                items_out.append(row_out)

            # Only cache when every watched path was already observed in pre_watched with an identical signature.
            can_cache = sig_consistent and all(
                k in pre_watched and pre_watched[k] == v for k, v in post_glb_map.items()
            )
            entry = {
                "exists": bool(res["exists"] or res["error"]),
                "error": res["error"],
                "attribution": res["attribution"],
                "components": items_out,
                "glb_paths": dict(res["glb_paths"]) if manifest_stable else {},
                "glb_sigs": glb_sigs if manifest_stable else {},
                "watched_glbs": list(res["watched_glbs"]),
            }
            self._known_watched = set(res["watched_glbs"])
            self._manifest_cache = (comp_sig, meta_key, meta_sig, post_glb_sigs, entry) if can_cache else None
            snap = (("components.json", post_comp), (meta_key, post_meta), *post_glb_sigs)
            return entry, snap

        return _empty(), (("components.json", None),)

    def watch_entries(self) -> tuple[tuple[str, Any], ...]:
        with self._lock:
            _, snap = self._resolve_locked()
            return snap

    def state(self) -> tuple[list[dict[str, Any]], str | None, str | None, bool]:
        with self._lock:
            entry, _ = self._resolve_locked()
            return [dict(c) for c in entry["components"]], entry["attribution"], entry["error"], bool(entry["exists"])

    def read_glb(self, tier: str, part_id: str) -> bytes | None:
        with self._lock:
            entry, _ = self._resolve_locked()
            glb = entry["glb_paths"].get((tier, part_id))
            sig = entry["glb_sigs"].get((tier, part_id))
        if glb is None or sig is None:
            return None
        return read_verified_glb(glb, sig)
