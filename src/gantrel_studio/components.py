"""Lock-protected KiCad 3D component manifest cache, watcher seam, and verified GLB reader for Gantrel Studio."""

from __future__ import annotations

import os
import stat
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

_Sig = tuple[int, int, int, int]  # (S_IFMT, st_ino, st_mtime_ns, st_size)

_EMPTY: dict[str, Any] = {
    "exists": False,
    "error": None,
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
        except pcat.PartsError as exc:
            rows = {}
            err = str(exc)
        if lstat_sig(meta_path) == meta_sig:
            self._catalog_cache = (meta_key, meta_sig, rows, err)
        else:
            self._catalog_cache = None
        return rows, err

    def _resolve_locked(self) -> tuple[dict[str, Any], tuple[tuple[str, Any], ...]]:
        comp_path = self.job / "components.json"
        comp_sig = lstat_sig(comp_path)
        if comp_sig is None:
            self._manifest_cache = None
            self._known_watched.clear()
            return _EMPTY, (("components.json", None),)

        try:
            from gantrel_parts import catalog as pcat
            from gantrel_parts import manifest as pmanifest
        except Exception as exc:
            err = f"gantrel_parts unavailable: {exc}"
            self._manifest_cache = None
            return {**_EMPTY, "exists": True, "error": err}, (("components.json", comp_sig), ("gantrel_parts_error", err))

        try:
            meta_path: Path | None = pcat.metadata_path()
            meta_err: str | None = None
        except pcat.PartsError as exc:
            meta_path = None
            meta_err = str(exc)
        except Exception as exc:
            meta_path = None
            meta_err = f"gantrel_parts catalog path error: {exc}"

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

        res = pmanifest.resolve_manifest(
            self.job, rows_by_id=rows, catalog_error=cat_err, workspace_root=self.job
        )
        post_comp = lstat_sig(comp_path)
        post_meta = lstat_sig(meta_path) if meta_path is not None else None
        post_glb_map = {str(p): lstat_sig(p) for p in res["watched_glbs"]}
        post_glb_sigs = tuple((str(p), post_glb_map[str(p)]) for p in res["watched_glbs"])

        items_out: list[dict[str, Any]] = []
        glb_sigs: dict[tuple[str, str], _Sig] = {}
        sig_consistent = post_comp == comp_sig and post_meta == meta_sig
        for item in res["components"]:
            key = (item["tier"], item["id"])
            glb = res["glb_paths"].get(key)
            sig = post_glb_map.get(str(glb)) if glb is not None else None
            if glb is not None:
                if sig is None or not stat.S_ISREG(sig[0]) or sig[2] != item.get("glb_mtime_ns"):
                    sig_consistent = False
                else:
                    glb_sigs[key] = sig
            url = (
                f"/api/component/{quote(item['tier'], safe='')}/{quote(item['id'], safe='')}.glb?v={item['glb_mtime_ns']}"
                if item["cached"] and item.get("glb_mtime_ns") is not None and key in glb_sigs
                else None
            )
            items_out.append({**item, "url": url})

        # Also verify every watched path existed in pre_watched with an identical signature before caching,
        # so a concurrent fetch/overwrite mid-resolve can never poison _manifest_cache.
        can_cache = sig_consistent and all(
            k in pre_watched and pre_watched[k] == v for k, v in post_glb_map.items()
        )
        entry = {
            "exists": bool(res["exists"] or res["error"]),
            "error": res["error"],
            "attribution": res["attribution"],
            "components": items_out,
            "glb_paths": dict(res["glb_paths"]),
            "glb_sigs": glb_sigs,
            "watched_glbs": list(res["watched_glbs"]),
        }
        self._known_watched = set(res["watched_glbs"])
        if can_cache:
            self._manifest_cache = (comp_sig, meta_key, meta_sig, post_glb_sigs, entry)
        else:
            self._manifest_cache = None

        snap = (("components.json", post_comp), (meta_key, post_meta), *post_glb_sigs)
        return entry, snap

    def watch_entries(self) -> tuple[tuple[str, Any], ...]:
        with self._lock:
            _, snap = self._resolve_locked()
            return snap

    def state(self) -> tuple[list[dict[str, Any]], str | None, str | None]:
        with self._lock:
            entry, _ = self._resolve_locked()
            return entry["components"], entry["attribution"], entry["error"]

    def read_glb(self, tier: str, part_id: str) -> bytes | None:
        with self._lock:
            entry, _ = self._resolve_locked()
            glb = entry["glb_paths"].get((tier, part_id))
            sig = entry["glb_sigs"].get((tier, part_id))
        if glb is None or sig is None:
            return None
        return read_verified_glb(glb, sig)
