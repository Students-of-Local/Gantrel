"""The /forma plugin command loads skills/plugin/forma/SKILL.md and its worked designs match the tested files."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "plugin" / "forma" / "SKILL.md"
DESIGNS = Path(__file__).parent / "designs"
WORKED = ("plate", "enclosure", "bolt")


def test_forma_command_loads_forma_skill():
    m = tomllib.loads((ROOT / "plugin.toml").read_text())
    cmds = {c["name"]: c for c in m["commands"]}
    assert cmds["forma"]["skill"] == "forma"
    assert re.search(r"^name: forma$", SKILL.read_text(), re.M)


def test_the_worked_designs_are_the_tested_ones():
    blocks = [b.strip() for b in re.findall(r"```forma\n(.*?)\n```", SKILL.read_text(), re.S)]
    expected = [(DESIGNS / f"{n}.forma").read_text().strip() for n in WORKED]
    assert blocks == expected
