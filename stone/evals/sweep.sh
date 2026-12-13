#!/bin/sh
# evals/sweep.sh <spec dir> <out dir> [seeds]: every spec x condition x seed, 4 at a time
set -eu
dir=$1; out=$2; seeds=${3:-"1 2 3 4 5"}
for spec in "$dir"/*.json; do for seed in $seeds; do
  printf '%s\0%s\0%s\0%s\0' "$spec" "$seed" none ""
  printf '%s\0%s\0%s\0%s\0' "$spec" "$seed" S ""
  printf '%s\0%s\0%s\0%s\0' "$spec" "$seed" S 3
done; done | xargs -0 -P4 -n4 sh -c '
  out=$1; spec=$2; seed=$3; card=$4; compact=$5
  set -- uv run python evals/run.py "$spec" --seed "$seed" --card "$card"
  if [ -n "$compact" ]; then set -- "$@" --compact-at "$compact"; fi
  set -- "$@" --out "$out"
  "$@" > /dev/null 2>&1 || printf "FAILED %s --seed %s --card %s%s\n" "$spec" "$seed" "$card" "${compact:+ --compact-at $compact}"
' _ "$out"
uv run python evals/summary.py "$out"
