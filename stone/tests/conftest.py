"""OpenSCAD is required to check the vendored geometry."""
import shutil

import pytest


@pytest.fixture(scope="session")
def openscad():
    binary = shutil.which("openscad")
    assert binary, "OpenSCAD is required for the BOSL2 geometry tests"
    return binary
