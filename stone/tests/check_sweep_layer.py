"""Test staged sweeps and joinery with the BOSL2 directory from Stone 132a9d4.

Run python stone/tests/check_sweep_layer.py PATH_TO_BOSL2. Only the missing
SCAD files are taken from the donor, checked against the migration pin.
The active include path stays untouched. Retire this helper when the library and test fixtures land.
"""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
LIB = HERE.parent / "vendor/BOSL2"
PIN = "32a61841002c04aeb8a3953a1e1ad214245663df1fc6aea00297c1b09eacb0b9"


def check(donor, work):
    extras = {p.name: p.read_bytes() for p in sorted(donor.glob("*.scad"))
              if not (LIB / p.name).exists()}
    digest = hashlib.sha256()
    for name, data in extras.items():
        digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    if digest.hexdigest() != PIN:
        raise SystemExit("missing or changed BOSL2 donor files")
    # The second gear layer ends just before wolfrom_planetary. Complete it only
    # in the isolated test directory, using the pinned donor suffix.
    gears = extras.pop("gears.scad")
    boundary = 475779
    if not gears[boundary:].startswith(b"// Function: wolfrom_planetary()"):
        raise SystemExit("unexpected gear boundary")
    lib = work / "vendor/BOSL2"
    lib.mkdir(parents=True)
    for source in LIB.glob("*.scad"):
        shutil.copyfile(source, lib / source.name)
    prefix = (HERE.parent / "staging/gears.scad.part").read_bytes()
    (lib / "gears.scad").write_bytes(prefix + gears[boundary:])
    for name, data in extras.items():
        (lib / name).write_bytes(data)
    tests = work / "tests"
    tests.mkdir()
    names = [*sorted(HERE.glob("test_bosl2_sweep*.py")), *sorted(HERE.glob("test_bosl2_joinery*.py"))]
    names.extend(sorted(HERE.glob("test_bosl2_partition*.py")))
    names.extend(sorted(HERE.glob("test_bosl2_threads*.py")))
    names.extend(sorted(HERE.glob("test_bosl2_bearings*.py")))
    names.extend(sorted(HERE.glob("test_bosl2_gears*.py")))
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
