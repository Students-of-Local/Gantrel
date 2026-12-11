"""The one Forma release Gantrel pins (MIT). Hashes are verified before any file is unpacked."""

from __future__ import annotations

VERSION = "0.4.1"
COMMIT = "53bfeb4e4dca6708ec0ca78be89b53878d0b1d85"
REPO = "https://github.com/wrong-nebula/forma"
REGISTRY = "https://registry.npmjs.org/forma-3d/-"
TARBALL = f"forma-3d-{VERSION}.tgz"
SHA256 = "34c92b977fb0dfebd53d686a7439d94cc36bbb0005f9c1d281feaf1b77bc8a19"
REQUIRED_FILES = (
    "bin/forma.mjs",
    "lib/index.mjs",
    "wasm/forma.wasm",
    "grammar/forma_pipe.gbnf",
    "LICENSE",
)
