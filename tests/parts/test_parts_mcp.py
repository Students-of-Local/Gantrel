"""MCP tests for gantrel-parts tools through the real gantrel_mcp server."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp"))
from mcpkit import call  # noqa: E402

from gantrel_parts import pin  # noqa: E402
from test_pcb import SAMPLE_PCB  # noqa: E402


@pytest.fixture
def mcp_parts_env(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    home = tmp_path / "cache"
    cache = home / pin.REVISION
    cache.mkdir(parents=True)
    row = {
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
        "web_bytes": 100,
        "engine_bytes": 200,
        "collision_bytes": 50,
    }
    meta = (json.dumps(row) + "\n").encode("utf-8")
    (cache / pin.METADATA_FILE).write_bytes(meta)
    meta_sha = hashlib.sha256(meta).hexdigest()

    # Pin the 1-row fixture digest in the child Python process without adding any production bypass.
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    (site_dir / "sitecustomize.py").write_text(
        f"from gantrel_parts import pin\npin.METADATA_SHA256 = {meta_sha!r}\npin.METADATA_BYTES = {len(meta)}\n",
        encoding="utf-8",
    )
    prev_pypath = os.environ.get("PYTHONPATH", "")
    monkeypatch.setenv("PYTHONPATH", f"{site_dir}{os.pathsep}{prev_pypath}" if prev_pypath else str(site_dir))
    monkeypatch.setenv("GANTREL_PARTS_HOME", str(home))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(work)
    return work, cache, row


def test_mcp_parts_tools_happy_path_and_refusals(mcp_parts_env, tmp_path):
    work, _, row = mcp_parts_env

    # doctor works offline and verifies the pinned scratch cache.
    doc = call("parts_doctor")
    assert not doc.is_error and doc.data["ok"] and doc.data["verified"] and doc.data["part_count"] == 1

    # search + show + option-injection resistance (`-query`).
    srch = call("parts_search", {"query": "usb-c", "limit": 5})
    assert not srch.is_error and srch.data["total_matches"] == 1
    dash_srch = call("parts_search", {"query": "--help"})
    assert not dash_srch.is_error and dash_srch.data["total_matches"] == 0

    shown = call("parts_show", {"part_id": row["id"], "process": "fdm", "fit": "clearance"})
    assert not shown.is_error and shown.data["cutout"]["panel_cutout_mm"] == [9.54, 4.86]

    # match_pcb on an in-workspace PCB succeeds.
    pcb_file = work / "board.kicad_pcb"
    pcb_file.write_text(SAMPLE_PCB, encoding="utf-8")
    matched = call("parts_match_pcb", {"path": str(pcb_file)})
    assert not matched.is_error and matched.data["matched_count"] == 1

    # place and unplace round-trip inside working folder.
    placed = call("parts_place", {"part_id": row["id"], "job": "solid-job", "x_mm": 4.0, "label": "J1"})
    assert not placed.is_error and placed.data["count"] == 1
    assert (work / "solid-job" / "components.json").is_file()

    unplaced = call("parts_unplace", {"target": "J1", "job": "solid-job"})
    assert not unplaced.is_error and unplaced.data["count"] == 0

    # Refusals: outside-home PCB and `..` job path.
    outside_pcb = call("parts_match_pcb", {"path": "/etc/hosts"})
    assert outside_pcb.is_error and "outside your home folder" in outside_pcb.text

    bad_job = call("parts_place", {"part_id": row["id"], "job": "../escape"})
    assert bad_job.is_error and "refused" in bad_job.text.lower() and ".." in bad_job.text


def _device_env(tmp_path, monkeypatch, lib_path=None):
    """Point the server's gantrel-parts child at `lib_path` (or the seed) without a production override."""
    site_dir = tmp_path / "site-dev"
    site_dir.mkdir()
    if lib_path is not None:
        (site_dir / "sitecustomize.py").write_text(
            f"from pathlib import Path\nfrom gantrel_parts import devices\ndevices.DATA = Path({str(lib_path)!r})\n",
            encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(site_dir))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)


def test_mcp_device_tools_on_the_seed(tmp_path, monkeypatch):
    _device_env(tmp_path, monkeypatch)
    r = call("parts_devices", {"kind": "sensor"})
    assert not r.is_error
    assert [d["id"] for d in r.data["devices"]] == ["adafruit-2652", "adafruit-3317", "adafruit-4885"]
    assert r.data["next"].startswith("Call parts_device")
    r = call("parts_device", {"device_id": "adafruit-4900"})
    assert not r.is_error and r.data["ports"][0]["id"] == "qt" and "adafruit-4900" in r.data["sources"]
    assert "parts_compat" in r.data["next"]
    for bad in ("nope", "--help"):
        r = call("parts_device", {"device_id": bad})
        assert r.is_error and "unknown device" in r.text
    r = call("parts_compat", {"a": "adafruit-4900:qt", "b": "adafruit-4885:qt1"})
    assert not r.is_error and (r.data["result"], r.data["via"]) == ("cable", "adafruit-4210")
    assert r.data["next"] == "Join them as wiring shows"
    r = call("parts_compat", {"a": "adafruit-4885:qt1", "b": "adafruit-4440:qt1"})
    assert r.data["next"].endswith("Pass the notes on to the person.")
    r = call("parts_compat", {"a": "adafruit-4900:zz", "b": "adafruit-4885:qt1"})
    assert r.is_error and "zz" in r.text


def test_mcp_compat_no_is_an_answer(tmp_path, monkeypatch):
    from test_devices import _lib

    lib_path = tmp_path / "devices.json"
    lib_path.write_text(json.dumps(_lib()), encoding="utf-8")
    _device_env(tmp_path, monkeypatch, lib_path)
    r = call("parts_compat", {"a": "adafruit-4900:qt", "b": "board2:qt"})
    assert not r.is_error and r.data["result"] == "no"
    assert r.data["next"].startswith("They do not join")
    r = call("parts_compat", {"a": "adafruit-4900:qt", "b": "logic5:qt"})
    assert not r.is_error and r.data["result"] == "adapter" and "level shifter" in r.data["next"]


def test_mcp_compat_crash_is_an_error(tmp_path, monkeypatch):
    site = tmp_path / "site-crash"
    site.mkdir()
    (site / "sitecustomize.py").write_text(
        "from gantrel_parts import catalog, devices\n"
        "def boom(*a):\n    raise catalog.PartsError('disk gone')\n"
        "devices.compat = boom\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(site))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    r = call("parts_compat", {"a": "adafruit-4900:qt", "b": "adafruit-4885:qt1"})
    assert r.is_error and "disk gone" in r.text


WEATHER = {"name": "weather station",
           "devices": {"mcu": "adafruit-4900", "th": "adafruit-4885", "oled": "adafruit-4440"},
           "connections": [{"a": "mcu:qt", "b": "th:qt1"}, {"a": "th:qt2", "b": "oled:qt1"}]}


def _product(tmp_path, prod, name="product.json"):
    path = tmp_path / name
    path.write_text(json.dumps(prod), encoding="utf-8")
    return str(path)


def test_mcp_product_check_pass_and_fail(tmp_path, monkeypatch):
    _device_env(tmp_path, monkeypatch)
    r = call("parts_product_check", {"path": _product(tmp_path, WEATHER)})
    assert not r.is_error and r.data["result"] == "pass"
    assert r.data["buses"][0]["i2c"] == {"oled": "0x3C", "th": "0x44"}
    assert r.data["next"] == ("It passes. Pass the notes on to the person: each is a check the library could "
                              "not make.")
    two = {"name": "two", "devices": {"mcu": "adafruit-4900", "a": "adafruit-4885", "b": "adafruit-4885"},
           "connections": [{"a": "mcu:qt", "b": "a:qt1"}, {"a": "a:qt2", "b": "b:qt1"}]}
    r = call("parts_product_check", {"path": _product(tmp_path, two, "two.json")})
    assert not r.is_error and r.data["result"] == "fail"
    assert r.data["next"].startswith("Fix each error in findings")
    assert any(f["level"] == "error" and "0x44" in f["text"] for f in r.data["findings"])


def test_mcp_product_check_warnings(tmp_path, monkeypatch):
    from test_devices import _lib

    lib_path = tmp_path / "devices.json"
    lib_path.write_text(json.dumps(_lib()), encoding="utf-8")
    _device_env(tmp_path, monkeypatch, lib_path)
    prod = {"name": "l5", "devices": {"mcu": "adafruit-4900", "l5": "logic5"},
            "connections": [{"a": "mcu:qt", "b": "l5:qt"}]}
    r = call("parts_product_check", {"path": _product(tmp_path, prod)})
    assert not r.is_error and r.data["result"] == "pass"
    assert r.data["next"].startswith("It passes. Tell the person each warning before they build it")
    prod["enclosure"] = "missing.json"
    r = call("parts_product_check", {"path": _product(tmp_path, prod, "both.json")})
    assert r.data["result"] == "fail" and "Tell the person each warning" in r.data["next"]


def test_mcp_product_check_refuses(tmp_path, monkeypatch):
    _device_env(tmp_path, monkeypatch)
    r = call("parts_product_check", {"path": _product(tmp_path, WEATHER | {"extra": 1})})
    assert r.is_error and "ERROR (refused): product: unknown keys ['extra']" in r.text
    assert "Fix that field in the product file, then call parts_product_check again" in r.text
    r = call("parts_product_check", {"path": _product(tmp_path, WEATHER | {"enclosure": "a\x00b"}, "nul.json")})
    assert r.is_error and "enclosure: must be a path relative" in r.text
    r = call("parts_product_check", {"path": str(tmp_path / "none.json")})
    assert r.is_error and "no file at" in r.text
    r = call("parts_product_check", {"path": "/etc/hosts"})
    assert r.is_error and "outside your home folder" in r.text
    r = call("parts_product_check", {"path": str(tmp_path)})
    assert r.is_error and "not a regular file" in r.text


def test_mcp_product_check_timeout_keeps_its_advice(tmp_path, monkeypatch):
    from gantrel_mcp import server

    _device_env(tmp_path, monkeypatch)
    monkeypatch.setattr(server, "PARTS_S", 0.001)
    r = call("parts_product_check", {"path": _product(tmp_path, WEATHER)})
    assert r.is_error and "Run gantrel-parts product in a terminal" in r.text
    assert "Fix that field" not in r.text
