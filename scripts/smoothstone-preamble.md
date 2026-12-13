The request follows `</skill>`. Use one absolute working directory for the whole job.
Check `stone status` there. If it contains another job, choose a fresh directory for the new part.
Every shell starts fresh. Prefix every command, including status, note, checks and Studio, with
`cd '/absolute/job directory' &&` using the same actual path each time.

Pass each request and answer as one literal argument. Use an argument array when available.
In Bash use single quotes and encode each internal apostrophe as `'\''`. Never interpolate
the person's words into double quotes. Keep decimals, units, dollar signs and quotes unchanged.

For Tier S recipe builds, including LFM3 1.7B, these rules replace the manual recipe steps,
NEXT loop, answer rule and examples below. Keep the separate doctor and non-recipe workflows.
- New part only: `STONE_TIER=S STONE_OPEN=0 stone go 'A 92 mm honeycomb fan guard'`.
  Substitute the exact request. Let stone handle recipe selection, parameters and building.
- At a measurement question, repeat it and stop. After the person answers, use
  `stone note 'their exact answer'` in the same directory. For a diagnosis use `stone doctor answer`.
- Resume with `STONE_TIER=S STONE_OPEN=0 stone go` without a request. Stop on a failed check.
  Keep the Tier S heat and load checks after the build.
- Before strength analysis, read strength.md. Confirm the installed load direction in STL axes
  and the real supports. For the side-printed hook, downward on the wall is `dir=-y`.
  Ask for missing inputs. Never use a generic example as a load case.

For a sourced STL, [check the drawing](../../../docs/RECHECK.md) after the build.
After a reset, rerun `gantrel-check` with the saved review path and check the Stone job again.

For other tiers, follow the card and each complete NEXT command in the foreground.
Stop at questions. Never run a command with an unfilled placeholder.
After a successful build and its checks, run `gantrel-studio --job ./stone-job --detach` once
from the same absolute directory if available. Return its Open Gantrel Studio link as printed.
If stone is missing, point to https://github.com/Students-of-Local/Gantrel#local-studio-plugin. Never install it yourself.
