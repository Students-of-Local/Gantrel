#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "$0")/../../.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
export STONE_OPEN=0 STONE_TIER=S
cd "$work"
stone go 'A 92 mm fan guard, honeycomb grille.' > log
grep -F 'size=92 style=honeycomb' log
grep -F '92.0 x 92.0 x 3.0 mm' log
before="$(sha256sum stone-job/fan_guard.stl)"
dir="$work/new project"
mkdir "$dir"
# Every call starts in the old project, as it would in a fresh shell.
if bash -ec 'cd "$1" && stone go "$2"' _ "$dir" 'A cover for the cable hole in my desk.' > hole; then
    echo 'Missing diameter should stop the build' >&2
    exit 1
fi
grep -F 'Needs you:' hole
test ! -e "$dir/stone-job/grommet.stl"
answer='I measured a round hole, 48.5 mm across with my calipers. Label: $5 "Sam"'
bash -ec 'cd "$1" && stone note "$2"' _ "$dir" "$answer" | grep -F "$answer"
bash -ec 'cd "$1" && stone go' _ "$dir" > resumed
grep -F 'hole_d=48.5' resumed
test -s "$dir/stone-job/grommet.stl"
test "$before" = "$(sha256sum stone-job/fan_guard.stl)"
skill="$root/skills/plugin/smoothstone"
for file in "$skill/SKILL.md" "$skill/tiers/S.md" "$skill/tiers/M.md"; do
    grep -Fq 'strength.md' "$file"
    grep -Fq 'dir=-y' "$file"
done
for phrase in 'one absolute working directory' 'stone note' 'stone go` without a request' 'stone doctor answer' 'replace the manual recipe steps'; do
    grep -Fq "$phrase" "$skill/tiers/S.md"
done
if grep -E 'stone (doctor|note).*"<[^>]+>"' "$skill/tiers/S.md"; then
    echo 'User text must stay literal' >&2
    exit 1
fi
