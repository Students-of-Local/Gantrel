#!/usr/bin/env bash
set -euo pipefail

ref="${1:?usage: scripts/sync-smoothstone.sh <sha|ref>}"
repo_url="${SMOOTHSTONE_REPO:-https://github.com/Students-of-Local/smoothstone}"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dest="$root/skills/plugin/smoothstone"
preamble="$root/scripts/smoothstone-preamble.md"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

git clone --quiet "$repo_url" "$tmp/src"
git -C "$tmp/src" -c advice.detachedHead=false checkout --quiet "$ref"
sha="$(git -C "$tmp/src" rev-parse HEAD)"

# Build the new skill in a staging folder and swap it in only after every step passed,
# so a failed sync never leaves a half-synced skill behind.
stage="$tmp/stage"
mkdir -p "$stage"
cp -R "$tmp/src/skill/." "$stage/"

python3 - "$stage/SKILL.md" "$preamble" "$sha" <<'PY'
import sys
skill, preamble, sha = sys.argv[1:]
lines = open(skill, encoding="utf-8").read().splitlines(keepends=True)
block = open(preamble, encoding="utf-8").read().replace("@SHA@", sha).rstrip("\n") + "\n"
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
        body = header + "## Gantrel recipe builds" + "\n\n" + rules + "\n\n" + "## Rules for other workflows" + body
        body = body.replace("## Recipe steps", "## Manual recipe steps outside Gantrel")
    example = "stone strength load=3kg at=tip dir=down fixed=bottom"
    if example not in body:
        sys.exit("review updated strength guidance in " + name)
    body = body.replace(example, "read strength.md first, then stone strength (side-printed wall hook: dir=-y)")
    path.write_text(body, encoding="utf-8")
PYTHON

printf '%s\n%s\n' "$repo_url" "$sha" > "$stage/UPSTREAM"
rm -rf "$dest"
mkdir -p "$(dirname "$dest")"
mv "$stage" "$dest"
python3 - "$root/README.md" "$sha" <<'PYTHON'
from pathlib import Path
import re
import sys

path, sha = Path(sys.argv[1]), sys.argv[2]
prefix = r"(smoothstone(?:@|/(?:tree/)?)|Pinned smoothstone: `|smoothstone checkout )"
path.write_text(re.sub(prefix + r"[0-9a-f]{40}", lambda m: m[1] + sha, path.read_text(encoding="utf-8")), encoding="utf-8")
PYTHON
echo "smoothstone skill synced at $sha"
