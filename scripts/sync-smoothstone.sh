#!/usr/bin/env bash
set -euo pipefail

if [[ $# -gt 1 || (${1:-} != "" && $1 != --check) ]]; then
  echo 'usage: scripts/sync-smoothstone.sh [--check]' >&2
  exit 2
fi
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dest="$root/skills/plugin/smoothstone"
preamble="$root/scripts/smoothstone-preamble.md"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# Build the new skill in a staging folder and swap it in only after every step passed,
# so a failed sync never leaves a half-synced skill behind.
stage="$tmp/stage"
mkdir -p "$stage"
cp -R "$root/stone/skill/." "$stage/"

python3 - "$stage/SKILL.md" "$preamble" <<'PY'
import sys
skill, preamble = sys.argv[1:]
lines = open(skill, encoding="utf-8").read().splitlines(keepends=True)
block = open(preamble, encoding="utf-8").read().rstrip("\n") + "\n"
heading = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
if heading is None:
    sys.exit("sync-smoothstone: no '# ' heading in SKILL.md to insert after")
lines[heading + 1:heading + 1] = ["\n", block]
open(skill, "w", encoding="utf-8").write("".join(lines))
PY

# Keep the plugin's recipe path consistent even when a model reads only the tier card.
python3 - "$stage" "$preamble" <<'PYTHON'
from pathlib import Path
import sys

root = Path(sys.argv[1])
rules = Path(sys.argv[2]).read_text(encoding="utf-8").split("For other tiers,")[0]
rules = rules[rules.index("Use one absolute"):].strip()
for name in ("SKILL.md", "tiers/S.md", "tiers/M.md"):
    path = root / name
    body = path.read_text(encoding="utf-8")
    for placeholder in ("their words", "their answer", "what worked", "name"):
        body = body.replace(f'"<{placeholder}>"', f"'<{placeholder}>'")
    if name == "tiers/S.md":
        header, body = body.split("## Rules", 1)
        rules = rules.replace("](../../../docs/", "](../../../../docs/")
        body = header + "## Gantrel recipe builds" + "\n\n" + rules + "\n\n" + "## Rules for other workflows" + body
        body = body.replace("## Recipe steps", "## Manual recipe steps outside Gantrel")
    example = "stone strength load=3kg at=tip dir=down fixed=bottom"
    if example not in body:
        sys.exit("review updated strength guidance in " + name)
    body = body.replace(example, "read strength.md first, then stone strength (side-printed wall hook: dir=-y)")
    path.write_text(body, encoding="utf-8")
PYTHON

if [[ ${1:-} == --check ]]; then
  diff -ru "$dest" "$stage"
else
  if [[ -d "$dest" ]]; then mv "$dest" "$tmp/previous"; fi
  if ! mv "$stage" "$dest"; then
    if [[ -d "$tmp/previous" ]]; then mv "$tmp/previous" "$dest"; fi
    exit 1
  fi
fi
