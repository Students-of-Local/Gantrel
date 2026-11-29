"""Tests for gantrel_parts: pinned cache, GLB checks, redirect safety, search, and DFM cutout math."""

from __future__ import annotations

import hashlib
import http.server
import json
import struct
import threading
from pathlib import Path

import pytest

from gantrel_parts import catalog, cli, pin


def make_glb(size_mm: tuple[float, float, float], kicad3d: dict | None = None, *, with_normals: bool = True) -> bytes:
    """Build a minimal valid glTF 2.0 binary (.glb) with a POSITION accessor (and optional NORMAL accessor)."""
    wx, hy, dz = (v / 1000.0 for v in size_mm)
    accessors: list[dict] = [
        {
            "type": "VEC3",
            "componentType": 5126,
            "count": 3,
            "min": [-wx / 2.0, 0.0, -dz / 2.0],
            "max": [wx / 2.0, hy, dz / 2.0],
        }
    ]
    attrs: dict[str, int] = {"POSITION": 0}
    if with_normals:
        # NORMAL accessor with [-1, 1] range must never corrupt bbox_mm (1000 mm!).
        accessors.append({"type": "VEC3", "componentType": 5126, "count": 3, "min": [-1.0, -1.0, -1.0], "max": [1.0, 1.0, 1.0]})
        attrs["NORMAL"] = 1
    doc: dict = {
        "asset": {"version": "2.0", "generator": "gantrel-test"},
        "accessors": accessors,
        "meshes": [{"primitives": [{"attributes": attrs}]}],
        "nodes": [{"name": "part", "mesh": 0, **({"extras": {"kicad3d": kicad3d}} if kicad3d else {})}],
    }
    raw_json = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    pad = (4 - len(raw_json) % 4) % 4
    chunk = raw_json + (b" " * pad)
    total_len = 12 + 8 + len(chunk)
    return struct.pack("<4sII", b"glTF", 2, total_len) + struct.pack("<I4s", len(chunk), b"JSON") + chunk


class StubServer:
    def __init__(self, routes: dict[str, bytes], redirects: dict[str, str] | None = None):
        self.routes = dict(routes)
        self.redirects = dict(redirects or {})
        self.hits: list[str] = []
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                return

            def do_GET(self):
                parent.hits.append(self.path)
                if self.path in parent.redirects:
                    self.send_response(302)
                    self.send_header("Location", parent.redirects[self.path])
                    self.end_headers()
                    return
                payload = parent.routes.get(self.path)
                if payload is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def env_stub(tmp_path, monkeypatch):
    usb_engine = make_glb((8.94, 4.26, 7.78), {"package": "USB-C", "size_mm": [8.94, 4.26, 7.78]})
    usb_coll = make_glb((8.94, 4.26, 7.78), with_normals=False)
    esp_engine = make_glb((18.0, 2.927, 20.0), {"package": "ESP-WROOM-02", "size_mm": [18.0, 2.927, 20.0]})
    bat_engine = make_glb((21.0, 14.5, 77.0), {"package": "18650", "size_mm": [21.0, 14.5, 77.0]})

    rows = [
        {
            "id": "Connector_USB__USB_C_Receptacle_GCT_USB4105",
            "title": "USB C Receptacle GCT USB4105 Horizontal (Connector USB)",
            "kind": "connector",
            "category": "Connector_USB",
            "package": "USB-C",
            "size_mm": [8.94, 4.26, 7.78],
            "source_file": "Connector_USB.3dshapes/USB_C_Receptacle_GCT_USB4105.step",
            "triangles": 6268,
            "license": "CC-BY-SA-4.0",
            "files": {
                "web": "objects/Connector_USB__USB_C_Receptacle_GCT_USB4105/part.glb",
                "engine": "engine/Connector_USB__USB_C_Receptacle_GCT_USB4105/part.glb",
                "collision": "collision/Connector_USB__USB_C_Receptacle_GCT_USB4105/part_collision.glb",
            },
            "web_bytes": len(usb_coll),
            "engine_bytes": len(usb_engine),
            "collision_bytes": len(usb_coll),
        },
        {
            "id": "RF_Module__ESP-WROOM-02",
            "title": "ESP WROOM 02 (RF Module)",
            "kind": "rf-module",
            "category": "RF_Module",
            "package": "ESP-WROOM-02",
            "size_mm": [18.0, 2.927, 20.0],
            "source_file": "RF_Module.3dshapes/ESP-WROOM-02.step",
            "triangles": 20624,
            "license": "CC-BY-SA-4.0",
            "files": {
                "web": "objects/RF_Module__ESP-WROOM-02/part.glb",
                "engine": "engine/RF_Module__ESP-WROOM-02/part.glb",
                "collision": "collision/RF_Module__ESP-WROOM-02/part_collision.glb",
            },
            "web_bytes": len(esp_engine),
            "engine_bytes": len(esp_engine),
            "collision_bytes": len(usb_coll),
        },
        {
            "id": "Battery__BatteryHolder_Keystone_1042_1x18650",
            "title": "BatteryHolder Keystone 1042 1x18650 (Battery)",
            "kind": "battery-holder",
            "category": "Battery",
            "package": "18650",
            "size_mm": [21.0, 14.5, 77.0],
            "source_file": "Battery.3dshapes/BatteryHolder_Keystone_1042_1x18650.step",
            "triangles": 1800,
            "license": "CC-BY-SA-4.0",
            "files": {
                "web": "objects/Battery__BatteryHolder_Keystone_1042_1x18650/part.glb",
                "engine": "engine/Battery__BatteryHolder_Keystone_1042_1x18650/part.glb",
                "collision": "collision/Battery__BatteryHolder_Keystone_1042_1x18650/part_collision.glb",
            },
            "web_bytes": len(bat_engine),
            "engine_bytes": len(bat_engine),
            "collision_bytes": len(usb_coll),
        },
    ]
    meta_bytes = ("\n".join(json.dumps(r) for r in rows) + "\n").encode("utf-8")
    meta_sha = hashlib.sha256(meta_bytes).hexdigest()

    stub = StubServer({
        "/metadata.jsonl": meta_bytes,
        "/" + rows[0]["files"]["engine"]: usb_engine,
        "/" + rows[0]["files"]["collision"]: usb_coll,
        "/" + rows[1]["files"]["engine"]: esp_engine,
        "/" + rows[2]["files"]["engine"]: bat_engine,
    })
    cache = tmp_path / "cache"
    monkeypatch.setenv("GANTREL_PARTS_HOME", str(cache))
    monkeypatch.setenv("GANTREL_PARTS_BASE_URL", stub.url)
    monkeypatch.setattr(pin, "METADATA_SHA256", meta_sha)
    monkeypatch.setattr(pin, "METADATA_BYTES", len(meta_bytes))
    try:
        yield stub, cache, rows
    finally:
        stub.close()


def run_cli(argv: list[str], capsys) -> tuple[int, dict]:
    code = cli.main(argv)
    out = capsys.readouterr().out.strip()
    return code, json.loads(out)


def test_doctor_and_fetch_consent_and_verification(env_stub, capsys):
    stub, cache, _ = env_stub

    code, info = run_cli(["doctor", "--json"], capsys)
    assert code == 1 and not info["ok"] and "fetch" in info
    assert stub.hits == []

    code, err = run_cli(["fetch"], capsys)
    assert code == 2 and not err["ok"] and "--yes" in err["error"]
    assert stub.hits == [] and not (cache / "metadata.jsonl").exists()

    code, res = run_cli(["fetch", "--yes"], capsys)
    assert code == 0 and res["ok"] and res["part_count"] == 3
    assert "CC-BY-SA-4.0" in (cache / "LICENSES.md").read_text()

    code, info = run_cli(["doctor", "--json"], capsys)
    assert code == 0 and info["ok"] and info["verified"] and info["part_count"] == 3


def test_tampered_metadata_redirects_and_symlinks_refused(env_stub, tmp_path, monkeypatch, capsys):
    stub, cache, _ = env_stub
    stub.routes["/metadata.jsonl"] = b'{"id":"evil"}\n'
    code, err = run_cli(["fetch", "--yes"], capsys)
    assert code == 2 and "SHA256" in err["error"]
    assert not (cache / "metadata.jsonl").exists()

    # Off-loopback redirect refused.
    stub.redirects["/metadata.jsonl"] = "http://evil.example/metadata.jsonl"
    code, err = run_cli(["fetch", "--yes"], capsys)
    assert code == 2 and "redirect" in err["error"]
    stub.redirects.clear()

    # Foreign or plaintext non-loopback base URL refused.
    for bad in ("http://evil.example/ds", "https://evil.example/ds", "file:///etc/passwd"):
        monkeypatch.setenv("GANTREL_PARTS_BASE_URL", bad)
        code, err = run_cli(["fetch", "--yes"], capsys)
        assert code == 2 and "refused GANTREL_PARTS_BASE_URL" in err["error"]

    # Symlink cache dir refused.
    outside = tmp_path / "outside"
    outside.mkdir()
    sym_cache = tmp_path / "sym-cache"
    sym_cache.symlink_to(outside)
    monkeypatch.setenv("GANTREL_PARTS_HOME", str(sym_cache))
    monkeypatch.setenv("GANTREL_PARTS_BASE_URL", stub.url)
    assert run_cli(["fetch", "--yes"], capsys)[0] == 2


def test_fetch_part_verifies_bytes_position_bbox_and_blocks_traversal(env_stub, capsys):
    stub, cache, rows = env_stub
    assert run_cli(["fetch", "--yes"], capsys)[0] == 0

    part_id = rows[0]["id"]
    hits_before = len(stub.hits)
    assert run_cli(["fetch", "--id", part_id], capsys)[0] == 2
    assert len(stub.hits) == hits_before

    # Valid GLB with NORMAL accessor [-1, 1] still extracts exact POSITION bbox_mm.
    code, res = run_cli(["fetch", "--yes", "--id", part_id, "--tier", "engine"], capsys)
    assert code == 0 and res["ok"]
    assert res["glb"]["bbox_mm"] == [8.94, 4.26, 7.78]
    assert res["glb"]["extensions_required"] == []
    assert Path(res["path"]).is_file()

    # Corrupt GLB with exact byte length is refused and not written.
    stub.routes["/" + rows[1]["files"]["engine"]] = b"X" * rows[1]["engine_bytes"]
    code, err = run_cli(["fetch", "--yes", "--id", rows[1]["id"], "--tier", "engine"], capsys)
    assert code == 2 and "not a GLB" in err["error"]
    assert not (cache / rows[1]["files"]["engine"]).exists()

    # Wrong byte count is refused.
    stub.routes["/" + rows[2]["files"]["engine"]] = make_glb((1, 1, 1))
    code, err = run_cli(["fetch", "--yes", "--id", rows[2]["id"], "--tier", "engine"], capsys)
    assert code == 2 and "bytes, expected" in err["error"]

    # Path traversal in metadata is refused.
    for bad_rel in ("engine/../escape.glb", "/etc/passwd", "objects/wrong_tier/a.glb", "engine/a.txt"):
        with pytest.raises(catalog.Refused):
            catalog.validate_rel_path(bad_rel, "engine")


def test_search_and_cutout_math(env_stub, capsys):
    assert run_cli(["fetch", "--yes"], capsys)[0] == 0

    code, res = run_cli(["search", "usb-c", "--json"], capsys)
    assert code == 0 and res["total_matches"] == 1
    p = res["parts"][0]
    assert p["width_x_mm"] == 8.94 and p["height_y_mm"] == 4.26 and p["depth_z_mm"] == 7.78
    assert p["cad_zup_mm"] == [8.94, 7.78, 4.26]

    code, res = run_cli(["search", "--max-z", "25", "--json"], capsys)
    assert code == 0 and res["total_matches"] == 2

    assert run_cli(["search", "--limit", "0", "--json"], capsys)[0] == 2
    assert run_cli(["search", "--limit", "101", "--json"], capsys)[0] == 2

    part_id = "Connector_USB__USB_C_Receptacle_GCT_USB4105"
    code, shown = run_cli(["show", part_id, "--process", "fdm", "--fit", "clearance", "--json"], capsys)
    assert code == 0 and shown["ok"]
    cut = shown["cutout"]
    assert cut["clearance_per_side_mm"] == 0.3
    assert cut["panel_cutout_mm"] == [9.54, 4.86]
    assert cut["keepout_cad_zup_mm"] == [9.54, 8.38, 4.56]
    assert "CC-BY-SA-4.0" in cut["citation"] and "8.94 x 4.26 x 7.78" in cut["citation"]

    assert run_cli(["show", part_id, "--clearance", "0.01", "--json"], capsys)[0] == 2
    assert run_cli(["show", part_id, "--clearance", "9.0", "--json"], capsys)[0] == 2
