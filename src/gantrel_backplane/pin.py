"""Pinned Backplane release (BackplaneWorks/Backplane, MIT license).

Bump only after checking the release tag, its SHA256SUMS, and running tests/backplane against the
new release. Each SHA256 is verified against SHA256SUMS in test_pinned_hashes_match_the_release_sums.
"""

from __future__ import annotations

VERSION = "0.17.1"
TAG = f"v{VERSION}"
TAG_COMMIT = "35db4b711ffd21be10ebaa133d2ba2290cfb3cd6"
RELEASE = f"https://github.com/BackplaneWorks/Backplane/releases/download/{TAG}"
SUMS = "SHA256SUMS"

# (system, machine) -> (release asset name, sha256 from SHA256SUMS)
FILES: dict[tuple[str, str], tuple[str, str]] = {
    ("linux", "x86_64"): (
        f"backplane-{TAG}-linux-x64-native.tar.gz",
        "c4b1d59f1517f10c11d73461e91a0cc6885942f3d701d9c592f8165a1607a8f9",
    ),
    ("linux", "aarch64"): (
        f"backplane-{TAG}-linux-arm64-native.tar.gz",
        "43c84182c847508b843a81b692785cb7e1371f6f4eecc3ad2606f0eff9600611",
    ),
    ("darwin", "aarch64"): (
        f"backplane-{TAG}-darwin-arm64-native.tar.gz",
        "e140dd9d67c8b6176c6c63dc1f1e7c920480fde337b5a59891b58959cca5a3a6",
    ),
    ("windows", "x86_64"): (
        f"backplane-{TAG}-windows-x64-native.zip",
        "f3d71185ed628c153c6f3e05d07323a9f643637d7428aba053a8f3f3a211e29b",
    ),
}
