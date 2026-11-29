# Backplane hardware integration

[Backplane](https://github.com/BackplaneWorks/Backplane) is an MIT-licensed Rust workspace for
agentic hardware development (KiCad PCBs and schematics, `.fab.json` manufacturing specs, STEP
rendering, and mechanical CAD). `gantrel-backplane` integrates Backplane into Gantrel as a separate
program alongside SolidCraft (`gantrel-solid`) and smoothstone (`/gantrel`).

Pinned release: Backplane `v0.16.4`, commit `f3b6ca53f421eeb62ebac09c7f35b61348380a7d`. Platform
assets and SHA-256 digests live in `src/gantrel_backplane/pin.py` and are checked against the
release's `SHA256SUMS` in `tests/backplane/test_backplane_fetch.py`.

## Licensing boundary

Backplane itself is MIT-licensed. Its optional KiCad fork (`Backplane_KiCad`) retains KiCad's
GPL-3.0 license and is never linked or bundled by Gantrel; when KiCad is installed, Gantrel talks to
it or `backplane-hub` strictly as separate processes (see [STACK.md](STACK.md)).

## Install and doctor

    gantrel-backplane doctor [--json]

searches `GANTREL_BACKPLANE`, `PATH` (preferring the pinned `0.16.4` binary),
`~/.local/share/gantrel/backplane/0.16.4/`, `~/.local/share/backplane/CURRENT/`, and `PATH` at any
version. It also reports whether `backplane` (guard CLI) and `kicad-cli` are present. When
`backplane-hub` is missing, it prints the pinned archive URL and SHA-256 without installing
anything.

    gantrel-backplane fetch --yes

on Linux (`x86_64`, `aarch64`) and macOS (`aarch64`) downloads the pinned release tarball, verifies
its SHA-256 against both `pin.py` and the release's `SHA256SUMS`, unpacks only `backplane-hub` and
`backplane` into `~/.local/share/gantrel/backplane/0.16.4/`, and verifies `backplane-hub --version`.
It never runs `install.sh`, never asks for `sudo`, and never enables desktop telemetry. Without
`--yes` it exits 2 and downloads nothing.
