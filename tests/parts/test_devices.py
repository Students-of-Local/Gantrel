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
    (lambda lib: lib["mates"][0]["wires"].append(["1", "9"]), "mates[0]: wires: pin '9' is not on jst-sh-4-housing"),
    (lambda lib: lib["devices"][SHT]["ports"][0].update(logic_v=[5, 3]), "ports.qt1.logic_v: lo 5 > hi 3"),
    (lambda lib: lib["devices"][SHT]["ports"][0].update(i2c_addresses=["0x80"]), "'0x80' is not a 7-bit address"),
    (lambda lib: lib["connectors"]["jst-sh-4-header"]["parts"][0].update(lcsc="160404"), "parts[0].lcsc"),
    (lambda lib: lib["devices"][SHT]["cite"].update(colour="t"), "cite.colour: names no field"),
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


def test_14_model_ids_exist_in_the_catalog():
    ids = [x.get("model_id") for group in ("connectors", "devices") for x in SEED[group].values()]
    ids = [i for i in ids if i]
    if not ids:
        return
    try:
        known = {row["id"] for row in catalog.load_catalog()}
    except catalog.PartsError:
        pytest.skip("kicad-3d catalog not cached")
    assert set(ids) <= known
