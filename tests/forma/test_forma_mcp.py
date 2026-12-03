"""forma_spec, forma_build, forma_measure, and forma_preview over real MCP stdio, plus safety checks."""

from __future__ import annotations

import base64, json, os, shutil, subprocess, sys, time
from pathlib import Path

import pytest

from gantrel_mcp import server
from gantrel_printer.errors import PrinterError, Refused

DESIGNS = Path(__file__).parent / "designs"


class Stdio:
    def __init__(self, cwd: Path, env: dict[str, str], log: Path):
        self._id = 0
        self._log = log.open("w")
        self.p = subprocess.Popen(
            [sys.executable, "-m", "gantrel_mcp"], cwd=cwd, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._log, text=True, bufsize=1,
        )

    def send(self, msg: dict) -> None:
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()

    def ask(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        self.send({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}})
        while True:
            line = self.p.stdout.readline()
            assert line, "gantrel-mcp exited"
            msg = json.loads(line)
            if msg.get("id") == self._id:
                return msg

    def call_raw(self, name: str, arguments: dict) -> tuple[bool, list[dict]]:
        r = self.ask("tools/call", {"name": name, "arguments": arguments})["result"]
        return bool(r.get("isError")), r["content"]

    def close(self) -> None:
        self.p.stdin.close()
        self.p.wait(timeout=10)
        self._log.close()


@pytest.fixture
def mcp(forma, tmp_path):
    s = Stdio(forma.work, forma.env, tmp_path / "mcp.log")
    assert s.ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                "clientInfo": {"name": "gantrel-tests", "version": "0"}})["result"]["serverInfo"]["name"] == "Gantrel"
    s.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    yield s
    s.close()


def test_forma_tools_over_stdio_build_measure_spec_and_preview_png(forma, mcp):
    tools = {t["name"] for t in mcp.ask("tools/list")["result"]["tools"]}
    assert {"forma_spec", "forma_build", "forma_measure", "forma_preview"} <= tools

    err, content = mcp.call_raw("forma_spec", {"gbnf": True})
    assert not err and "::=" in json.loads(content[0]["text"])["text"]

    design = forma.work / "plate.forma"
    shutil.copy(DESIGNS / "plate.forma", design)
    err, content = mcp.call_raw("forma_build", {"design": str(design), "job": "mcp-job"})
    assert not err, content
    built = json.loads(content[0]["text"])
    assert built["ok"] is True and built["genus"] == 5 and built["size_mm"] == pytest.approx([80, 40, 5], abs=0.1)

    err, content = mcp.call_raw("forma_measure", {"path": str(forma.work / "mcp-job" / "build" / "part.stl")})
    assert not err and json.loads(content[0]["text"])["size_mm"] == pytest.approx([80, 40, 5], abs=0.1)

    err, content = mcp.call_raw("forma_preview", {"path": str(design), "size": 256})
    assert not err and content[0]["type"] == "image" and content[0]["mimeType"] == "image/png"
    assert base64.b64decode(content[0]["data"])[:8] == b"\x89PNG\r\n\x1a\n"


def test_forma_mcp_refuses_escape_paths(forma, mcp, tmp_path):
    design = forma.work / "plate.forma"
    shutil.copy(DESIGNS / "plate.forma", design)
    err, content = mcp.call_raw("forma_build", {"design": str(design), "job": "../escape"})
    assert err and "uses '..'" in content[0]["text"]
    elsewhere = tmp_path / "elsewhere.forma"
    shutil.copy(DESIGNS / "plate.forma", elsewhere)
    err, content = mcp.call_raw("forma_preview", {"path": str(elsewhere)})
    assert err and "outside your home folder" in content[0]["text"]


FAKE = """import json, os, subprocess, sys, time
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
def fake_forma(tmp_path, monkeypatch):
    pkg = tmp_path / "fake" / "gantrel_forma"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "__main__.py").write_text(FAKE)
    monkeypatch.setenv("PYTHONPATH", str(pkg.parent))
    monkeypatch.setenv("FAKE_PIDS", str(tmp_path / "pids"))
    return tmp_path / "pids"


def test_forma_mcp_timeout_error_and_env_isolation(fake_forma, monkeypatch):
    for k in ("LOCAL_STUDIO_ASK", "LOCAL_STUDIO_ASK_TOKEN"):
        monkeypatch.setenv(k, "secret")
    assert server.forma("env") == {"ok": True, "ask": []}
    with pytest.raises(PrinterError, match="printed no result"):
        server.forma("crash")
    monkeypatch.setattr(server, "FORMA_S", 1.0)
    with pytest.raises(Refused, match="took longer than 1 s"):
        server.forma("sleep")
    for pid in fake_forma.read_text().split():
        for _ in range(30):
            try:
                os.kill(int(pid), 0)
                time.sleep(0.05)
            except ProcessLookupError:
                break
        else:
            pytest.fail(f"child process {pid} survived timeout")
