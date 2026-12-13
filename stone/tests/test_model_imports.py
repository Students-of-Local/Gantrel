"""Synthetic model archives, including repeated geometry and nested transforms."""
import json
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import pytest
import trimesh

from smoothstone import models


def archive(path, files):
    with ZipFile(path, "w", ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return path


def package(tmp_path, unit="millimeter", ref="1", index="2", instances=1):
    xml = f"""<model unit="{unit}"><resources>
    <object id="1"><mesh><vertices>
      <vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/><vertex x="0" y="2" z="0"/>
    </vertices><triangles><triangle v1="0" v2="1" v3="{index}"/></triangles></mesh></object>
    <object id="2"><components>
      <component objectid="{ref}" transform="1 0 0 0 1 0 0 0 1 3 0 0"/>
    </components></object></resources><build>
    <item objectid="1"/>{'<item objectid="2" transform="0 1 0 -1 0 0 0 0 1 0 0 4"/>'*instances}
    </build></model>"""
    return archive(tmp_path / "part.3mf", {"3D/3dmodel.model": xml})


def test_3mf_nested_units(tmp_path):
    m = models.load_mesh([package(tmp_path, unit="inch")])
    np.testing.assert_allclose(m.bounds, np.array([[-2, 0, 0], [1, 4, 4]]) * 25.4)


@pytest.mark.parametrize("bad", [{"ref": "9"}, {"ref": "2"}, {"index": "-1"}, {"index": "3"},
                                 {"index": "0"}, {"unit": "unknown"}])
def test_bad_3mf_is_not_partially_imported(tmp_path, bad):
    with pytest.raises(models.ModelsProblem):
        models.load_mesh([package(tmp_path, **bad)])


def gltf_files():
    box = trimesh.creation.box([.01, .02, .03])
    scene = trimesh.Scene()
    scene.add_geometry(box, transform=trimesh.transformations.translation_matrix([.02, 0, 0]))
    return scene.export(file_type="gltf")


def test_nested_gltf_buffers_and_transform(tmp_path):
    path = archive(tmp_path / "scene.zip", {"nested/"+k: v for k, v in gltf_files().items()})
    mesh = models.load_mesh([path])
    np.testing.assert_allclose(mesh.bounds, [[15, -10, -15], [25, 10, 15]], atol=.0001)


@pytest.mark.parametrize("suffix", ["3mf", "zip"])
def test_expansion_limit(tmp_path, monkeypatch, suffix):
    path = package(tmp_path) if suffix == "3mf" else archive(tmp_path / "scene.zip", gltf_files())
    monkeypatch.setattr(models, "MAX_UNPACKED", 128, raising=False)
    with pytest.raises(models.ModelsProblem, match="limit"):
        models.load_mesh([path])


@pytest.mark.parametrize("suffix", ["3mf", "glb"])
def test_instance_budget(tmp_path, monkeypatch, suffix):
    if suffix == "3mf":
        path = package(tmp_path, instances=20)
    else:
        scene = trimesh.Scene(trimesh.creation.box())
        for i in range(20):
            scene.graph.update(frame_to=str(i), geometry=next(iter(scene.geometry)), matrix=np.eye(4))
        path = tmp_path / "instances.glb"
        scene.export(path)
    monkeypatch.setattr(models, "MAX_INSTANCES", 10, raising=False)
    with pytest.raises(models.ModelsProblem, match="limit"):
        models.load_mesh([path])


@pytest.mark.parametrize("bad", ["cycle", "missing", "bad index", "missing buffer", "primitive expansion"])
def test_gltf_references(tmp_path, monkeypatch, bad):
    files = gltf_files()
    model = json.loads(files["model.gltf"])
    nodes = model["nodes"]
    node = next(i for i, n in enumerate(nodes) if "mesh" in n)
    if bad == "cycle":
        nodes[node]["children"] = [node]
    elif bad == "missing":
        nodes[node]["children"] = [len(nodes)]
    elif bad == "bad index":
        files["gltf_buffer_0.bin"] = (1000).to_bytes(4, "little") + files["gltf_buffer_0.bin"][4:]
    elif bad == "missing buffer":
        del files["gltf_buffer_1.bin"]
    else:
        model["meshes"][0]["primitives"] *= 10
        monkeypatch.setattr(models, "MAX_GEOMETRY", 100)
        monkeypatch.setattr(trimesh, "load_scene", lambda *a, **k: pytest.fail("decoded before limit"))
    files["model.gltf"] = json.dumps(model)
    with pytest.raises(models.ModelsProblem):
        models.load_mesh([archive(tmp_path / "bad.zip", files)])


def test_cumulative_geometry_and_member_limits(tmp_path, monkeypatch):
    path = package(tmp_path)
    monkeypatch.setattr(models, "MAX_GEOMETRY", 12)
    with pytest.raises(models.ModelsProblem, match="geometry limit"):
        models.load_mesh([path, path])
    monkeypatch.setattr(models, "MAX_MEMBERS", 0)
    with pytest.raises(models.ModelsProblem, match="members limit"):
        models.load_mesh([path])


def test_glb_scale_and_instances(tmp_path):
    scene = trimesh.Scene(trimesh.creation.box([.01]*3))
    scene.graph.update(frame_to="second", geometry=next(iter(scene.geometry)),
                       matrix=trimesh.transformations.translation_matrix([.03, 0, 0]))
    path = tmp_path / "part.glb"
    scene.export(path)
    mesh = models.load_mesh([path])
    assert mesh.body_count == 2
    np.testing.assert_allclose(mesh.extents, [40, 10, 10], atol=.0001)


def test_local_buffers_stay_in_model_directory(tmp_path):
    folder = tmp_path / "asset"
    folder.mkdir()
    files = gltf_files()
    for name, content in files.items():
        (folder / name).write_bytes(content)
    path = folder / "model.gltf"
    np.testing.assert_allclose(models.load_mesh([path]).extents, [10, 20, 30], atol=.0001)
    model = json.loads(path.read_text())
    name = model["buffers"][0]["uri"]
    (folder / name).rename(tmp_path / name)
    model["buffers"][0]["uri"] = "../" + name
    path.write_text(json.dumps(model))
    with pytest.raises(models.ModelsProblem, match="local"):
        models.load_mesh([path])


def test_archive_alias_read_once(tmp_path, monkeypatch):
    files = gltf_files()
    model = json.loads(files["model.gltf"])
    original = model["buffers"][0]
    model["buffers"].append(dict(original, uri="./" + original["uri"]))
    files["model.gltf"] = json.dumps(model)
    path = archive(tmp_path / "aliases.zip", files)
    read, reads = ZipFile.read, []

    def track(z, name):
        reads.append(name)
        return read(z, name)

    monkeypatch.setattr(ZipFile, "read", track)
    assert len(models.load_mesh([path]).faces) == 12
    assert reads.count(original["uri"]) == 1
