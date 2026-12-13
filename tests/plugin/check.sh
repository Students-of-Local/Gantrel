#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"

python3 - <<'PY'
import os, pathlib, re, sys, tomllib
m = tomllib.loads(pathlib.Path("plugin.toml").read_text())
allowed = {"id", "name", "version", "description", "skills", "prompts", "commands", "capabilities", "mcp"}
assert set(m) <= allowed, f"unknown keys: {set(m) - allowed}"
assert m["id"] == "gantrel", m["id"]
assert m["name"] == "Gantrel", m["name"]
assert re.fullmatch(r"\d+\.\d+\.\d+", m["version"]), m["version"]
assert m["description"].strip()
# The MCP server, and the ask-user grant its print_start card needs (docs/MCP.md). Nothing else.
assert m["capabilities"] == ["mcp-server", "ask-user"], m["capabilities"]
mcp = m["mcp"]
assert set(mcp) <= {"command", "args", "env"}, f"unknown [mcp] keys: {set(mcp) - {'command', 'args', 'env'}}"
assert mcp["command"] == "bin/gantrel-mcp", mcp["command"]
assert not mcp.get("env"), "[mcp] env would keep Local Studio from registering the ask variables"
cmd = pathlib.Path(mcp["command"])
assert cmd.is_file() and not cmd.is_symlink() and os.access(cmd, os.X_OK), f"{cmd} must be an executable file"
assert cmd.resolve().is_relative_to(pathlib.Path.cwd().resolve()), f"{cmd} must be inside the plugin"
launcher = cmd.read_text()
assert launcher.startswith("#!/bin/sh\n"), "the launcher is POSIX sh"
for need in ("UV_PROJECT_ENVIRONMENT=", "PYTHONDONTWRITEBYTECODE=1", "uv run --frozen --no-dev --project",
             "command -v uv"):
    assert need in launcher, f"launcher lacks {need}"
for shipped in ("pyproject.toml", "uv.lock", "src/gantrel_mcp/server.py", "docs/PRINTERS.md"):  # readme: the build reads it
    assert pathlib.Path(shipped).is_file(), f"the launcher needs {shipped}"
skills = pathlib.Path(m.get("skills", "skills"))
names = {}
for d in sorted(p for p in skills.iterdir() if p.is_dir()):
    f = d / "SKILL.md"
    assert f.is_file(), f"missing {f}"
    name = re.search(r"^name:\s*(\S+)", f.read_text(), re.M).group(1)
    names[name] = f
cmds = {c["name"]: c for c in m["commands"]}
assert cmds["gantrel"]["skill"] == "smoothstone", cmds
for c in cmds.values():
    assert c.get("skill") in names, f"command {c['name']}: missing skill {c.get('skill')}"
print(f"ok   plugin.toml: id gantrel, skills {sorted(names)}, commands {sorted('/' + n for n in cmds)}, "
      f"capabilities {m['capabilities']}, mcp {mcp['command']}")
PY

scripts/sync-smoothstone.sh --check
test -s stone/recipes/lib/refs/standards.json
test -s stone/src/smoothstone/cli.py
echo "ok   bundled stone skill matches its source"

python3 - <<'PY'
from pathlib import Path
import re

site = "https://dbaney.com/gantrel/"
landing = Path("docs/index.html").read_text()
assert f'rel="canonical" href="{site}"' in landing
assert f'http-equiv="refresh" content="0; url={site}"' in landing
assert f'<a href="{site}">' in landing and site in Path("README.md").read_text()
index = Path("llms.txt").read_text()
assert index == Path("docs/llms.txt").read_text()
links = re.findall(r"https://github.com/Students-of-Local/Gantrel/blob/main/([^)]+)", index)
assert "docs/agents.md" in links and "docs/setup/install.md" in links
for path in links:
    assert Path(path).is_file(), path
for card in (Path("skills/plugin/smoothstone/SKILL.md"), Path("skills/plugin/smoothstone/tiers/S.md")):
    guide = re.search(r"\]\(([^)]+/RECHECK.md)\)", card.read_text())
    assert guide and (card.parent / guide[1]).is_file(), card
print("ok   the old site points to Gantrel and setup links have repository targets")
PY
