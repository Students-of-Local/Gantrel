"""Slice 6a: the bill of materials and buy links for a product that passes its check."""

import copy
import csv
import io
import json
import os
import re

import pytest

from gantrel_parts import catalog, cli, export

from test_devices import SEED, _dev, _lib
from test_product import WEATHER, _prod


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
