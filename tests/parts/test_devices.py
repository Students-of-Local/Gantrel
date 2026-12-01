"""Device library: the seed file, the citation checks, and compat (SPEC slice 4a cases 1 to 16)."""

from __future__ import annotations

import copy
import json

import pytest

from gantrel_parts import catalog, cli, devices

SEED = devices.load()


def _cite(obj: dict) -> dict:
    """Cite every fact in a fixture item to the test source."""
    obj["cite"] = {k: "t" for k, v in obj.items() if k not in devices.NOT_FACTS and v is not None}
    for p in obj.get("ports", []):
        obj["cite"] |= {f"ports.{p['id']}.{k}": "t" for k, v in p.items() if k != "id" and v is not None}
    return obj


def _dev(ports: list[dict], kind: str = "module") -> dict:
    full = [{"logic_v": None, "power": None, "i2c_addresses": None} | p for p in ports]
    return _cite({"name": "fixture", "kind": kind, "manufacturer": "Test", "mpn": "1", "lcsc": None, "chip": None,
                  "size_mm": None, "holes": None, "model_id": None, "datasheet": "t", "ports": full})


def _conn(gender: str, pins: int) -> dict:
    return _cite({"name": "fixture", "family": "test", "gender": gender, "pins": pins, "pitch_mm": 2.54,
                  "parts": [], "rated_a": None, "rated_v": None, "model_id": None})


def _straight(n: int) -> list[list[str]]:
    return [[str(i), str(i)] for i in range(1, n + 1)]


def _lib() -> dict:
    lib = copy.deepcopy(SEED)
    lib["sources"]["t"] = "https://example.com/t"
    qt = {"connector": "jst-sh-4-header", "pinout": "qwiic", "logic_v": [3.3, 3.3]}
    lib["connectors"] |= {"m2": _conn("header", 2), "f2": _conn("housing", 2), "u-h": _conn("header", 3),
                          "u-s": _conn("housing", 3), "pads-5": _conn("header", 5), "pads-3": _conn("header", 3),
                          "pads-2": _conn("header", 2)}
    lib["pinouts"] |= {"i2c2": _cite({"pins": {"1": "SDA", "2": "SCL"}}),
                       "uart": _cite({"pins": {"1": "GND", "2": "TX", "3": "RX"}}),
                       "usb": _cite({"pins": {"1": "GND", "2": "VBUS", "3": "D+", "4": "D-"}}),
                       "pads": _cite({"pins": {"1": "GND", "2": "3V3", "3": "SDA", "4": "SCL", "5": "TX"}}),
                       "qwiic-nc": _cite({"pins": {"1": "GND", "2": "3V3", "3": "SDA", "4": "NC"}}),
                       "uart-rev": _cite({"pins": {"1": "RX", "2": "TX", "3": "GND"}}),
                       "sda3": _cite({"pins": {"1": "GND", "2": "3V3", "3": "SDA"}}),
                       "pwr": _cite({"pins": {"1": "GND", "2": "5V"}})}
    lib["mates"] += [_cite({"a": "m2", "b": "f2", "wires": _straight(2)}),
                     _cite({"a": "u-h", "b": "u-s", "wires": _straight(3)})]
    lib["cables"] |= {
        "cross": _cite({"name": "x", "manufacturer": "Test", "mpn": "2", "lcsc": None, "length_mm": 100,
                        "ends": ["u-s", "u-s"], "wires": [["1", "1"], ["2", "3"], ["3", "2"]]}),
        "straight": _cite({"name": "s", "manufacturer": "Test", "mpn": "3", "lcsc": None, "length_mm": 100,
                           "ends": ["u-s", "u-s"], "wires": _straight(3)}),
        "cycle": _cite({"name": "c", "manufacturer": "Test", "mpn": "4", "lcsc": None, "length_mm": 100,
                        "ends": ["u-s", "u-s"], "wires": [["1", "2"], ["2", "3"], ["3", "1"]]})}
    lib["devices"] |= {
        "board2": _dev([qt | {"id": "qt", "power": {"signal": "3V3", "role": "source", "v": 3.3}}], "board"),
        "dm": _dev([{"id": "p", "connector": "m2", "pinout": "i2c2"}]),
        "df": _dev([{"id": "p", "connector": "f2", "pinout": "i2c2"}]),
        "five": _dev([qt | {"id": "qt", "logic_v": None, "power": {"signal": "3V3", "role": "sink", "range": [5, 5]}}]),
        "logic5": _dev([qt | {"id": "qt", "logic_v": [5, 5], "power": {"signal": "3V3", "role": "sink",
                                                                        "range": [3.3, 5]}}]),
        "ua": _dev([{"id": "u", "connector": "u-h", "pinout": "uart"}]),
        "ub": _dev([{"id": "u", "connector": "u-h", "pinout": "uart"}]),
        "usbdev": _dev([{"id": "usb", "connector": "jst-sh-4-header", "pinout": "usb"}]),
        "padsdev": _dev([{"id": "p", "connector": "pads-5", "pinout": "pads"}]),
        "ncscl": _dev([{"id": "qt", "connector": "jst-sh-4-header", "pinout": "qwiic-nc", "logic_v": [3.3, 5],
                        "power": {"signal": "3V3", "role": "sink", "range": [3.3, 5]}}]),
        "nopower": _dev([{"id": "qt", "connector": "jst-sh-4-header", "pinout": "qwiic", "logic_v": [3.3, 5]}]),
        "uc": _dev([{"id": "u", "connector": "u-h", "pinout": "uart-rev"}]),
        "sdaonly": _dev([{"id": "p", "connector": "pads-3", "pinout": "sda3"}]),
        "pwa": _dev([{"id": "p", "connector": "pads-2", "pinout": "pwr",
                      "power": {"signal": "5V", "role": "source", "v": 5}}]),
        "pwb": _dev([{"id": "p", "connector": "pads-2", "pinout": "pwr",
                      "power": {"signal": "5V", "role": "sink", "range": [4.5, 5.5]}}]),
    }
    devices.validate(lib)
    return lib


def _signals(r: dict) -> list[tuple[str, str]]:
    return [(w["a_signal"], w["b_signal"]) for w in r["wiring"]]


def test_01_seed_loads():
    assert sorted(SEED["devices"]) == ["adafruit-2652", "adafruit-3317", "adafruit-4440", "adafruit-4885",
                                       "adafruit-4900"]
    assert list(SEED["cables"]) == ["adafruit-4210"] and len(SEED["mates"]) == 1
    d = SEED["devices"]
    assert d["adafruit-4440"]["draw_ma"] == 20 and d["adafruit-4900"]["ports"][0]["power"]["max_ma"] == 500
    assert d["adafruit-4885"]["buses"] == [["qt1", "qt2"]] and d["adafruit-4900"].get("buses") is None


def test_02b_qt_py_to_bme280_by_cable():
    r = devices.compat(SEED, "adafruit-4900:qt", "adafruit-2652:qt1")
    assert (r["result"], r["via"], r["needs"], r["reasons"], r["notes"]) == ("cable", "adafruit-4210", [], [], [])
    assert _signals(r) == [("GND", "GND"), ("3V3", "3V3"), ("SDA", "SDA"), ("SCL", "SCL")]


def test_03b_two_new_sensors_need_a_source():
    r = devices.compat(SEED, "adafruit-2652:qt2", "adafruit-3317:qt1")
    assert (r["result"], r["notes"]) == ("cable", ["neither port supplies 3V3; the bus needs a source"])


def test_02_qt_py_to_sht40_by_cable():
    r = devices.compat(SEED, "adafruit-4900:qt", "adafruit-4885:qt1")
    assert (r["result"], r["via"], r["needs"], r["reasons"]) == ("cable", "adafruit-4210", [], [])
    assert _signals(r) == [("GND", "GND"), ("3V3", "3V3"), ("SDA", "SDA"), ("SCL", "SCL")]


def test_03_two_sinks_chain_with_a_note():
    r = devices.compat(SEED, "adafruit-4885:qt1", "adafruit-4440:qt1")
    assert r["result"] == "cable"
    assert r["notes"] == ["neither port supplies 3V3; the bus needs a source"]


def test_04_two_sources_do_not_connect():
    r = devices.compat(_lib(), "adafruit-4900:qt", "board2:qt")
    assert r["result"] == "no" and "two sources joined on 3V3" in r["reasons"][0]


def test_05_one_device_is_refused():
    with pytest.raises(catalog.Refused, match="both ports are on adafruit-4885"):
        devices.compat(SEED, "adafruit-4885:qt1", "adafruit-4885:qt2")


def test_06_headers_that_mate_are_direct():
    r = devices.compat(_lib(), "dm:p", "df:p")
    assert (r["result"], r["via"]) == ("direct", "mate")


def test_07_source_outside_the_sink_range():
    r = devices.compat(_lib(), "adafruit-4900:qt", "five:qt")
    assert r["result"] == "no"
    assert r["reasons"] == ["adafruit-4210: 3.3 V on 3V3 is outside the sink's 5 to 5 V",
                            "3.3 V on 3V3 is outside the sink's 5 to 5 V"]


def test_08_logic_mismatch_needs_a_level_shifter():
    r = devices.compat(_lib(), "adafruit-4900:qt", "logic5:qt")
    assert (r["result"], r["via"], r["needs"]) == ("adapter", "adafruit-4210", ["level shifter"])
    assert r["reasons"] == ["logic 3.3 to 3.3 V and 5 to 5 V do not overlap"]


def test_09_crossed_cable_joins_uart():
    lib = _lib()
    del lib["cables"]["cycle"]
    r = devices.compat(lib, "ua:u", "ub:u")
    assert (r["result"], r["via"]) == ("cable", "cross")
    assert _signals(r) == [("GND", "GND"), ("TX", "RX"), ("RX", "TX")]


def test_10_straight_cable_only_needs_wiring():
    lib = _lib()
    del lib["cables"]["cross"], lib["cables"]["cycle"]
    r = devices.compat(lib, "ua:u", "ub:u")
    assert (r["result"], r["needs"]) == ("adapter", ["wiring"])
    assert r["reasons"] == ["straight: pin 2 TX meets pin 2 TX; pin 3 RX meets pin 3 RX"]
    assert _signals(r) == [("GND", "GND"), ("TX", "RX"), ("RX", "TX")]


def test_11_i2c_against_usb_is_no():
    r = devices.compat(_lib(), "adafruit-4885:qt1", "usbdev:usb")
    assert r["result"] == "no"
    assert r["reasons"][-1] == "no data signal on one port matches the other"


def test_12_pads_pair_by_signal():
    r = devices.compat(_lib(), "adafruit-4885:qt1", "padsdev:p")
    assert (r["result"], r["needs"]) == ("adapter", ["wiring"])
    assert r["reasons"] == ["no mate or cable listed joins jst-sh-4-header and pads-5"]
    assert _signals(r) == [("GND", "GND"), ("3V3", "3V3"), ("SDA", "SDA"), ("SCL", "SCL")]


def test_12b_a_data_pin_on_nc_is_no():
    r = devices.compat(_lib(), "adafruit-4885:qt1", "ncscl:qt")
    assert r["result"] == "no"
    assert r["reasons"] == ["adafruit-4210: pin 4 SCL meets pin 4 NC", "SDA without SCL: the bus needs both"]


def test_12c_a_cable_missing_wires_fails_its_path():
    lib = _lib()
    lib["cables"]["half"] = lib["cables"].pop("adafruit-4210") | {"wires": [["3", "3"], ["4", "4"]]}
    r = devices.compat(lib, "adafruit-4900:qt", "adafruit-4885:qt1")
    assert (r["result"], r["needs"]) == ("adapter", ["wiring"])
    assert r["reasons"][0] == ("half: adafruit-4900:qt pin 1 GND has no wire; adafruit-4900:qt pin 2 3V3 has no wire; "
                               "adafruit-4885:qt1 pin 1 GND has no wire; adafruit-4885:qt1 pin 2 3V3 has no wire")


def test_12d_a_cable_is_tried_both_ways_round():
    lib = _lib()
    del lib["cables"]["cross"], lib["cables"]["straight"]
    r = devices.compat(lib, "ua:u", "uc:u")
    assert (r["result"], r["via"]) == ("cable", "cycle")
    assert _signals(r) == [("GND", "GND"), ("TX", "RX"), ("RX", "TX")]


def test_12e_unpublished_ratings_get_a_note():
    r = devices.compat(_lib(), "adafruit-4900:qt", "nopower:qt")
    assert r["result"] == "cable"
    assert r["notes"] == ["nopower:qt does not publish what it does on 3V3; check before joining"]
    r = devices.compat(_lib(), "adafruit-4885:qt1", "five:qt")
    assert "five:qt does not publish its logic level; check before joining" in r["notes"]


def test_12f_half_a_bus_by_name_is_no():
    r = devices.compat(_lib(), "adafruit-4885:qt1", "sdaonly:p")
    assert r["result"] == "no" and r["reasons"][-1] == "SDA without SCL: the bus needs both"


def test_12g_power_only_ports_pair_by_name():
    r = devices.compat(_lib(), "pwa:p", "pwb:p")
    assert (r["result"], r["needs"]) == ("adapter", ["wiring"])
    assert _signals(r) == [("GND", "GND"), ("5V", "5V")]


def test_12h_power_only_wiring_ignores_logic_levels():
    lib = _lib()
    lib["devices"]["pwa"]["ports"][0]["logic_v"] = [3.3, 3.3]
    lib["devices"]["pwb"]["ports"][0]["logic_v"] = [5, 5]
    r = devices.compat(lib, "pwa:p", "pwb:p")
    assert (r["result"], r["needs"], r["reasons"]) == ("adapter", ["wiring"], ["no mate or cable listed joins pads-2 "
                                                                              "and pads-2"])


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
    (lambda lib: lib["devices"]["adafruit-3317"]["holes"].update(count=0), "adafruit-3317: holes: must be"),
    (lambda lib: lib["devices"][SHT].update(buses=[["qt1", "zz"]]), "adafruit-4885: buses: each port must exist"),
    (lambda lib: lib["devices"][SHT].update(buses=[["qt1", "qt2"], ["qt2", "qt1"]]), "buses: each port must exist"),
    (lambda lib: lib["devices"][SHT].update(buses=[["qt1"]]), "adafruit-4885: buses: must be a list"),
    (lambda lib: lib["devices"][SHT].update(buses=[["qt1", ["qt2"]]]), "adafruit-4885: buses: must be a list"),
    (lambda lib: (lib["pinouts"].__setitem__("qwiic-alt", lib["pinouts"]["qwiic"]),
                  lib["devices"][SHT]["ports"][1].update(pinout="qwiic-alt")), "buses: ports qt1, qt2 must share"),
    (lambda lib: lib["devices"]["adafruit-4440"].update(draw_ma=0), "adafruit-4440: draw_ma: must be a positive"),
    (lambda lib: lib["devices"]["adafruit-4440"].update(draw_ma="20"), "adafruit-4440: draw_ma: must be a positive"),
    (lambda lib: lib["devices"][SHT]["ports"][0]["power"].update(max_ma=5), "ports.qt1.power: a sink has only"),
    (lambda lib: lib["devices"]["adafruit-4900"]["ports"][0]["power"].update(max_ma=-1),
     "ports.qt.power.max_ma: must be a positive"),
    (lambda lib: lib["devices"]["adafruit-3317"]["holes"].update(count="4"), "adafruit-3317: holes: must be"),
    (lambda lib: lib["devices"]["adafruit-3317"]["holes"].update(diameter_mm=-1), "adafruit-3317: holes: must be"),
    (lambda lib: lib["devices"]["adafruit-3317"]["holes"].pop("diameter_mm"), "adafruit-3317: holes: must be"),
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

def test_15_cli_exit_codes(capsys):
    assert cli.main(["compat", "adafruit-4900:qt", "adafruit-4885:qt1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["result"] == "cable"
    assert cli.main(["compat", "adafruit-4885:qt1", "adafruit-4885:qt2"]) == 2
    assert cli.main(["compat", "nope:qt", "adafruit-4885:qt1", "--json"]) == 2
    assert "unknown device" in json.loads(capsys.readouterr().out.splitlines()[-1])["error"]


def test_15_cli_no_exits_1(monkeypatch, capsys):
    monkeypatch.setattr(devices, "load", lambda path=None: _lib())
    assert cli.main(["compat", "adafruit-4900:qt", "board2:qt"]) == 1
    assert "two sources" in capsys.readouterr().out


def test_16_devices_by_kind(capsys):
    assert cli.main(["devices", "--kind", "sensor", "--json"]) == 0
    assert [d["id"] for d in json.loads(capsys.readouterr().out)["devices"]] == ["adafruit-2652", "adafruit-3317",
                                                                                 "adafruit-4885"]



def test_15_cli_adapter_exits_0(monkeypatch, capsys):
    monkeypatch.setattr(devices, "load", lambda path=None: _lib())
    assert cli.main(["compat", "adafruit-4900:qt", "logic5:qt"]) == 0
    assert "need: level shifter" in capsys.readouterr().out


def test_16_device_shows_ports(capsys):
    assert cli.main(["device", "adafruit-4900"]) == 0
    out = capsys.readouterr().out
    assert "port qt: jst-sh-4-header, pinout qwiic, logic [3.3, 3.3] V, source 3.3 V on 3V3, max 500 mA" in out
    assert cli.main(["device", "adafruit-4900", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["sources"]["adafruit-4900"] == "https://www.adafruit.com/product/4900"
