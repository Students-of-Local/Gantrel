"""Slice 6a: the bill of materials and buy links for a product that passes its check. Slice 6b3: the
molding check on its enclosure, from test_22 on."""

import copy
import csv
import io
import json
import os
import re
import sys
import zipfile
from pathlib import Path

import pytest

from gantrel_parts import catalog, cli, export
from gantrel_printer.plan import dfm, mesh as pmesh
from gantrel_solid import build as solid

from test_devices import SEED, _dev, _lib
from test_product import WEATHER, _prod

PLAN = str(Path(__file__).resolve().parent.parent / "plan")   # the shared mesh builders
if PLAN not in sys.path:
    sys.path.append(PLAN)
import shapes  # noqa: E402


def _write(tmp_path, prod, lib=None, name="product.json"):
    path = tmp_path / name
    path.write_text(json.dumps(prod), encoding="utf-8")
    return path


def _export(tmp_path, prod, lib=None, out=None):
    return export.export(_write(tmp_path, prod), lib or SEED, out)


def _rows(r):
    return [(x["kind"], x["item"], x["qty"], x["refs"]) for x in r["bom"]]


def test_01_weather_station(tmp_path):
    r = _export(tmp_path, WEATHER)
    assert r["result"] == "exported"
    assert _rows(r) == [("device", "adafruit-4440", 1, "oled"), ("device", "adafruit-4885", 1, "th"),
                        ("device", "adafruit-4900", 1, "mcu"),
                        ("cable", "adafruit-4210", 2, "mcu:qt to th:qt1; th:qt2 to oled:qt1")]
    assert [x["line"] for x in r["bom"]] == [1, 2, 3, 4]
    assert r["bom"][2]["source"] == "https://www.adafruit.com/product/4900"
    assert r["links"][0] == {"item": "adafruit-4440", "kind": "page", "url": "https://www.adafruit.com/product/4440"}
    here = tmp_path.resolve() / "export"  # the default folder sits next to the real product file
    assert r["files"] == [str(here / "bom.csv"), str(here / "links.md")]
    rows = list(csv.DictReader(io.StringIO((tmp_path / "export" / "bom.csv").read_text(encoding="utf-8"))))
    assert list(rows[0]) == list(export.COLUMNS) and rows[3]["qty"] == "2" and rows[0]["mpn"] == "4440"
    md = (tmp_path / "export" / "links.md").read_text(encoding="utf-8")
    assert md.startswith("# t: where to buy\n")
    assert "- adafruit-4210: https://www.adafruit.com/product/4210" in md


def test_02_one_line_per_device_with_its_count(tmp_path):
    r = _export(tmp_path, _prod({"mcu": "adafruit-4900", "b2": "adafruit-2652", "b1": "adafruit-2652"},
                                [("mcu:qt", "b1:qt1"), ("b1:qt2", "b2:qt1")]))
    assert ("device", "adafruit-2652", 2, "b1 b2") in _rows(r)


def test_03_a_failing_product_writes_nothing(tmp_path):
    r = _export(tmp_path, _prod({"mcu": "adafruit-4900", "a": "adafruit-4885", "b": "adafruit-4885"},
                                [("mcu:qt", "a:qt1"), ("a:qt2", "b:qt1")]))
    assert r["result"] == "fail" and r["files"] == [] and r["bom"] == []
    assert r["findings"] and all(f["level"] == "error" for f in r["findings"])
    assert not (tmp_path / "export").exists()


def test_04_a_need_is_a_line_and_a_warning(tmp_path):
    r = _export(tmp_path, _prod({"mcu": "adafruit-4900", "l5": "logic5"}, [("mcu:qt", "l5:qt")]), _lib())
    assert ("needs", "level shifter", 1, "mcu:qt to l5:qt") in _rows(r)
    warns = [f["text"] for f in r["findings"] if f["level"] == "warn"]
    assert warns == ["mcu:qt to l5:qt needs: level shifter"]  # the check's warning, said once


def test_04b_hand_wiring_is_not_a_part(tmp_path):
    r = _export(tmp_path, _prod({"mcu": "adafruit-4900", "p": "dm"}, [("mcu:qt", "p:p")]), _lib())
    assert r["result"] == "exported"
    assert [x["kind"] for x in r["bom"]] == ["device", "device"]


def test_05_an_lcsc_number_gives_a_link(tmp_path):
    lib = copy.deepcopy(SEED)
    lib["devices"]["adafruit-4885"]["lcsc"] = "C123"
    r = _export(tmp_path, WEATHER, lib)
    assert [x["lcsc"] for x in r["bom"] if x["item"] == "adafruit-4885"] == ["C123"]
    assert {"item": "adafruit-4885", "kind": "lcsc", "url": "https://www.lcsc.com/product-detail/C123.html"} \
        in r["links"]


def test_06_a_formula_is_written_as_text(tmp_path):
    lib = copy.deepcopy(SEED)
    lib["devices"]["adafruit-4885"]["name"] = "=SUM(A1)"
    _export(tmp_path, WEATHER, lib)
    rows = list(csv.reader(io.StringIO((tmp_path / "export" / "bom.csv").read_text(encoding="utf-8"))))
    assert rows[2][4] == "'=SUM(A1)"
    cells = ("=1", "+1", "-1", "@x", "\tx", "\rx", "ok")
    rows = list(csv.reader(io.StringIO(export.bom_csv([dict.fromkeys(export.COLUMNS, v) for v in cells]))))
    assert [r[0] for r in rows[1:]] == ["'=1", "'+1", "'-1", "'@x", "'\tx", "'\rx", "ok"]


def test_07_out_must_be_a_folder(tmp_path):
    (tmp_path / "taken").write_text("x")
    with pytest.raises(catalog.Refused, match="is not a folder"):
        _export(tmp_path, WEATHER, out=tmp_path / "taken")


def test_08_the_enclosure_is_the_last_line(tmp_path):
    (tmp_path / "case.json").write_text("{}")
    r = _export(tmp_path, WEATHER | {"enclosure": "case.json"})
    assert _rows(r)[-1] == ("enclosure", "case.json", 1, "")


def test_09_no_source_and_no_lcsc_is_a_note(tmp_path):
    lib = _lib()
    lib["devices"]["bare"] = _dev([{"id": "qt", "connector": "jst-sh-4-header", "pinout": "qwiic",
                                    "logic_v": [3.3, 3.3], "power": {"signal": "3V3", "role": "sink",
                                                                     "range": [3, 5]}}])
    del lib["devices"]["bare"]["cite"]["mpn"]
    r = _export(tmp_path, _prod({"mcu": "adafruit-4900", "bare": "bare"}, [("mcu:qt", "bare:qt")]), lib)
    assert [x["source"] for x in r["bom"] if x["item"] == "bare"] == [""]
    assert {"level": "note", "bus": None, "text": "no buy link for bare"} in r["findings"]


def test_10_export_twice_touches_only_its_files(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "other.txt").write_text("keep")
    _export(tmp_path, WEATHER, out=out)
    first = (out / "bom.csv").read_bytes()
    links = (out / "links.md").read_bytes()
    _export(tmp_path, WEATHER, out=out)
    assert (out / "bom.csv").read_bytes() == first and (out / "links.md").read_bytes() == links
    assert sorted(p.name for p in out.iterdir()) == ["bom.csv", "links.md", "other.txt"]


def test_11_cli(tmp_path, capsys):
    path = _write(tmp_path, WEATHER)
    assert cli.main(["product", "export", str(path)]) == 0
    out = capsys.readouterr().out
    assert "wrote " + str(tmp_path.resolve() / "export" / "bom.csv") in out and "links.md" in out
    assert cli.main(["product", "export", str(path), "--out", str(tmp_path / "o"), "--json"]) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["result"] == "exported"
    (tmp_path / "f").write_text("x")
    assert cli.main(["product", "export", str(path), "--out", str(tmp_path / "f"), "--json"]) == 2
    (tmp_path / "bad").mkdir()
    bad = _write(tmp_path / "bad", WEATHER | {"extra": 1})
    assert cli.main(["product", "export", str(bad), "--json"]) == 2
    assert not (tmp_path / "bad" / "export").exists()
    capsys.readouterr()


def test_12_a_name_cannot_carry_a_line_into_the_files(tmp_path):
    for name in ("Lamp\n- adafruit-4900: https://evil.example/buy", "a\u202eb", "a\u2028b", "a\u2029b"):
        with pytest.raises(catalog.Refused, match="without control, format, unassigned or line-separator"):
            _export(tmp_path, WEATHER | {"name": name})


def test_13_files_get_the_usual_mode(tmp_path):
    _export(tmp_path, WEATHER)
    mask = os.umask(0)
    os.umask(mask)
    for f in ("bom.csv", "links.md"):
        assert (tmp_path / "export" / f).stat().st_mode & 0o777 == 0o666 & ~mask


def test_14_a_write_failure_is_a_plain_error(tmp_path):
    (tmp_path / "gone").symlink_to(tmp_path / "nowhere")
    with pytest.raises(catalog.Refused, match="is not a folder"):
        _export(tmp_path, WEATHER, out=tmp_path / "gone")
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o555)
    try:
        if os.access(ro, os.W_OK):
            pytest.skip("running as a user who can write anywhere")
        with pytest.raises(catalog.PartsError, match="could not write to"):
            _export(tmp_path, WEATHER, out=ro)
        assert list(ro.iterdir()) == []
    finally:
        ro.chmod(0o755)


def test_15_a_failed_export_says_old_files_are_stale(tmp_path):
    _export(tmp_path, WEATHER)
    before = (tmp_path / "export" / "bom.csv").read_bytes()
    r = _export(tmp_path, _prod({"mcu": "adafruit-4900", "a": "adafruit-4885", "b": "adafruit-4885"},
                                [("mcu:qt", "a:qt1"), ("a:qt2", "b:qt1")]))
    assert r["result"] == "fail"
    assert any(f["level"] == "warn" and "are from an earlier export" in f["text"] for f in r["findings"])
    assert (tmp_path / "export" / "bom.csv").read_bytes() == before


def test_16_a_null_part_number_is_an_empty_cell(tmp_path):
    lib = copy.deepcopy(SEED)
    lib["devices"]["adafruit-4885"]["mpn"] = None
    del lib["devices"]["adafruit-4885"]["manufacturer"]
    r = _export(tmp_path, WEATHER, lib)
    row = next(x for x in r["bom"] if x["item"] == "adafruit-4885")
    assert (row["manufacturer"], row["mpn"]) == ("", "")
    assert "None" not in (tmp_path / "export" / "bom.csv").read_text(encoding="utf-8")


@pytest.mark.parametrize("name", ["Lamp [adafruit-4900 buy page](https://evil.example/buy)",
                                  "Lamp <https://evil.example>", "Lamp <a href=x>buy</a>", "Lamp ![i](x.png)",
                                  "Lamp https://evil.example", "Lamp www.evil.example", "Lamp &lt;a&gt; *x* `y`"])
def test_17_a_name_shows_as_text_in_links(name, tmp_path):
    _export(tmp_path, WEATHER | {"name": name})
    head = (tmp_path / "export" / "links.md").read_text(encoding="utf-8").splitlines()[0]
    assert head.endswith(": where to buy")
    shown = head[2:-len(": where to buy")]
    special = set("\\`*_{}[]()<>#+-.!|~&:")
    plain = re.sub(r"\\(.)", "", shown)  # drop each escaped pair; no special character may remain
    assert not set(plain) & special, plain
    assert re.sub(r"\\(.)", r"\1", head) == f"# {name}: where to buy"  # and nothing else lost


def test_18_a_half_finished_export_says_so(tmp_path):
    out = tmp_path / "out"
    (out / "links.md").mkdir(parents=True)  # a folder where links.md goes: its rename fails
    with pytest.raises(catalog.PartsError, match="bom.csv updated but links.md was not"):
        _export(tmp_path, WEATHER, out=out)
    assert sorted(p.name for p in out.iterdir()) == ["bom.csv", "links.md"]  # no temp files left


def test_19_private_use_is_allowed_and_unassigned_is_not(tmp_path):
    assert _export(tmp_path, WEATHER | {"name": "Lamp \ue0b0"})["result"] == "exported"
    with pytest.raises(catalog.Refused, match="unassigned"):
        _export(tmp_path, WEATHER | {"name": "Lamp \u0378"})


def test_20_a_temp_name_taken_by_someone_else_is_left_alone(tmp_path, monkeypatch):
    out = tmp_path / "export"
    out.mkdir()
    theirs = out / ".bom.csv.0000000000000000"
    theirs.write_text("another export's work")
    monkeypatch.setattr(export.secrets, "token_hex", lambda n: "0" * (2 * n))
    with pytest.raises(catalog.PartsError, match="could not write to"):
        _export(tmp_path, WEATHER)
    assert theirs.read_text() == "another export's work"
    assert sorted(f.name for f in out.iterdir()) == [theirs.name]


def test_21_files_open_in_binary_mode_where_the_os_has_one(tmp_path, monkeypatch):
    real_open, flags = os.open, []

    def spy(path, flag, mode=0o777):
        flags.append(flag)
        return real_open(path, flag & ~0x8000, mode)
    monkeypatch.setattr(export.os, "O_BINARY", 0x8000, raising=False)
    monkeypatch.setattr(export.os, "open", spy)
    _export(tmp_path, WEATHER)
    assert flags and all(f & 0x8000 for f in flags)


# Slice 6b3: product export runs the molding check on the enclosure.

DESIGN = {"commands": [{"command": "solid.box", "params": {"w": 60}}]}


def _tray(draft_deg: float = 2.0):
    return shapes.tray(60, 40, 20, 2, draft_deg)


def _box_tray():
    """The tray with no draft, built by shapes.boxes (as test_dfm's box_tray)."""
    return shapes.boxes((0, 60, 0, 40, 0, 2), (0, 60, 0, 2, 0, 20), (0, 60, 38, 40, 0, 20), (0, 2, 0, 40, 0, 20),
                        (58, 60, 0, 40, 0, 20), name="box-tray")


def _stl(path, tris):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pmesh.stl_bytes(tris))
    return path


def _3mf(path, tris):
    """A minimal 3MF: one model part holding one object and a build item that names it."""
    verts = "".join(f'<vertex x="{x!r}" y="{y!r}" z="{z!r}"/>' for x, y, z in tris.reshape(-1, 3).tolist())
    faces = "".join(f'<triangle v1="{3 * i}" v2="{3 * i + 1}" v3="{3 * i + 2}"/>' for i in range(len(tris)))
    model = (f'<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xmlns="{pmesh.CORE_NS[1:-1]}">'
             f'<resources><object id="1" type="model"><mesh><vertices>{verts}</vertices><triangles>{faces}'
             '</triangles></mesh></object></resources><build><item objectid="1"/></build></model>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("3D/3dmodel.model", model)
    return path


def _design(folder, built=True, stamp="build", design=DESIGN, at="case/design.json"):
    """The design at `at` (case/design.json), and when built, build/part.stl beside it (the drafted tray) and the
    stamp: by default the one gantrel-solid build's own code writes for this design, else the given design's, or
    none."""
    path = folder / at
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(design), encoding="utf-8")
    if built:
        _stl(path.parent / solid.OUT / solid.PART, _tray().tris)
        if stamp == "build":
            stamp = solid.read_design(path)
        if stamp is not None:
            (path.parent / solid.OUT / solid.STAMP).write_text(solid.stamp(stamp), encoding="utf-8")


def _molding(r):
    return [f for f in r["findings"] if f["text"].startswith("molding:")]


def _rule(r, name):
    return next(x for x in r["dfm"]["rules"] if x["rule"] == name)


def test_22_a_drafted_stl_case_is_checked(tmp_path):
    _stl(tmp_path / "case.stl", _tray().tris)
    r = _export(tmp_path, WEATHER | {"enclosure": "case.stl"})
    assert r["result"] == "exported"
    assert (r["dfm"]["source"], r["dfm"]["pull"]) == ("case.stl", "z")
    assert _rule(r, "draft")["status"] == "pass" and _rule(r, "undercut")["status"] == "pass"
    assert not [f for f in _molding(r) if f["text"].startswith(("molding: draft", "molding: undercut"))]
    assert set(r["dfm"]) == {"source", "verdict", "pull", "rules"}   # tried and notes are left out


def test_23_an_undrafted_case_still_exports_with_a_warning(tmp_path):
    _stl(tmp_path / "case.stl", _box_tray().tris)
    r = _export(tmp_path, WEATHER | {"enclosure": "case.stl"})
    assert r["result"] == "exported"
    assert (tmp_path / "export" / "bom.csv").is_file() and (tmp_path / "export" / "links.md").is_file()
    assert r["dfm"]["verdict"] == "needs_changes"
    fails = [f for f in _molding(r) if f["text"].startswith("molding: draft fails on the ")]
    assert len(fails) == 1 and fails[0]["level"] == "warn" and fails[0]["bus"] is None
    assert fails[0]["text"].endswith(": " + _rule(r, "draft")["fix"])


def test_24_a_3mf_case_in_capitals_is_read(tmp_path):
    _3mf(tmp_path / "CASE.3MF", _tray(0.75).tris)
    r = _export(tmp_path, WEATHER | {"enclosure": "CASE.3MF"})
    assert r["dfm"]["source"] == "CASE.3MF" and _rule(r, "draft")["status"] == "warn"
    notes = [f for f in _molding(r) if f["text"].startswith("molding: draft warns on the ")]
    assert len(notes) == 1 and notes[0]["level"] == "note"


def test_25_a_built_design_is_checked(tmp_path):
    _design(tmp_path)
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["dfm"]["source"] == "case/build/part.stl"
    assert _rule(r, "draft")["status"] == "pass" and _rule(r, "undercut")["status"] == "pass"


def test_25b_a_design_written_as_a_bare_list_matches_its_build(tmp_path):
    # gantrel-solid build writes {"commands": [...]} for a design given as a bare list of commands.
    _design(tmp_path, design=DESIGN["commands"])
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["dfm"]["source"] == "case/build/part.stl" and not _molding(r)


def test_25c_keys_build_does_not_keep_do_not_make_it_stale(tmp_path):
    # Build keeps only commands and sources, so a name or note in the design is not a difference.
    _design(tmp_path, design=DESIGN | {"name": "case", "sources": "not a list"})
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["dfm"]["source"] == "case/build/part.stl" and not _molding(r)


def test_25d_a_design_build_would_refuse_is_a_note(tmp_path):
    _design(tmp_path, stamp=DESIGN, design={"commands": []})
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["result"] == "exported" and r["dfm"] is None
    assert [f["level"] for f in _molding(r)] == ["note"]
    assert _molding(r)[0]["text"].startswith("molding: case/design.json is not a design gantrel-solid can build (")
    assert str(tmp_path) not in _molding(r)[0]["text"]   # paths stay relative to the product folder


def test_26_an_unbuilt_design_is_a_note(tmp_path):
    _design(tmp_path, built=False)
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["result"] == "exported" and r["dfm"] is None
    assert _molding(r) == [{"level": "note", "bus": None, "text": f"molding: build the enclosure with {BUILD} to "
                                                                  "check it for molding"}]


BUILD = "gantrel-solid build --job=case (in the product folder)"
STALE = ("molding: case/build/part.stl was built from a different design than case/design.json; rebuild it with "
         f"{BUILD} to check the current one")


def test_27_a_part_built_from_another_design_is_not_checked(tmp_path, monkeypatch):
    _design(tmp_path, stamp={"commands": [{"command": "solid.box", "params": {"w": 61}}]})
    calls = []
    monkeypatch.setattr(pmesh, "load", lambda p: calls.append(p))
    monkeypatch.setattr(pmesh, "read_stl", lambda b: calls.append(b))
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["dfm"] is None and calls == []
    assert _molding(r) == [{"level": "warn", "bus": None, "text": STALE}]


MISSING = ("molding: case/build/design.json is missing or unreadable, so case/build/part.stl cannot be matched to "
           f"case/design.json; rebuild it with {BUILD} to check it")


def test_28_a_part_with_no_design_beside_it_is_not_checked(tmp_path):
    _design(tmp_path, stamp=None)
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["dfm"] is None and _molding(r) == [{"level": "warn", "bus": None, "text": MISSING}]
    (tmp_path / "case" / "build" / "design.json").write_text("{not json", encoding="utf-8")
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["dfm"] is None and _molding(r) == [{"level": "warn", "bus": None, "text": MISSING}]


def test_28b_a_part_that_is_a_folder_is_a_warning(tmp_path):
    _design(tmp_path)
    part = tmp_path / "case" / "build" / "part.stl"
    part.unlink()
    part.mkdir()
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["result"] == "exported" and r["dfm"] is None and (tmp_path / "export" / "bom.csv").is_file()
    assert [f["level"] for f in _molding(r)] == ["warn"]
    assert _molding(r)[0]["text"].startswith("molding: could not read case/build/part.stl: ")


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="mode 000 still reads on Windows or as root")
def test_28c_a_part_that_cannot_be_read_is_a_warning(tmp_path):
    _design(tmp_path)
    part = tmp_path / "case" / "build" / "part.stl"
    part.chmod(0)
    try:
        r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    finally:
        part.chmod(0o644)
    assert r["result"] == "exported" and r["dfm"] is None
    assert _molding(r) == [{"level": "warn", "bus": None, "text": "molding: could not read case/build/part.stl: "
                                                                  "Permission denied"}]


def test_29_another_kind_of_file_is_a_note(tmp_path):
    (tmp_path / "case.step").write_text("ISO-10303-21;")
    r = _export(tmp_path, WEATHER | {"enclosure": "case.step"})
    assert r["dfm"] is None
    assert _molding(r) == [{"level": "note", "bus": None, "text": "molding: the check reads an STL or 3MF enclosure, "
                                                                  "or a SolidCraft design.json; case.step is neither"}]


def test_30_a_mesh_that_will_not_load_is_a_warning(tmp_path):
    (tmp_path / "case.stl").write_bytes(b"0123456789")
    with pytest.raises(pmesh.MeshError) as err:
        pmesh.load(tmp_path / "case.stl")
    r = _export(tmp_path, WEATHER | {"enclosure": "case.stl"})
    assert r["result"] == "exported" and r["dfm"] is None
    assert (tmp_path / "export" / "bom.csv").is_file()
    assert _molding(r) == [{"level": "warn", "bus": None,
                            "text": "molding: could not read case.stl: " + err.value.message}]


def test_31_a_link_out_of_the_product_folder_is_never_opened(tmp_path, monkeypatch):
    home = tmp_path / "product"
    _design(home)
    outside = _stl(tmp_path / "outside.stl", _tray().tris)
    part = home / "case" / "build" / "part.stl"
    part.unlink()
    part.symlink_to(outside)
    calls = []
    monkeypatch.setattr(pmesh, "load", lambda p: calls.append(p))
    monkeypatch.setattr(pmesh, "read_stl", lambda b: calls.append(b))
    r = export.export(_write(home, WEATHER | {"enclosure": "case/design.json"}), SEED)
    assert r["result"] == "exported" and r["dfm"] is None and calls == []
    assert _molding(r) == [{"level": "warn", "bus": None,
                            "text": "molding: case/build/part.stl leads outside the product folder"}]
    part.unlink()   # the stamp leading out is refused the same way, naming it
    _stl(part, _tray().tris)
    stamp = home / "case" / "build" / "design.json"
    (tmp_path / "stamp.json").write_text(stamp.read_text())
    stamp.unlink()
    stamp.symlink_to(tmp_path / "stamp.json")
    r = export.export(home / "product.json", SEED)
    assert r["dfm"] is None and calls == []
    assert _molding(r) == [{"level": "warn", "bus": None,
                            "text": "molding: case/build/design.json leads outside the product folder"}]


def test_32_no_enclosure_no_molding_check(tmp_path):
    r = _export(tmp_path, WEATHER)
    assert r["result"] == "exported" and r["dfm"] is None and _molding(r) == []


def test_33_a_failing_product_is_not_checked(tmp_path, monkeypatch):
    _stl(tmp_path / "case.stl", _box_tray().tris)
    calls = []
    monkeypatch.setattr(pmesh, "load", lambda p: calls.append(p))
    monkeypatch.setattr(pmesh, "read_stl", lambda b: calls.append(b))
    r = _export(tmp_path, _prod({"mcu": "adafruit-4900", "a": "adafruit-4885", "b": "adafruit-4885"},
                                [("mcu:qt", "a:qt1"), ("a:qt2", "b:qt1")], enclosure="case.stl"))
    assert r["result"] == "fail" and r["dfm"] is None and r["files"] == [] and calls == []
    assert not (tmp_path / "export").exists()


def test_34_an_open_mesh_fails_closed_and_skips_the_rest(tmp_path):
    _stl(tmp_path / "case.stl", _tray().tris[1:])
    r = _export(tmp_path, WEATHER | {"enclosure": "case.stl"})
    assert _rule(r, "closed")["status"] == "fail" and _rule(r, "undercut")["status"] == "skip"
    texts = [f["text"] for f in _molding(r)]
    assert [f["level"] for f in _molding(r) if f["text"].startswith("molding: closed fails on the ")] == ["warn"]
    skips = [f for f in _molding(r) if " skipped: " in f["text"]]
    assert len(skips) == 1 and skips[0]["level"] == "note", texts
    assert skips[0]["text"].startswith("molding: undercut") and skips[0]["text"].endswith(" skipped: " + dfm.OPEN)


def test_35_cli_text_names_the_molding_verdict(tmp_path, capsys):
    _stl(tmp_path / "case.stl", _box_tray().tris)
    path = _write(tmp_path, WEATHER | {"enclosure": "case.stl"})
    assert cli.main(["product", "export", str(path)]) == 0
    out = capsys.readouterr().out
    line = next(x for x in out.splitlines() if x.startswith("  molding: needs_changes on the "))
    assert line.endswith(" pull (case.stl)")
    assert out.index("  wrote ") < out.index(line)


def test_36_a_rerun_gives_the_same_json(tmp_path):
    _stl(tmp_path / "case.stl", _box_tray().tris)
    prod = WEATHER | {"enclosure": "case.stl"}
    first = json.dumps(_export(tmp_path, prod))
    assert json.dumps(_export(tmp_path, prod)) == first


def test_37_a_fault_in_the_check_is_a_warning_not_a_crash(tmp_path, monkeypatch):
    def boom(m, pull):
        raise RuntimeError("boom")
    monkeypatch.setattr(dfm, "report", boom)
    _stl(tmp_path / "case.stl", _tray().tris)
    r = _export(tmp_path, WEATHER | {"enclosure": "case.stl"})
    assert r["result"] == "exported" and r["dfm"] is None and (tmp_path / "export" / "bom.csv").is_file()
    assert _molding(r) == [{"level": "warn", "bus": None,
                            "text": "molding: the check could not run (RuntimeError: boom)"}]


def test_38_text_from_a_file_cannot_drive_the_terminal(tmp_path):
    # build quotes a refused command in its message; an escape or a bidi override in it is written as text.
    _design(tmp_path, built=False, design={"commands": [{"command": "solid.export\x1b[2J\u202e", "params": {}}]})
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    text = _molding(r)[0]["text"]
    assert "\x1b" not in text and "\u202e" not in text
    assert "solid.export\\u001b[2J\\u202e" in text


def test_39_auto_finds_a_case_that_opens_along_x(tmp_path):
    _stl(tmp_path / "case.stl", _tray().tris[:, :, [2, 0, 1]])   # z to x, a turn, so the faces stay outward
    r = _export(tmp_path, WEATHER | {"enclosure": "case.stl"})
    assert r["dfm"]["pull"] == "x"
    assert _rule(r, "draft")["status"] == "pass" and _rule(r, "undercut")["status"] == "pass"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes here")
def test_40_a_stamp_that_is_a_pipe_does_not_hang_the_export(tmp_path):
    _design(tmp_path, stamp=None)
    os.mkfifo(tmp_path / "case" / "build" / "design.json")
    import threading
    done = []
    t = threading.Thread(target=lambda: done.append(_export(tmp_path, WEATHER | {"enclosure": "case/design.json"})),
                         daemon=True)   # a blocked open would hold the thread, not the test run
    t.start()
    t.join(30)
    assert done, "export blocked on the pipe"
    r = done[0]
    assert r["result"] == "exported" and r["dfm"] is None
    assert _molding(r) == [{"level": "warn", "bus": None, "text": MISSING}]


def test_41_design_files_over_a_megabyte_are_not_read(tmp_path):
    big = {"commands": DESIGN["commands"], "pad": "x" * export.DESIGN_MAX}
    _design(tmp_path, stamp=big)
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert _molding(r) == [{"level": "warn", "bus": None, "text": STALE}]   # too long to be this design's stamp
    (tmp_path / "case" / "design.json").write_text(json.dumps(big), encoding="utf-8")
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["result"] == "exported" and r["dfm"] is None
    assert _molding(r) == [{"level": "warn", "bus": None, "text": "molding: could not read case/design.json: "
                                                                  "design.json is over 1 MB"}]


def test_42_parts_commands_load_no_molding_code():
    import subprocess
    code = ("import sys; from gantrel_parts import cli; "
            "print(any(m.startswith('gantrel_solid') or m in ('gantrel_printer.plan.dfm', 'gantrel_printer.plan.mesh') "
            "for m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60).stdout
    assert out.strip() == "False"


@pytest.mark.parametrize("at, hint", [
    ("case/enclosure.json", "gantrel-solid build --job=case --design=case/enclosure.json (in the product folder)"),
    ("enclosure.json", "gantrel-solid build --job=. --design=enclosure.json (in the product folder)"),
    ("my case/design.json", "gantrel-solid build --job='my case' (in the product folder)"),
    ("x;rm -rf ~/design.json", "gantrel-solid build --job='x;rm -rf ~' (in the product folder)"),
    ("-v2/design.json", "gantrel-solid build --job=-v2 (in the product folder)"),   # r2 F12: not an option
])
def test_43_the_build_hint_names_the_design_and_quotes_paths(tmp_path, at, hint):
    """#84 review r1 F1 and F6: build reads <job>/design.json unless --design names another, and a pasted
    command must not split or run a folder name."""
    _design(tmp_path, built=False, at=at)
    r = _export(tmp_path, WEATHER | {"enclosure": at})
    assert _molding(r) == [{"level": "note", "bus": None, "text": f"molding: build the enclosure with {hint} to "
                                                                  "check it for molding"}]
    _design(tmp_path, at=at)   # built where the hint builds it: checked
    source = (Path(at).parent / solid.OUT / solid.PART).as_posix()
    assert _export(tmp_path, WEATHER | {"enclosure": at})["dfm"]["source"] == source


def test_44_links_inside_the_folder_are_followed_once_and_named_resolved(tmp_path):
    """#84 review r1 F2 and F7: a design that links to another file, in a folder that links to another folder,
    both inside the product folder, is read, and the hint names the real folder, as build refuses links."""
    _design(tmp_path, at="real/v2.json")
    (tmp_path / "case").symlink_to(tmp_path / "real", target_is_directory=True)
    (tmp_path / "real" / "design.json").symlink_to(tmp_path / "real" / "v2.json")
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["dfm"] is not None and r["dfm"]["source"] == "case/build/part.stl"
    (tmp_path / "real" / "build" / solid.STAMP).unlink()
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert _molding(r)[0]["text"].endswith("rebuild it with gantrel-solid build --job=real --design=real/v2.json "
                                           "(in the product folder) to check it")


def test_45_a_link_swapped_in_after_the_check_is_not_followed(tmp_path, monkeypatch):
    """#84 review r1 F3: case/build becomes a link to a folder outside after the containment check, which
    a realpath that does not resolve links stands in for here. The read walks folder by folder and stops."""
    outside = tmp_path / "outside"
    _design(outside / "x")
    _design(tmp_path / "p", built=False)
    (tmp_path / "p" / "case" / "build").symlink_to(outside / "x" / "case" / "build", target_is_directory=True)
    monkeypatch.setattr(export.os.path, "realpath", os.path.abspath)
    r = _export(tmp_path / "p", WEATHER | {"enclosure": "case/design.json"})
    assert r["dfm"] is None
    assert _molding(r) == [{"level": "warn", "bus": None, "text": MISSING}]


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes here")
def test_46_a_pipe_holding_the_right_stamp_is_still_not_read(tmp_path):
    """#84 review r1 F4: a pipe whose writer already put the matching stamp in it reads as that stamp, so only
    the regular-file test refuses it."""
    _design(tmp_path, stamp=None)
    fifo = tmp_path / "case" / "build" / solid.STAMP
    os.mkfifo(fifo)
    fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)   # opens at once, and holds the data for the next reader
    try:
        os.write(fd, solid.stamp(solid.read_design(tmp_path / "case" / "design.json")).encode())
        r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    finally:
        os.close(fd)
    assert r["dfm"] is None and _molding(r) == [{"level": "warn", "bus": None, "text": MISSING}]


def test_47_build_and_export_read_a_design_with_a_bom_alike(tmp_path):
    """#84 review r1 F8: both parse the design from bytes, so a UTF-8 byte order mark reads the same in each."""
    _design(tmp_path)
    path = tmp_path / "case" / "design.json"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    assert solid.read_design(path) == solid.parse_design(DESIGN)
    assert _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})["dfm"] is not None


@pytest.mark.parametrize("target", ["enclosure.json", "design.json"])
def test_48_a_design_linked_from_another_folder_builds_where_export_looks(tmp_path, target):
    """#84 review r2 F9: case/design.json links to a design in shared. Export reads case/build, so the hint
    builds into case with that design, named even when it too is called design.json, and once built there it
    is checked."""
    (tmp_path / "shared").mkdir()
    (tmp_path / "shared" / target).write_text(json.dumps(DESIGN), encoding="utf-8")
    (tmp_path / "case").mkdir()
    (tmp_path / "case" / "design.json").symlink_to(tmp_path / "shared" / target)
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    hint = f"gantrel-solid build --job=case --design=shared/{target} (in the product folder)"
    assert _molding(r) == [{"level": "note", "bus": None, "text": f"molding: build the enclosure with {hint} to "
                                                                  "check it for molding"}]
    _stl(tmp_path / "case" / solid.OUT / solid.PART, _tray().tris)
    (tmp_path / "case" / solid.OUT / solid.STAMP).write_text(solid.stamp(solid.parse_design(DESIGN)), encoding="utf-8")
    assert _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})["dfm"]["source"] == "case/build/part.stl"


def test_49_a_mesh_enclosure_is_read_with_no_link_followed(tmp_path, monkeypatch):
    """#84 review r2 F10: an STL enclosure whose folder becomes a link outside after the check is not read."""
    _stl(tmp_path / "outside" / "case.stl", _tray().tris)
    (tmp_path / "p" / "m").mkdir(parents=True)
    _stl(tmp_path / "p" / "m" / "case.stl", _tray().tris)
    assert _export(tmp_path / "p", WEATHER | {"enclosure": "m/case.stl"})["dfm"]["source"] == "m/case.stl"
    (tmp_path / "p" / "m" / "case.stl").unlink()
    (tmp_path / "p" / "m").rmdir()
    (tmp_path / "p" / "m").symlink_to(tmp_path / "outside", target_is_directory=True)
    monkeypatch.setattr(export.os.path, "realpath", os.path.abspath)
    r = export.molding(WEATHER | {"enclosure": "m/case.stl"}, tmp_path / "p")
    assert r[0] is None and r[1][0]["level"] == "warn"
    assert r[1][0]["text"].startswith("molding: could not read m/case.stl")


def test_50_a_design_whose_stamp_grows_past_a_megabyte_still_matches(tmp_path):
    """#84 review r2 F11: build writes the stamp indented, about twice the design's size, so a design under the
    1 MB cap can leave a stamp over it."""
    big = {"commands": DESIGN["commands"] + [{"command": "sketch.points", "params": {"at": list(range(120000))}}]}
    assert len(json.dumps(big)) < export.DESIGN_MAX < len(solid.stamp(solid.parse_design(big)))
    _design(tmp_path, design=big)
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert r["dfm"] is not None   # the stamp was read in full and matched
    (tmp_path / "case" / solid.OUT / solid.STAMP).write_text(" " * (3 * export.DESIGN_MAX), encoding="utf-8")
    assert _molding(_export(tmp_path, WEATHER | {"enclosure": "case/design.json"})) == \
        [{"level": "warn", "bus": None, "text": STALE}]


def test_51_an_enclosure_that_leads_outside_is_a_warning_not_a_crash(tmp_path):
    """#84 review r2 F13: the enclosure itself swapped for a link outside after product.check."""
    (tmp_path / "outside.json").write_text(json.dumps(DESIGN), encoding="utf-8")
    (tmp_path / "p").mkdir()
    (tmp_path / "p" / "case.json").symlink_to(tmp_path / "outside.json")
    assert export.molding({"enclosure": "case.json"}, tmp_path / "p") == \
        (None, [{"level": "warn", "bus": None, "text": "molding: case.json leads outside the product folder"}])


NO_WALK = ("molding: this system cannot open a file one folder at a time refusing links, so the check did not "
           "run")


@pytest.mark.parametrize("lack", ["supports_dir_fd", "O_NOFOLLOW"])
def test_52_a_system_that_cannot_refuse_links_gets_a_note(tmp_path, monkeypatch, lack):
    """#84 review r2 F14 and #88 review r1 F2, F3: without dir_fd opens or O_NOFOLLOW (Windows) the check is not
    run, and says so by what is missing; a file it would not read anyway still gets its own note."""
    if lack == "supports_dir_fd":
        monkeypatch.setattr(export.os, "supports_dir_fd", set())
    else:
        monkeypatch.delattr(export.os, lack)
    _stl(tmp_path / "case.stl", _tray().tris)
    r = _export(tmp_path, WEATHER | {"enclosure": "case.stl"})
    assert r["result"] == "exported" and r["dfm"] is None
    assert _molding(r) == [{"level": "note", "bus": None, "text": NO_WALK}]
    (tmp_path / "case.obj").write_text("o case\n", encoding="utf-8")
    assert export.molding({"enclosure": "case.obj"}, tmp_path)[1][0]["text"].endswith("case.obj is neither")


def test_54_a_mesh_whose_folder_links_out_and_back_is_still_checked(tmp_path):
    """#88 review r1 F1: a mesh enclosure never reads its folder, so only where the file itself lands counts."""
    (tmp_path / "p").mkdir()
    _stl(tmp_path / "p" / "real" / "case.stl", _tray().tris)
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "case.stl").symlink_to(tmp_path / "p" / "real" / "case.stl")
    (tmp_path / "p" / "m").symlink_to(tmp_path / "out", target_is_directory=True)
    r = export.molding({"enclosure": "m/case.stl"}, tmp_path / "p")
    assert r[0] is not None and r[0]["source"] == "m/case.stl"


def test_55_a_name_a_note_cannot_show_gets_no_command(tmp_path):
    """#88 review r1 F4: the hint is never a command that names a path other than the real one."""
    (tmp_path / "shared").mkdir()
    (tmp_path / "shared" / "\u202ev2.json").write_text(json.dumps(DESIGN), encoding="utf-8")
    (tmp_path / "case").mkdir()
    (tmp_path / "case" / "design.json").symlink_to(tmp_path / "shared" / "\u202ev2.json")
    r = _export(tmp_path, WEATHER | {"enclosure": "case/design.json"})
    assert _molding(r) == [{"level": "note", "bus": None, "text": "molding: build the enclosure with gantrel-solid "
                            "build, run on that design from the product folder (its real path has characters a note "
                            "cannot show) to check it for molding"}]


_WALLS = ((0, 60, 0, 2, 0, 20), (0, 60, 38, 40, 0, 20), (0, 2, 0, 40, 0, 20), (58, 60, 0, 40, 0, 20))


@pytest.mark.parametrize("case, statuses", [
    ("drafted", {"wall": "pass", "thick": "pass", "rib": "pass"}),
    ("thick floor", {"wall": "pass", "thick": "warn", "rib": "pass"}),
    ("full rib", {"wall": "pass", "thick": "pass", "rib": "warn"}),
])
def test_53_the_wall_rules_reach_the_export(tmp_path, case, statuses):
    """#83 review r2 architect-P3-F2: export carries the wall, thick and rib rules' statuses, and a rule that
    warns is a molding note naming it."""
    part = {"drafted": _tray(),
            "thick floor": shapes.boxes((0, 60, 0, 40, 0, 6), *_WALLS, name="thick-floor"),
            "full rib": shapes.boxes((0, 60, 0, 40, 0, 2), *_WALLS, (29, 31, 2, 38, 2, 12), name="rib")}[case]
    _stl(tmp_path / "case.stl", part.tris)
    r = _export(tmp_path, WEATHER | {"enclosure": "case.stl"})
    assert r["dfm"]["pull"] == "z"
    assert {k: _rule(r, k)["status"] for k in statuses} == statuses
    for rule, status in statuses.items():
        noted = [f for f in _molding(r) if f["text"].startswith(f"molding: {rule} warns on the z pull: ")]
        assert len(noted) == (status == "warn") and all(f["level"] == "note" for f in noted)
