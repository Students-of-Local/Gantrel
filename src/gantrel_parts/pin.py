"""Pinned codepawl/kicad-3d-glb dataset (CC-BY-SA-4.0, KiCad kicad-packages3D).

Gantrel's repository stays MIT-licensed: none of the CC-BY-SA-4.0 GLB models or metadata rows are
vendored here. Instead, `gantrel-parts fetch --yes` downloads the pinned revision into the user's
local data directory and checks the metadata SHA-256 and each GLB's byte length and header.
"""

from __future__ import annotations

DATASET = "codepawl/kicad-3d-glb"
REVISION = "a0781948aa2016bf76cd04011dc1f7f6950d7b6a"
KICAD_UPSTREAM_COMMIT = "706ebf838bc436fbfd8ff19ad9da44e89574bc11"

BASE_URL = f"https://huggingface.co/datasets/{DATASET}/resolve/{REVISION}"
METADATA_FILE = "metadata.jsonl"
METADATA_SHA256 = "3943fe56ad80a88e7e3f4bb4a9bff14fdd7f57ab9e052c48241ff537614d5905"
METADATA_BYTES = 1763022
PART_COUNT = 1449

LICENSE = "CC-BY-SA-4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
ATTRIBUTION = (
    "KiCad 3D Model Library (https://gitlab.com/kicad/libraries/kicad-packages3D), "
    "KiCad Librarians and contributors, CC BY-SA 4.0; CC0 micro-PBR maps from ambientCG "
    "(Metal032, PaintedMetal009); packed as GLB by CodePawl "
    f"(https://huggingface.co/datasets/{DATASET} @ {REVISION[:12]})."
)

# Tier -> top-level directory inside the Hugging Face dataset repository.
TIER_PREFIX: dict[str, str] = {
    "engine": "engine",
    "web": "objects",
    "collision": "collision",
}
TIERS = tuple(TIER_PREFIX.keys())
MAX_GLB_BYTES = 64 * 1024 * 1024
