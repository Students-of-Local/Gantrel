"""Verify saved 3MF metadata and the cost of the recovered row registration."""
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import numpy as np
import pytest
import trimesh

from smoothstone import colors, paint


SETTINGS = "Metadata/model_settings.config"


def _project(path, name):
    box = trimesh.creation.box((10, 10, 10))
    filaments = np.where(box.face_normals[:, 2] > .5, 1, 2)
    assert colors.write_3mf(path, box.vertices, box.faces, filaments, name) == 2
    return filaments


def test_saved_object_and_part_names(tmp_path):
    name = 'Jack & Jill "test" <blue> Ω'
    out = tmp_path / "box.3mf"
    filaments = _project(out, name)
    with ZipFile(out) as archive:
        entries = {name: ET.fromstring(archive.read(name)) for name in archive.namelist()}
        settings = entries[SETTINGS]
    assert [n.attrib["value"] for n in settings.findall(".//metadata[@key='name']")] == [name, name]
    assert colors.check_3mf(out, len(filaments), 2, volume=1000) == []
    _, _, codes, main = colors.read_3mf(out)
    np.testing.assert_array_equal([colors.decode_paint(c) if c else main for c in codes], filaments)


def test_invalid_name_preserves_previous_project(tmp_path):
    out = tmp_path / "box.3mf"
    _project(out, "original")
    saved = out.read_bytes()
    with pytest.raises(ET.ParseError):
        _project(out, "invalid\x00name")
    assert out.read_bytes() == saved


@pytest.mark.parametrize("change", ["malformed", "missing", "conflicting"])
def test_invalid_settings_fail_readback(tmp_path, change):
    out = tmp_path / "box.3mf"
    filaments = _project(out, "plain")
    with ZipFile(out) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    root = ET.fromstring(files[SETTINGS])
    obj = root.find("object")
    if change == "missing":
        obj.remove(obj.find("metadata[@key='extruder']"))
    if change == "conflicting":
        obj.find("part/metadata[@key='extruder']").set("value", "1")
    files[SETTINGS] = ET.tostring(root) + (b"&" if change == "malformed" else b"")
    with ZipFile(out, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    assert colors.check_3mf(out, len(filaments), 2)


@pytest.mark.parametrize("reverse", [True, False])
def test_registration_charges_each_non_diagonal_step(reverse):
    a, b = np.array([0., 0., .015]), np.array([0., .015, 0.])
    if reverse:
        a, b = b, a
    path = paint._dtw(a, b, 2)
    i, j = path.T
    penalty = .01 * np.count_nonzero(np.diff(path, axis=0) == 0)
    # The last row costs .015. A detour to skip the middle mismatch costs .02.
    assert abs(a[i] - b[j]).sum() + penalty == pytest.approx(.03)


def test_small_merges_do_not_raise_threshold():
    from types import SimpleNamespace

    mesh = SimpleNamespace(faces=range(3), face_adjacency=np.array([[0, 1], [0, 2]]),
                           area_faces=[99.4995, .2, .3005], face_adjacency_edges=np.array([[0, 1], [0, 1]]),
                           vertices=np.array([[0, 0, 0], [1, 0, 0]]))
    a, b, c = colors.regions(mesh, np.arange(3), keep=2)
    assert a == b and c != a


def test_unrelated_temp_file(tmp_path):
    other = tmp_path / "box.3mf.tmp"
    other.write_bytes(b"mine")
    _project(tmp_path / "box.3mf", "box")
    assert other.read_bytes() == b"mine"
