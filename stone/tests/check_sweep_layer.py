"""Test the staged prefix with the BOSL2 directory from Stone 132a9d4.

Run python stone/tests/check_sweep_layer.py PATH_TO_BOSL2. Only the missing
SCAD files are taken from the donor, checked against the migration pin.
The active include path stays untouched. Retire this helper with the split.
"""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
LIB = HERE.parent / "vendor/BOSL2"
PIN = "acaed96030545cbc0cb936b4ea8c4aefe26ced4de33723c3bcfe3a123d21a374"


def check(donor, work):
    extras = {p.name: p.read_bytes() for p in sorted(donor.glob("*.scad"))
              if not (LIB / p.name).exists()}
    digest = hashlib.sha256()
    for name, data in extras.items():
        digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    if digest.hexdigest() != PIN:
        raise SystemExit("missing or changed BOSL2 donor files")
    lib = work / "vendor/BOSL2"
    lib.mkdir(parents=True)
    for source in LIB.glob("*.scad"):
        shutil.copyfile(source, lib / source.name)
    extras["skin.scad"] = (LIB / "skin.scad.part").read_bytes() + extras["skin.scad"][188645:]
    for name, data in extras.items():
        (lib / name).write_bytes(data)
    tests = work / "tests"
    tests.mkdir()
    names = sorted(HERE.glob("test_bosl2_sweep*.py"))
    for path in [HERE / "test_bosl2_data.py", *names]:
        shutil.copyfile(path, tests / path.name)
    (tests / "conftest.py").write_text(
        "import pytest, shutil\n@pytest.fixture\ndef openscad():\n"
        "    binary = shutil.which('openscad')\n    assert binary\n    return binary\n")
    subprocess.run([sys.executable, "-m", "pytest", "-q", *[p.name for p in names]],
                   cwd=tests, check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(sys.argv[1]), Path(folder))
