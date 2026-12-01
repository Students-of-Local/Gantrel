"""Device library: the seed file and its citation checks (SPEC slice 4a cases 1, 13 and 14)."""

from __future__ import annotations

import copy

import pytest

from gantrel_parts import catalog, devices

SEED = devices.load()


def test_01_seed_loads():
    assert sorted(SEED["devices"]) == ["adafruit-4440", "adafruit-4885", "adafruit-4900"]
    assert list(SEED["cables"]) == ["adafruit-4210"] and len(SEED["mates"]) == 1


def _break(fn):
    lib = copy.deepcopy(SEED)
    fn(lib)
    return lib


SHT = "adafruit-4885"
BREAKS = [
    (lambda lib: lib["devices"][SHT]["cite"].pop("chip"), "devices.adafruit-4885: chip: no cite"),
    (lambda lib: lib["devices"][SHT]["cite"].update(chip="nope"), "chip: cites unknown source 'nope'"),
    (lambda lib: lib["sources"].update(x="http://example.com"), "sources.x: url: must be https"),
    (lambda lib: lib["devices"][SHT]["ports"][0].update(connector="zzz"), "ports.qt1.connector: unknown connector"),
    (lambda lib: lib["pinouts"]["qwiic"]["pins"].pop("4"), "ports.qt1.pinout: 3 pins on a 4-pin connector"),
    (lambda lib: lib["mates"][0]["wires"].__setitem__(3, ["4", "9"]), "pin '9' is not on jst-sh-4-housing"),
    (lambda lib: lib["devices"][SHT]["ports"][0].update(logic_v=[5, 3]), "ports.qt1.logic_v: lo 5 > hi 3"),
    (lambda lib: lib["devices"][SHT]["ports"][0].update(i2c_addresses=["0x80"]), "'0x80' is not a 7-bit address"),
    (lambda lib: lib["connectors"]["jst-sh-4-header"]["parts"][0].update(lcsc="160404"), "parts[0].lcsc"),
    (lambda lib: lib["devices"][SHT]["cite"].update(colour="t"), "cite.colour: names no field"),
    (lambda lib: lib["devices"][SHT]["cite"].update(chip=[]), "devices.adafruit-4885: chip: no cite"),
    (lambda lib: lib["devices"][SHT]["ports"][0].update(i2c_address=["0x3C"]), "ports.qt1.i2c_address: no cite"),
    (lambda lib: lib["devices"][SHT]["ports"][0].update(i2c_addresses=["0xZZ"]), "'0xZZ' is not a 7-bit address"),
    (lambda lib: lib["devices"][SHT]["ports"][0]["power"].update(role="boost"), "role must be source or sink"),
    (lambda lib: lib["devices"][SHT]["ports"][0]["power"].update(signal="SDA"), "must be a power pin"),
    (lambda lib: lib["devices"][SHT]["ports"][0]["power"].update(range=[3.3]), "ports.qt1.power: must be [lo, hi]"),
    (lambda lib: lib["devices"]["adafruit-4900"]["ports"][0]["power"].pop("v"), "a source gives v"),
    (lambda lib: lib["devices"][SHT]["ports"][1].update(id="qt1"), "ports: duplicate port id"),
    (lambda lib: lib["devices"][SHT]["ports"][0].update(pinout="zzz"), "ports.qt1.pinout: unknown pinout"),
    (lambda lib: lib["devices"][SHT]["ports"][0].pop("connector"), "ports.qt1: connector: missing"),
    (lambda lib: lib["devices"][SHT].update(kind="robot"), "kind: must be one of"),
    (lambda lib: lib["devices"][SHT].update(datasheet="nope"), "datasheet: must name a source key"),
    (lambda lib: lib["devices"][SHT].update(model_id="bad id!"), "model_id: not a kicad-3d-glb id"),
    (lambda lib: lib["devices"]["adafruit-4440"].update(size_mm=[35.0, 20.0]), "size_mm: must be [short, long]"),
    (lambda lib: lib["pinouts"]["qwiic"]["pins"].update({"4": "SCK2"}), "unknown signals ['SCK2']"),
    (lambda lib: lib["connectors"]["jst-sh-4-header"].update(pins=True), "pins: must be a positive count"),
    (lambda lib: lib["connectors"]["jst-sh-4-header"].update(gender="male"), "gender: must be one of"),
    (lambda lib: lib["connectors"]["jst-sh-4-header"].update(rated_a="1A"), "rated_a: must be a positive number"),
    (lambda lib: lib["connectors"]["jst-sh-4-header"]["parts"][0].update(lcsc="C\u0661\u0666"), "parts[0].lcsc"),
    (lambda lib: lib["mates"][0]["wires"].append(["1", "2"]), "pin '1' on jst-sh-4-header has two wires"),
    (lambda lib: lib["cables"]["adafruit-4210"].update(ends=["jst-sh-4-housing"]), "ends: must name two known"),
    (lambda lib: lib.pop("cables"), "top level: cables: missing"),
]


@pytest.mark.parametrize("fn,msg", BREAKS)
def test_13_breaks_are_refused(fn, msg):
    with pytest.raises(catalog.Refused) as e:
        devices.validate(_break(fn))
    assert msg in str(e.value)


def test_13_duplicate_id_is_refused(tmp_path):
    text = devices.DATA.read_text()
    p = tmp_path / "devices.json"
    p.write_text(text.replace('"devices": {', '"devices": {"adafruit-4900": {}, ', 1))
    with pytest.raises(catalog.Refused, match="duplicate key 'adafruit-4900'"):
        devices.load(p)


def test_13_truncated_file_is_refused(tmp_path):
    p = tmp_path / "devices.json"
    p.write_text(devices.DATA.read_text()[:500])
    with pytest.raises(catalog.Refused, match="not valid JSON"):
        devices.load(p)


def test_14_model_id_needs_no_cite():
    lib = _break(lambda lib: lib["connectors"]["jst-sh-4-header"].update(model_id="Connector_JST_SH_4"))
    devices.validate(lib)


def test_14_model_ids_exist_in_the_catalog():
    ids = [x.get("model_id") for group in ("connectors", "devices") for x in SEED[group].values()]
    ids = [i for i in ids if i]
    if not ids:
        pytest.skip("no seed device has a kicad-3d-glb model yet")
    try:
        known = {row["id"] for row in catalog.load_catalog()}
    except catalog.PartsError:
        pytest.skip("kicad-3d catalog not cached")
    assert set(ids) <= known
