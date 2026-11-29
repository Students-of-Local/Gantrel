"""Pinned Backplane release (BackplaneWorks/Backplane, MIT license).

Bump only after checking the release tag, its SHA256SUMS, and running tests/backplane against the
new release. Each SHA256 is verified against SHA256SUMS in test_pinned_hashes_match_the_release_sums.
"""

from __future__ import annotations

VERSION = "0.16.4"
TAG = f"v{VERSION}"
TAG_COMMIT = "f3b6ca53f421eeb62ebac09c7f35b61348380a7d"
RELEASE = f"https://github.com/BackplaneWorks/Backplane/releases/download/{TAG}"
SUMS = "SHA256SUMS"

# (system, machine) -> (release asset name, sha256 from SHA256SUMS)
FILES: dict[tuple[str, str], tuple[str, str]] = {
    ("linux", "x86_64"): (
        f"backplane-{TAG}-linux-x64-native.tar.gz",
        "d3a00e3bdb8a2ed81d9501a72d5979b147889de64e5516aef79f67c4ede12f5f",
    ),
    ("linux", "aarch64"): (
        f"backplane-{TAG}-linux-arm64-native.tar.gz",
        "69baf64044ce643d348a7205719fd49897b158675172c48d82b1c9393c515a0d",
    ),
    ("darwin", "aarch64"): (
        f"backplane-{TAG}-darwin-arm64-native.tar.gz",
        "a8c8226515aed2f8e87eb463379514da21bfc1e2168422eff6b0a9c48a8aebbb",
    ),
    ("windows", "x86_64"): (
        f"backplane-{TAG}-windows-x64-native.zip",
        "fdcc08d94dc79d06ed53faf5045d719d11c9f882a13938ac47c0e36b7ba14ea2",
    ),
}
