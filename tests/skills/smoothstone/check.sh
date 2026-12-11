#!/usr/bin/env bash
# Exercise the pinned stone CLI in an empty folder. No printer, viewer or model needed.
set -euo pipefail
root="$(cd "$(dirname "$0")/../../.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
export STONE_OPEN=0 STONE_TIER=S
cd "$work"
mkdir guard hole
cd guard
stone go 'A 92 mm fan guard, honeycomb grille.' > log
grep -F 'size=92 style=honeycomb' log
grep -F '92.0 x 92.0 x 3.0 mm' log
test -s stone-job/fan_guard.stl
cd ../hole
if stone go 'A cover for the cable hole in my desk.' > log; then
    echo 'Missing diameter should stop the build' >&2
    exit 1
fi
grep -F 'Needs you:' log
test ! -e stone-job/grommet.stl
stone note 'I measured a round hole, 48.5 mm across with my calipers.'
stone go > resumed
grep -F 'hole_d=48.5' resumed
test -s stone-job/grommet.stl
grep -F 'stone go' "$root/skills/plugin/smoothstone/SKILL.md"
grep -F 'stone doctor answer' "$root/skills/plugin/smoothstone/tiers/S.md"
