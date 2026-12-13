"""Backplane MCP tools over the real gantrel-mcp server, including containment, timeout, and ask-token stripping."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from gantrel_mcp import server
from gantrel_printer.errors import PrinterError, Refused

from test_backplane_project import make_project


def test_backplane_mcp_tools_inspect_fab_and_enclosure(tmp_path, monkeypatch):
    home = tmp_path / "home"
    work = home / "work"
    home.mkdir()
    work.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(work)
    proj = make_project(work / "emg-band")

    # Use in-process MCP server build + tool calls directly via FastMCP's tool registry
    mcp = server.build()
    tools = {t.name: t for t in mcp._tool_manager.list_tools()}
    assert {"backplane_doctor", "backplane_inspect", "backplane_fab_check", "backplane_gate", "backplane_enclosure"} <= set(tools)

    ins = json.loads(tools["backplane_inspect"].fn(path=str(proj)))
    assert ins["ok"] is True and ins["boards"][0]["width_mm"] == 42.0
    assert ins["silicon"]["tiny_tapeout"] is True

    fab = json.loads(tools["backplane_fab_check"].fn(path=str(proj / "emg_band.fab.json")))
    assert fab["ok"] is True

    ckpt = proj / "checkpoint.json"
    ckpt.write_text(json.dumps({
        "erc_errors": 0,
        "drc_errors": 0,
        "open_links": 0,
        "copper_zones_filled": True,
        "enclosure_clearance_mm": 0.6,
        "fab": {"trace_mm": 0.15, "space_mm": 0.15, "via_drill_mm": 0.30, "copper_to_edge_mm": 0.35},
    }))
    gate_ok = json.loads(tools["backplane_gate"].fn(checkpoint=str(ckpt)))
    assert gate_ok["ok"] is True and gate_ok["verdict"] == "PASS"

    bad_ckpt = proj / "bad_checkpoint.json"
    bad_ckpt.write_text(json.dumps({"erc_errors": 0, "drc_errors": 2, "open_links": 1, "copper_zones_filled": True}))
    gate_fail = json.loads(tools["backplane_gate"].fn(checkpoint=str(bad_ckpt)))
    assert gate_fail["ok"] is False and gate_fail["verdict"] == "FAIL"

    enc = json.loads(tools["backplane_enclosure"].fn(path=str(proj), out="solid-job/design.json"))
    assert enc["ok"] is True and enc["outer_mm"] == [47.8, 31.8, 14.0]
    assert (work / "solid-job" / "design.json").is_file()

    # Path outside home and cwd is refused
    outside = tmp_path / "outside-proj"
    outside.mkdir()
    with pytest.raises(Exception, match="outside your home folder"):
        tools["backplane_inspect"].fn(path=str(outside))

    # Traversal output path is refused
    with pytest.raises(Exception, match=r"\.\."):
        tools["backplane_enclosure"].fn(path=str(proj), out="../escape.json")


FAKE_BP = """import json, os, subprocess, sys, time
cmd = sys.argv[1]
if cmd == "sleep":
    child = subprocess.Popen(["sleep", "60"])
    open(os.environ["FAKE_PIDS"], "w").write(f"{os.getpid()} {child.pid}")
    time.sleep(60)
elif cmd == "env":
    print(json.dumps({"ok": True, "ask": sorted(k for k in os.environ if k.startswith("LOCAL_STUDIO_ASK"))}))
else:
    sys.exit(1)
"""


@pytest.fixture
def fake_bp(tmp_path, monkeypatch):
    pkg = tmp_path / "fake" / "gantrel_backplane"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "__main__.py").write_text(FAKE_BP)
    monkeypatch.setenv("PYTHONPATH", str(pkg.parent))
    monkeypatch.setenv("FAKE_PIDS", str(tmp_path / "pids"))
    return tmp_path / "pids"


def _gone(pid: int) -> bool:
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def test_backplane_call_past_timeout_kills_process_tree(fake_bp, monkeypatch):
    monkeypatch.setattr(server, "BACKPLANE_S", 1.0)
    with pytest.raises(Refused, match="took longer than 1 s"):
        server.backplane("sleep")
    assert all(_gone(int(pid)) for pid in fake_bp.read_text().split())


def test_backplane_child_gets_no_ask_variables_and_crash_is_error(fake_bp, monkeypatch):
    for k in ("LOCAL_STUDIO_ASK", "LOCAL_STUDIO_ASK_TOKEN", "LOCAL_STUDIO_ASK_PID"):
        monkeypatch.setenv(k, "secret")
    assert server.backplane("env") == {"ok": True, "ask": []}
    with pytest.raises(PrinterError, match="printed no result") as e:
        server.backplane("crash")
    assert not isinstance(e.value, Refused)
