"""Gantrel Studio ComponentStore: lstat cache, live watcher, verified GLB serving, and safety gates."""

from __future__ import annotations

import builtins
import hashlib
import json
import os
import struct
import time

import pytest

from gantrel_parts import manifest, pin
from gantrel_studio import components as compstore

from studiokit import Client, start


def make_glb(size_mm: tuple[float, float, float]) -> bytes:
    """Build a valid glTF 2.0 binary (.glb) containing a single triangle."""
    wx, hy, dz = (v / 1000.0 for v in size_mm)
    bin_raw = struct.pack("<9f", -wx / 2, 0.0, -dz / 2, wx / 2, 0.0, dz / 2, 0.0, hy, 0.0)
    bin_chunk = bin_raw + b"\x00" * ((4 - len(bin_raw) % 4) % 4)
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(bin_raw)}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(bin_raw)}],
        "accessors": [{
            "bufferView": 0, "type": "VEC3", "componentType": 5126, "count": 3,
            "min": [-wx / 2, 0.0, -dz / 2], "max": [wx / 2, hy, dz / 2],
        }],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "nodes": [{"name": "usb", "mesh": 0}],
        "scenes": [{"nodes": [0]}],
        "scene": 0,
    }
    json_raw = json.dumps(doc, separators=(",", ":")).encode()
    json_chunk = json_raw + b" " * ((4 - len(json_raw) % 4) % 4)
    total = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    return (
        struct.pack("<4sII", b"glTF", 2, total)
        + struct.pack("<I4s", len(json_chunk), b"JSON") + json_chunk
        + struct.pack("<I4s", len(bin_chunk), b"BIN\x00") + bin_chunk
    )


@pytest.fixture
def parts_cache(tmp_path, monkeypatch):
    home = tmp_path / "parts-cache"
    cache = home / pin.REVISION
    cache.mkdir(parents=True)
    glb = make_glb((8.94, 4.26, 7.78))
    rel = "engine/Connector_USB__USB+C_Demo/Connector_USB__USB+C_Demo.glb"
    rel_col = "collision/Connector_USB__USB+C_Demo/Connector_USB__USB+C_Demo_collision.glb"
    row = {
        "id": "Connector_USB__USB+C_Demo",
        "title": "USB C Demo",
        "kind": "connector",
        "category": "Connector_USB",
        "package": "USB-C",
        "size_mm": [8.94, 4.26, 7.78],
        "source_file": "Connector_USB.3dshapes/USB+C_Demo.step",
        "triangles": 1,
        "license": "CC-BY-SA-4.0",
        "files": {"engine": rel, "web": "objects/x/a.glb", "collision": rel_col},
        "engine_bytes": len(glb),
        "web_bytes": len(glb),
        "collision_bytes": len(glb),
    }
    meta = (json.dumps(row) + "\n").encode()
    (cache / pin.METADATA_FILE).write_bytes(meta)
    glb_path = cache / rel
    glb_path.parent.mkdir(parents=True)
    glb_path.write_bytes(glb)
    monkeypatch.setenv("GANTREL_PARTS_HOME", str(home))
    monkeypatch.setattr(pin, "METADATA_SHA256", hashlib.sha256(meta).hexdigest())
    monkeypatch.setattr(pin, "METADATA_BYTES", len(meta))
    return cache, row, glb


def test_studio_component_cache_encoding_watch_and_race_safety(tmp_path, monkeypatch, parts_cache):
    cache, row, glb_bytes = parts_cache
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    job = work / "demo-job"
    job.mkdir()
    pid = row["id"]

    # Absent components.json short-circuits cleanly without calling resolve_manifest.
    calls = {"resolve": 0}
    real_resolve = manifest.resolve_manifest

    def counting_resolve(*args, **kwargs):
        calls["resolve"] += 1
        return real_resolve(*args, **kwargs)

    monkeypatch.setattr(manifest, "resolve_manifest", counting_resolve)
    store_empty = compstore.ComponentStore(job)
    assert store_empty.state() == ([], None, None, False) and calls["resolve"] == 0

    manifest.place_part("demo-job", pid, x_mm=5.0, y_mm=-3.0, z_mm=2.4, rz_deg=90.0, label="J1")
    ext_brief = tmp_path / "ext_brief.md"
    ext_brief.write_text("v1\n")
    (job / "brief.md").symlink_to(ext_brief)

    with start(job) as srv:
        c = Client(srv)
        # Token and Host checks apply to /api/component/*.
        assert c.request("GET", "/api/component/engine/Connector_USB__USB%2BC_Demo.glb", token=False)[0] == 403
        assert c.request("GET", "/api/component/engine/Connector_USB__USB%2BC_Demo.glb", host=f"evil.example:{c.port}")[0] == 403

        code, state = c.json("GET", "/api/state")
        assert code == 200 and state["exists"] is True
        comp = state["components"][0]
        assert comp["status"] == "cached" and comp["url"].startswith("/api/component/engine/Connector_USB__USB%2BC_Demo.glb?v=")

        # After warm-up, repeated /api/state and GLB GETs (including %2B) hit the cache with 0 extra resolves.
        before_calls = calls["resolve"]
        for _ in range(4):
            code, hdrs, body = c.request("GET", comp["url"])
            assert code == 200 and body == glb_bytes and hdrs.get("Content-Type") == "model/gltf-binary"
            assert c.json("GET", "/api/state")[0] == 200
        assert calls["resolve"] == before_calls

        # Disallowed tier, unknown id, .glb traversal, and multi-segment paths return 404.
        assert c.request("GET", "/api/component/web/Connector_USB__USB%2BC_Demo.glb")[0] == 404
        assert c.request("GET", "/api/component/engine/No_Such_Part.glb")[0] == 404
        assert c.request("GET", "/api/component/engine/..%2Fmetadata.glb")[0] == 404
        assert c.request("GET", "/api/component/engine/a/b.glb")[0] == 404

        # Wait for _watch() to bump version on components.json BEFORE recording v_before_fetch for the GLB watch check.
        v_before_place = state["version"]
        manifest.place_part("demo-job", pid, label="J1_col", tier="collision")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _, st_mid = c.json("GET", "/api/state")
            by_lbl = {x["label"]: x for x in st_mid["components"]}
            if st_mid["version"] > v_before_place and by_lbl.get("J1_col", {}).get("status") == "not_fetched":
                v_before_fetch = st_mid["version"]
                break
            time.sleep(0.05)
        else:
            pytest.fail("studio watcher did not bump version for components.json update")

        col_path = cache / row["files"]["collision"]
        col_path.parent.mkdir(parents=True, exist_ok=True)
        col_path.write_bytes(glb_bytes)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _, st_after = c.json("GET", "/api/state")
            if st_after["version"] > v_before_fetch:
                assert {x["label"]: x for x in st_after["components"]}["J1_col"]["status"] == "cached"
                break
            time.sleep(0.05)
        else:
            pytest.fail("studio watcher did not bump version when cached GLB appeared")

        # Updating symlinked brief.md target still bumps version.
        v_brief = st_after["version"]
        ext_brief.write_text("v2 longer content\n")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _, st_b = c.json("GET", "/api/state")
            if st_b["version"] > v_brief:
                break
            time.sleep(0.05)
        else:
            pytest.fail("studio watcher missed update through symlinked brief.md")

        # Deleting components.json while Studio runs bumps version, empties components, and returns 404 on GLB.
        v_del = st_b["version"]
        (job / "components.json").unlink()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _, st_del = c.json("GET", "/api/state")
            if st_del["version"] > v_del and st_del["components"] == []:
                break
            time.sleep(0.05)
        else:
            pytest.fail("studio watcher did not observe deleted components.json")
        assert c.request("GET", "/api/component/engine/Connector_USB__USB%2BC_Demo.glb")[0] == 404

    # Warmed store: concurrent write during resolve_manifest must NOT poison ComponentStore's cache.
    manifest.place_part("demo-job", pid, label="J1_col", tier="collision")
    col_path.unlink()
    store = compstore.ComponentStore(job)
    assert store.state()[0][0]["status"] == "not_fetched"
    assert store.state()[0][0]["status"] == "not_fetched"  # now warmed with _known_watched populated

    injected = {"done": False}

    def racing_resolve(*args, **kwargs):
        res = real_resolve(*args, **kwargs)
        if not injected["done"]:
            injected["done"] = True
            col_path.write_bytes(glb_bytes)
        return res

    monkeypatch.setattr(manifest, "resolve_manifest", racing_resolve)
    # Trigger a re-resolve by rewriting components.json while col_path arrives mid-resolve.
    (job / "components.json").write_text((job / "components.json").read_text() + " ")
    first_comps, _, _, _ = store.state()
    assert first_comps[0]["status"] == "not_fetched"
    second_comps, _, _, _ = store.state()
    assert second_comps[0]["status"] == "cached"


def test_read_verified_glb_windows_fallback_empty_manifest_and_refusals(tmp_path, monkeypatch, parts_cache):
    cache, row, _ = parts_cache
    job = tmp_path / "job"
    job.mkdir()

    # Direct read_verified_glb checks: binary 0x1A/CRLF intact, fstat mismatch -> None, symlink/FIFO -> None,
    # and Windows-style fallback when os.O_NOFOLLOW is absent refuses symlinks both with and without expected_sig.
    raw_bin = b"glTF\x1a\r\n\x00payload"
    f = tmp_path / "sample.glb"
    f.write_bytes(raw_bin)
    sig = compstore.lstat_sig(f)
    assert sig is not None and compstore.read_verified_glb(f, sig) == raw_bin
    sym = tmp_path / "sym.glb"
    sym.symlink_to(f)
    assert compstore.read_verified_glb(sym) is None
    with monkeypatch.context() as mp:
        mp.delattr(os, "O_NOFOLLOW", raising=False)
        assert compstore.read_verified_glb(f, sig) == raw_bin
        assert compstore.read_verified_glb(sym) is None
        assert compstore.read_verified_glb(sym, sig) is None
    f.write_bytes(b"changed-size-bytes!")
    assert compstore.read_verified_glb(f, sig) is None
    if hasattr(os, "mkfifo"):
        fifo = tmp_path / "pipe.glb"
        os.mkfifo(fifo)
        assert compstore.read_verified_glb(fifo) is None

    # Valid empty components.json reports exists=True.
    (job / "components.json").write_text(json.dumps({"components": []}))
    with start(job) as srv:
        _, st_empty = Client(srv).json("GET", "/api/state")
        assert st_empty["exists"] is True and st_empty["components"] == [] and st_empty["components_error"] is None

    # Import failure in gantrel_parts surfaces components_error without crashing Studio.__init__ or _watch().
    real_import = builtins.__import__

    def failing_import(name, *args, **kwargs):
        if name == "gantrel_parts" or name.startswith("gantrel_parts."):
            raise ImportError("simulated broken gantrel_parts")
        return real_import(name, *args, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(builtins, "__import__", failing_import)
        with start(job) as srv:
            _, st_imp = Client(srv).json("GET", "/api/state")
            assert st_imp["exists"] is True and "gantrel_parts unavailable" in (st_imp["components_error"] or "")

    # Symlink and FIFO components.json refused with no leak; symlink swap preserving mtime/size still bumps version.
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"attribution": "LEAK", "components": [{"id": row["id"], "tier": "engine"}]}))
    (job / "components.json").unlink()
    (job / "components.json").symlink_to(outside)
    with start(job) as srv:
        _, st = Client(srv).json("GET", "/api/state")
        assert st["exists"] is True and st["components"] == [] and st["components_attribution"] is None and st["components_error"]

    if hasattr(os, "mkfifo"):
        (job / "components.json").unlink()
        os.mkfifo(job / "components.json")
        with start(job) as srv:
            _, st_fifo_c = Client(srv).json("GET", "/api/state")
            assert st_fifo_c["exists"] is True and "non-regular" in (st_fifo_c["components_error"] or "")

    (job / "components.json").unlink()
    (job / "components.json").write_text(json.dumps({"components": [{"label": "J1", "id": row["id"], "tier": "engine"}]}))
    with start(job) as srv:
        c = Client(srv)
        v0 = c.json("GET", "/api/state")[1]["version"]
        moved = tmp_path / "moved.json"
        (job / "components.json").rename(moved)
        (job / "components.json").symlink_to(moved)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _, st_sw = c.json("GET", "/api/state")
            if st_sw["version"] > v0 and st_sw["components"] == [] and st_sw["components_error"]:
                break
            time.sleep(0.05)
        else:
            pytest.fail("watcher missed symlink swap preserving mtime/size")

    # Unfetched, symlinked, FIFO, and corrupt metadata.jsonl all surface catalog_error without crashing/blocking.
    (job / "components.json").unlink()
    (job / "components.json").write_text(json.dumps({"components": [{"label": "J1", "id": row["id"], "tier": "engine"}]}))
    meta_file = cache / pin.METADATA_FILE
    meta_bytes = meta_file.read_bytes()
    meta_file.unlink()
    with start(job) as srv:
        c = Client(srv)
        _, st_miss = c.json("GET", "/api/state")
        assert st_miss["components"][0]["status"] == "catalog_error" and st_miss["components_error"]
        v0 = st_miss["version"]
        meta_file.write_bytes(meta_bytes)
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _, st_ok = c.json("GET", "/api/state")
            if st_ok["version"] > v0 and st_ok["components"][0]["status"] == "cached":
                break
            time.sleep(0.05)
        else:
            pytest.fail("watcher did not reload when metadata.jsonl appeared")

    ext_meta = tmp_path / "ext_meta.jsonl"
    ext_meta.write_bytes(meta_bytes)
    meta_file.unlink()
    meta_file.symlink_to(ext_meta)
    with start(job) as srv:
        _, st_sym = Client(srv).json("GET", "/api/state")
        assert st_sym["components"][0]["status"] == "catalog_error" and "symlink" in (st_sym["components_error"] or "").lower()

    if hasattr(os, "mkfifo"):
        meta_file.unlink()
        os.mkfifo(meta_file)
        with start(job) as srv:
            _, st_fifo = Client(srv).json("GET", "/api/state")
            assert st_fifo["components"][0]["status"] == "catalog_error" and "non-regular" in (st_fifo["components_error"] or "")

    meta_file.unlink()
    meta_file.write_bytes(b'{"id":"tampered"}\n')
    with start(job) as srv:
        c = Client(srv)
        _, st_bad = c.json("GET", "/api/state")
        assert st_bad["components"][0]["status"] == "catalog_error" and st_bad["components_error"]
        assert c.request("GET", "/api/component/engine/Connector_USB__USB%2BC_Demo.glb")[0] == 404
