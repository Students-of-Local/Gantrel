"""Gantrel Studio electronic component GLB overlay: API, security gates, and live manifest updates."""

from __future__ import annotations

import hashlib
import json
import struct
import time
from pathlib import Path

import pytest

from gantrel_parts import catalog, pcb, pin

from studiokit import Client, start


def make_glb(size_mm: tuple[float, float, float]) -> bytes:
    wx, hy, dz = (v / 1000.0 for v in size_mm)
    doc = {
        "asset": {"version": "2.0"},
        "accessors": [
            {"type": "VEC3", "componentType": 5126, "count": 3, "min": [-wx / 2, 0.0, -dz / 2], "max": [wx / 2, hy, dz / 2]}
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "nodes": [{"name": "usb", "mesh": 0}],
    }
    raw = json.dumps(doc, separators=(",", ":")).encode()
    chunk = raw + b" " * ((4 - len(raw) % 4) % 4)
    return struct.pack("<4sII", b"glTF", 2, 20 + len(chunk)) + struct.pack("<I4s", len(chunk), b"JSON") + chunk


@pytest.fixture
def parts_cache(tmp_path, monkeypatch):
    home = tmp_path / "parts-cache"
    cache = home / pin.REVISION
    cache.mkdir(parents=True)
    glb = make_glb((8.94, 4.26, 7.78))
    rel = "engine/Connector_USB__USB_C_Demo/Connector_USB__USB_C_Demo.glb"
    row = {
        "id": "Connector_USB__USB_C_Demo",
        "title": "USB C Demo",
        "kind": "connector",
        "category": "Connector_USB",
        "package": "USB-C",
        "size_mm": [8.94, 4.26, 7.78],
        "source_file": "Connector_USB.3dshapes/USB_C_Demo.step",
        "triangles": 100,
        "license": "CC-BY-SA-4.0",
        "files": {"engine": rel, "web": "objects/x/a.glb", "collision": "collision/x/a.glb"},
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


def test_studio_serves_cached_component_glb_with_security_gates(tmp_path, monkeypatch, parts_cache):
    _, row, glb_bytes = parts_cache
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    job = work / "demo-job"
    job.mkdir()

    pcb.place_part("demo-job", row["id"], x_mm=5.0, y_mm=-3.0, z_mm=2.4, rz_deg=90.0, label="J1")

    with start(job) as srv:
        c = Client(srv)
        # /api/component/0.glb enforces the launch token and host check.
        assert c.request("GET", "/api/component/0.glb", token=False)[0] == 403
        assert c.request("GET", "/api/component/0.glb", host=f"evil.example:{c.port}")[0] == 403

        code, state = c.json("GET", "/api/state")
        assert code == 200 and state["exists"] is True
        assert len(state["components"]) == 1
        comp = state["components"][0]
        assert comp["label"] == "J1" and comp["cached"] is True
        assert comp["position_mm"] == [5.0, -3.0, 2.4] and comp["rotation_z_deg"] == 90.0
        assert comp["url"].startswith("/api/component/0.glb?v=")

        code, hdrs, body = c.request("GET", comp["url"])
        assert code == 200 and body == glb_bytes
        assert hdrs.get("Content-Type") == "model/gltf-binary"

        # Missing index and path-traversal attempts return 404.
        assert c.request("GET", "/api/component/99.glb")[0] == 404
        assert c.request("GET", "/api/component/../metadata.jsonl")[0] == 404

        # Removing the component updates /api/state version via the file watcher.
        v_before = state["version"]
        pcb.unplace_part("demo-job", "J1")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            _, st2 = c.json("GET", "/api/state")
            if st2["version"] > v_before:
                assert st2["components"] == []
                break
            time.sleep(0.05)
        else:
            pytest.fail("studio watcher did not bump version when components.json changed")


def test_studio_ignores_symlink_manifest_and_non_plain_tier(tmp_path, monkeypatch, parts_cache):
    _, row, _ = parts_cache
    job = tmp_path / "job"
    job.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"components": [{"id": row["id"], "tier": "engine"}]}))
    (job / "components.json").symlink_to(outside)

    with start(job) as srv:
        c = Client(srv)
        _, state = c.json("GET", "/api/state")
        assert state["components"] == []
        assert c.request("GET", "/api/component/0.glb")[0] == 404

    # Replace with a regular manifest requesting disallowed "web" tier and malformed coords.
    (job / "components.json").unlink()
    (job / "components.json").write_text(
        json.dumps({"components": [{"id": row["id"], "tier": "web", "position_mm": ["bad", 0, 0]}]})
    )
    with start(job) as srv:
        c = Client(srv)
        _, state = c.json("GET", "/api/state")
        assert len(state["components"]) == 1
        assert state["components"][0]["cached"] is False
        assert state["components"][0]["position_mm"] == [0.0, 0.0, 0.0]
        assert c.request("GET", "/api/component/0.glb")[0] == 404
