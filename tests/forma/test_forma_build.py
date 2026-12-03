"""gantrel-forma build, unit normalization, measure, preview, and script/path safety."""

from __future__ import annotations

import io, json, shutil, struct, zipfile
from pathlib import Path

import pytest

from gantrel_forma import build, cli, units

DESIGNS = Path(__file__).parent / "designs"


def test_units_normalize_3mf_step_glb_svg():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("3D/3dmodel.model", '<model unit="meter"><resources/></model>')
    out_3mf = units.normalize_3mf_mm(buf.getvalue())
    with zipfile.ZipFile(io.BytesIO(out_3mf)) as z:
        assert 'unit="millimeter"' in z.read("3D/3dmodel.model").decode()

    step = "#9=(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT($,.METRE.));\n"
    assert "SI_UNIT(.MILLI.,.METRE.)" in units.normalize_step_mm(step)

    doc = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
                      "nodes": [{"mesh": 0, "name": "forma_mesh"}]}).encode()
    pad = (-len(doc)) % 4
    doc_p = doc + b" " * pad
    glb = struct.pack("<4sIIII", b"glTF", 2, 20 + len(doc_p), len(doc_p), 0x4E4F534A) + doc_p
    out_glb = units.normalize_glb_mm(glb)
    jlen = struct.unpack_from("<I", out_glb, 12)[0]
    parsed = json.loads(out_glb[20:20 + jlen])
    assert parsed["nodes"][0]["scale"] == [0.001, 0.001, 0.001]

    svg = '<text>80.000 m</text><text>SIZE: 80.000 x 40.000 x 5.000 m</text><text>VOL:  15307.6627 m^3</text>'
    norm = units.normalize_svg_mm(svg)
    assert ">80.00 mm</text>" in norm and "5.000 mm</text>" in norm and "15307.6627 mm^3" in norm


@pytest.mark.parametrize("bad", [
    'x = load("/etc/passwd")',
    'x = IMPORT("/etc/passwd")',
    'x = text3d("#") | add(load("/etc/passwd"))',
    "# only a comment\n",
])
def test_read_script_refuses_file_loaders_and_empty(tmp_path, bad):
    f = tmp_path / "bad.forma"
    f.write_text(bad)
    with pytest.raises(cli.Refused):
        build.read_script(f)


def test_build_exports_millimeter_parts_preview_blueprint_and_studio_state(forma):
    from gantrel_studio.server import Studio

    design = forma.work / "plate.forma"
    shutil.copy(DESIGNS / "plate.forma", design)
    code, out = forma("build", str(design), "--job", "plate-job")
    assert code == 0, out
    assert out["ok"] is True and out["genus"] == 5 and out["watertight"] is True
    assert out["size_mm"] == pytest.approx([80, 40, 5], abs=0.1)

    bdir = forma.work / "plate-job" / "build"
    with zipfile.ZipFile(bdir / "part.3mf") as z:
        assert 'unit="millimeter"' in z.read("3D/3dmodel.model").decode()
    assert "SI_UNIT(.MILLI.,.METRE.)" in (bdir / "part.step").read_text()
    glb = (bdir / "part.glb").read_bytes()
    jlen = struct.unpack_from("<I", glb, 12)[0]
    assert json.loads(glb[20:20 + jlen])["nodes"][0]["scale"] == [0.001, 0.001, 0.001]
    assert (bdir / "preview.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    svg = (bdir / "blueprint.svg").read_text()
    assert "80.00 mm</text>" in svg and " m</text>" not in svg

    state = Studio(forma.work / "plate-job").state()
    assert state["part"] and state["part"]["size_mm"] == pytest.approx([80, 40, 5], abs=0.1)
    assert state["check"]["passed"] is True


def test_build_enclosure_measure_preview_and_refusals(forma, tmp_path):
    for name, dims in (("enclosure.forma", [60, 40, 24]), ("bolt.forma", [18, 15.588, 16.6])):
        src = forma.work / name
        shutil.copy(DESIGNS / name, src)
        code, meas = forma("measure", str(src))
        assert code == 0 and meas["size_mm"] == pytest.approx(dims, abs=0.2), meas

    code, prev = forma("preview", str(forma.work / "enclosure.forma"), "--out", "enc.png", "--draw", "enc.svg")
    assert code == 0 and (forma.work / "enc.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert "60.00 mm</text>" in (forma.work / "enc.svg").read_text()

    code, bad = forma("build", str(forma.work / "enclosure.forma"), "--job", "../escape")
    assert code == 2 and "uses '..'" in bad["error"]
    away = tmp_path / "away"
    away.mkdir()
    (forma.work / "link").symlink_to(away)
    code, bad = forma("build", str(forma.work / "enclosure.forma"), "--job", "link")
    assert code == 2 and "goes through the symlink" in bad["error"]
    assert list(away.iterdir()) == []
