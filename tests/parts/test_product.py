"""gantrel-parts product check: the slice 5b case table, on the seed library and test fixtures."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

import time

from gantrel_parts import catalog, cli, devices, product

from test_devices import SEED, _dev, _lib


def _prod(devs: dict, conns: list[tuple[str, str]], **extra) -> dict:
    return {"name": "t", "devices": devs, "connections": [{"a": a, "b": b} for a, b in conns], **extra}


def _check(prod: dict, lib: dict = SEED, base: Path = Path(".")) -> dict:
    product.validate(prod, lib)
    return product.check(lib, prod, base)


def _errors(r: dict) -> list[str]:
    return [f["text"] for f in r["findings"] if f["level"] == "error"]


def _said(r: dict, level: str) -> list[str]:
    return [f["text"] for f in r["findings"] if f["level"] == level]


WEATHER = _prod({"mcu": "adafruit-4900", "th": "adafruit-4885", "oled": "adafruit-4440"},
                [("mcu:qt", "th:qt1"), ("th:qt2", "oled:qt1")])


def test_01_weather_station_passes():
    r = _check(WEATHER)
    assert r["result"] == "pass" and len(r["buses"]) == 1
    bus = r["buses"][0]
    assert bus["ports"] == ["mcu:qt", "oled:qt1", "oled:qt2", "th:qt1", "th:qt2"]
    assert bus["i2c"] == {"oled": "0x3C", "th": "0x44"}
    assert bus["power"] == {"3V3": {"source": "mcu", "v": 3.3, "draw_ma": 20, "max_ma": 500}}
    assert r["findings"] == [{"level": "note", "bus": 1, "text": "bus 1: th does not publish its current; the 3V3 "
                                                                 "budget leaves it out"}]
    assert [c["via"] for c in r["connections"]] == ["adafruit-4210", "adafruit-4210"]


def test_02_two_sht40s_clash_at_0x44():
    r = _check(_prod({"mcu": "adafruit-4900", "th1": "adafruit-4885", "th2": "adafruit-4885"},
                     [("mcu:qt", "th1:qt1"), ("th1:qt2", "th2:qt1")]))
    assert r["result"] == "fail"
    assert _errors(r) == ["bus 1: no I2C address is free for every device: th1 can use 0x44; th2 can use 0x44"]


def test_03_two_bme280s_take_both_addresses():
    r = _check(_prod({"mcu": "adafruit-4900", "b1": "adafruit-2652", "b2": "adafruit-2652"},
                     [("mcu:qt", "b1:qt1"), ("b1:qt2", "b2:qt1")]))
    assert r["result"] == "pass" and r["buses"][0]["i2c"] == {"b1": "0x76", "b2": "0x77"}


def test_04_three_bme280s_do_not_fit():
    r = _check(_prod({"mcu": "adafruit-4900", "b1": "adafruit-2652", "b2": "adafruit-2652", "b3": "adafruit-2652"},
                     [("mcu:qt", "b1:qt1"), ("b1:qt2", "b2:qt1"), ("b2:qt2", "b3:qt1")]))
    assert r["result"] == "fail" and "b3 can use 0x76, 0x77" in _errors(r)[0]


def test_05_a_pinned_address_must_be_the_boards():
    p = _prod({"mcu": "adafruit-4900", "bme": "adafruit-2652"}, [("mcu:qt", "bme:qt1")], i2c={"bme": "0x50"})
    r = _check(p)
    assert r["result"] == "fail" and _errors(r) == ["bus 1: bme at 0x50 is not one of 0x76, 0x77"]
    p["i2c"] = {"bme": "0x77"}
    assert _check(p)["buses"][0]["i2c"] == {"bme": "0x77"}


def test_06_no_board_means_no_supply():
    r = _check(_prod({"a": "adafruit-4885", "b": "adafruit-4885", "oled": "adafruit-4440"},
                     [("a:qt1", "oled:qt1")]))
    assert "bus 1: nothing supplies 3V3" in _errors(r)
    assert any(f["text"] == "b is not connected" and f["level"] == "warn" for f in r["findings"])


def test_07_two_supplies_through_a_sensor():
    r = _check(_prod({"mcu1": "adafruit-4900", "mcu2": "adafruit-4900", "th": "adafruit-4885"},
                     [("mcu1:qt", "th:qt1"), ("th:qt2", "mcu2:qt")]))
    assert [c["result"] for c in r["connections"]] == ["cable", "cable"]
    assert _errors(r) == ["bus 1: mcu1, mcu2 all supply 3V3; a rail takes one source"]


def test_08_over_the_supply_budget():
    lib = copy.deepcopy(SEED)
    lib["devices"]["adafruit-4900"]["ports"][0]["power"]["max_ma"] = 10
    r = _check(_prod({"mcu": "adafruit-4900", "oled": "adafruit-4440"}, [("mcu:qt", "oled:qt1")]), lib)
    assert _errors(r) == ["bus 1: 3V3 draws 20 of 10 mA from mcu"]


def test_09_one_port_two_plugs():
    r = _check(_prod({"mcu": "adafruit-4900", "a": "adafruit-4885", "b": "adafruit-4440"},
                     [("mcu:qt", "a:qt1"), ("mcu:qt", "b:qt1")]))
    assert "mcu:qt is in 2 connections; a port takes one plug" in _errors(r)


def test_10_an_unconnected_device_is_a_warning():
    p = copy.deepcopy(WEATHER)
    p["devices"]["spare"] = "adafruit-3317"
    r = _check(p)
    assert r["result"] == "pass" and "spare is not connected" in _said(r, "warn")


def test_11_a_connection_compat_refuses():
    r = _check(_prod({"mcu": "adafruit-4900", "b2": "board2"}, [("mcu:qt", "b2:qt")]), _lib())
    assert r["result"] == "fail"
    assert any(e.startswith("mcu:qt to b2:qt: adafruit-4210: both ports supply 3V3") for e in _errors(r))


def test_12_a_level_shifter_is_a_warning():
    r = _check(_prod({"mcu": "adafruit-4900", "l5": "logic5"}, [("mcu:qt", "l5:qt")]), _lib())
    assert r["result"] == "pass"
    assert "mcu:qt to l5:qt needs: level shifter" in _said(r, "warn")
    assert "bus 1: l5 does not publish its I2C address; the address check leaves it out" in _said(r, "note")


@pytest.mark.parametrize("edit, msg", [
    (lambda p: p["devices"].update(x="nope"), "devices.x: unknown device 'nope'"),
    (lambda p: p["devices"].update(Bad="adafruit-4885"), "'Bad' must be lowercase"),
    (lambda p: p.update(enclosure="../x.json"), "enclosure: must be a path relative"),
    (lambda p: p.update(enclosure="/etc/x"), "enclosure: must be a path relative"),
    (lambda p: p.update(enclosure="a\x00b"), "enclosure: must be a path relative"),
    (lambda p: p.update(enclosure="a\nb"), "enclosure: must be a path relative"),
    (lambda p: p.update(enclosure="a\x7fb"), "enclosure: must be a path relative"),
    (lambda p: p.update(enclosure="a\u0085b"), "enclosure: must be a path relative"),
    (lambda p: p.update(enclosure="a\u2028b.json"), "enclosure: must be a path relative"),
    (lambda p: p.update(enclosure="a\u2029b.json"), "or control, format, unassigned or line-separator"),
    (lambda p: p.update(extra=1), "unknown keys ['extra']"),
    (lambda p: p["connections"].append({"a": "mcu:zz", "b": "th:qt1"}), "has no port 'zz'"),
    (lambda p: p["connections"].append({"a": "who:qt", "b": "th:qt1"}), "unknown instance 'who'"),
    (lambda p: p.update(i2c={"th": "68"}), "i2c.th: '68' must be a 7-bit address"),
    (lambda p: p.update(i2c={"th": "0x00"}), "i2c.th: '0x00' must be a 7-bit address"),
    (lambda p: p["devices"].update(x=["adafruit-4885"]), "devices.x: unknown device"),
    (lambda p: p["connections"].append({"a": "th:qt1", "b": "th:qt2"}), "connections[2]: both ends are on th"),
])
def test_13_malformed_products_are_refused(edit, msg):
    p = copy.deepcopy(WEATHER)
    edit(p)
    with pytest.raises(catalog.Refused) as e:
        product.validate(p, SEED)
    assert msg in str(e.value)


def test_14_enclosure_must_exist(tmp_path):
    p = copy.deepcopy(WEATHER) | {"enclosure": "case.json"}
    assert "enclosure case.json does not exist next to the product file" in _errors(_check(p, base=tmp_path))
    (tmp_path / "case.json").write_text("{}")
    assert _check(p, base=tmp_path)["result"] == "pass"


def test_14b_enclosure_must_stay_in_the_folder(tmp_path):
    outside = tmp_path / "secret.json"
    outside.write_text("{}")
    (tmp_path / "prod").mkdir()
    (tmp_path / "prod" / "case.json").symlink_to(outside)
    p = copy.deepcopy(WEATHER) | {"enclosure": "case.json"}
    assert _errors(_check(p, base=tmp_path / "prod")) == ["enclosure case.json leads outside the product folder"]
    (tmp_path / "prod" / "gone.json").symlink_to(tmp_path / "nothing.json")
    p["enclosure"] = "gone.json"
    assert _errors(_check(p, base=tmp_path / "prod")) == ["enclosure gone.json leads outside the product folder"]


def test_14c_enclosure_is_a_file(tmp_path):
    (tmp_path / "sub").mkdir()
    p = copy.deepcopy(WEATHER) | {"enclosure": "sub"}
    assert _errors(_check(p, base=tmp_path)) == ["enclosure sub is not a regular file"]
    p["enclosure"] = "."
    assert _errors(_check(p, base=tmp_path)) == ["enclosure . is not a regular file"]


def test_14d_a_linked_product_finds_its_enclosure_by_its_real_folder(tmp_path, capsys):
    (tmp_path / "real").mkdir()
    (tmp_path / "link").mkdir()
    prod = tmp_path / "real" / "product.json"
    prod.write_text(json.dumps(WEATHER | {"enclosure": "case.json"}))
    (tmp_path / "real" / "case.json").write_text("{}")
    (tmp_path / "link" / "product.json").symlink_to(prod)
    assert cli.main(["product", "check", str(tmp_path / "link" / "product.json"), "--json"]) == 0
    capsys.readouterr()


def test_15_cli_exit_codes(tmp_path, capsys):
    good, bad, broken = tmp_path / "good.json", tmp_path / "bad.json", tmp_path / "broken.json"
    good.write_text(json.dumps(WEATHER))
    bad.write_text(json.dumps(_prod({"mcu1": "adafruit-4900", "mcu2": "adafruit-4900", "th": "adafruit-4885"},
                                    [("mcu1:qt", "th:qt1"), ("th:qt2", "mcu2:qt")])))
    broken.write_text(json.dumps(WEATHER | {"extra": 1}))
    assert cli.main(["product", "check", str(good)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("t: pass\n")
    assert "bus 1: mcu:qt oled:qt1 oled:qt2 th:qt1 th:qt2; I2C oled 0x3C, th 0x44" in out
    assert cli.main(["product", "check", str(bad), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["result"] == "fail"
    assert cli.main(["product", "check", str(broken), "--json"]) == 2
    assert "unknown keys" in json.loads(capsys.readouterr().out)["error"]


def test_16_compat_joins_two_copies_by_instance():
    r = devices.compat(SEED, "a:qt2", "b:qt1", names={"a": "adafruit-4885", "b": "adafruit-4885"})
    assert (r["result"], r["via"]) == ("cable", "adafruit-4210")
    with pytest.raises(catalog.Refused, match="both ports are on a"):
        devices.compat(SEED, "a:qt1", "a:qt2", names={"a": "adafruit-4885"})


def test_17_a_voltage_clash_seen_only_through_a_pass_through():
    r = _check(_prod({"mcu": "adafruit-4900", "th": "adafruit-4885", "f": "five"},
                     [("mcu:qt", "th:qt1"), ("th:qt2", "f:qt")]), _lib())
    assert [c["result"] for c in r["connections"]] == ["cable", "cable"]
    assert "bus 1: 3.3 V on 3V3 from mcu is outside f's 5 to 5 V" in _errors(r)


def test_18_two_pins_on_one_address():
    r = _check(_prod({"mcu": "adafruit-4900", "b1": "adafruit-2652", "b2": "adafruit-2652"},
                     [("mcu:qt", "b1:qt1"), ("b1:qt2", "b2:qt1")], i2c={"b1": "0x77", "b2": "0x77"}))
    assert _errors(r) == ["bus 1: no I2C address is free for every device: b1 can use 0x76, 0x77; "
                          "b2 can use 0x76, 0x77"]



def test_18b_a_device_moves_off_its_lowest_address_to_make_room():
    lib = _lib()
    one = copy.deepcopy(lib["devices"]["adafruit-2652"])
    for p in one["ports"]:
        p["i2c_addresses"] = ["0x76"]  # a fixed-address part
    lib["devices"]["one"] = one
    r = _check(_prod({"mcu": "adafruit-4900", "a": "adafruit-2652", "z": "one"},
                     [("mcu:qt", "a:qt1"), ("a:qt2", "z:qt1")]), lib)
    assert r["result"] == "pass" and r["buses"][0]["i2c"] == {"a": "0x77", "z": "0x76"}

def test_19_a_pin_that_cannot_be_checked_is_a_warning():
    r = _check(WEATHER | {"i2c": {"mcu": "0x10"}})
    assert r["result"] == "pass"
    assert _said(r, "warn") == ["mcu is pinned to 0x10, but it is on no I2C bus with a published address list, "
                                "so the pin was not checked"]


def test_20_an_i2c_bus_needs_a_board():
    lib = _lib()
    lib["devices"]["psu"] = _dev([{"id": "qt", "connector": "jst-sh-4-header", "pinout": "qwiic",
                                   "power": {"signal": "3V3", "role": "source", "v": 3.3}}], "module")
    r = _check(_prod({"psu": "psu", "th": "adafruit-4885"}, [("psu:qt", "th:qt1")]), lib)
    assert _errors(r) == ["bus 1: no board on the I2C bus to control it (psu, th)"]


def test_21_every_port_on_the_bus_counts():
    lib = copy.deepcopy(SEED)
    lib["devices"]["adafruit-4885"]["ports"][0].pop("power")  # th's rating only on qt2 now
    lib["devices"]["adafruit-4885"]["draw_ma"] = 30
    lib["devices"]["adafruit-4900"]["ports"][0]["power"]["max_ma"] = 40
    r = _check(WEATHER, lib)
    assert _errors(r) == ["bus 1: 3V3 draws 50 of 40 mA from mcu"]


def test_22_an_impossible_fit_fails_fast():
    opts = {f"m{i:02}": [f"0x{0x70 + k:02X}" for k in range(10)] for i in range(11)}
    start = time.perf_counter()
    assert product._assign(sorted(opts), opts, {}) is None
    assert time.perf_counter() - start < 1


def test_23_unreadable_files_are_refused(tmp_path):
    with pytest.raises(catalog.Refused, match="cannot read it"):
        product.load(tmp_path, SEED)
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"\xff\xfe{")
    with pytest.raises(catalog.Refused, match="not valid JSON"):
        product.load(bad, SEED)


def test_24_an_unrated_board_may_be_the_supply():
    lib = _lib()
    lib["devices"]["bare"] = _dev([{"id": "qt", "connector": "jst-sh-4-header", "pinout": "qwiic",
                                    "logic_v": [3.3, 3.3]}], "board")
    r = _check(_prod({"bare": "bare", "th": "adafruit-4885"}, [("bare:qt", "th:qt1")]), lib)
    assert r["result"] == "pass"
    assert "bus 1: nothing that publishes its power supplies 3V3; check bare" in _said(r, "note")
    assert "bus 1: bare does not publish what it does on 3V3; the 3V3 checks leave it out" in _said(r, "note")
    assert not [t for t in _said(r, "warn") if "does not publish" in t]
    assert not [f for f in r["findings"] if "on 3V3; check before joining" in f["text"]]  # said once, per bus


def test_24b_an_unrated_sensor_is_not_a_supply():
    lib = _lib()
    lib["devices"]["bare"] = _dev([{"id": "qt", "connector": "jst-sh-4-header", "pinout": "qwiic",
                                    "logic_v": [3.3, 3.3]}], "sensor")
    r = _check(_prod({"bare": "bare", "th": "adafruit-4885"}, [("bare:qt", "th:qt1")]), lib)
    assert "bus 1: nothing supplies 3V3" in _errors(r)


def test_25_logic_levels_meet_across_a_pass_through():
    r = _check(_prod({"mcu": "adafruit-4900", "th": "adafruit-4885", "l5": "logic5"},
                     [("mcu:qt", "th:qt1"), ("th:qt2", "l5:qt")]), _lib())
    assert [c["result"] for c in r["connections"]] == ["cable", "cable"]
    assert _said(r, "warn") == ["bus 1: l5:qt at 5 to 5 V and mcu:qt at 3.3 to 3.3 V share data lines, but their "
                                "logic levels do not overlap; add a level shifter"]


def test_26_a_direct_mismatch_is_not_reported_twice():
    r = _check(_prod({"mcu": "adafruit-4900", "l5": "logic5"}, [("mcu:qt", "l5:qt")]), _lib())
    assert _said(r, "warn") == ["mcu:qt to l5:qt needs: level shifter"]


def test_27_missing_logic_level_is_a_note():
    lib = _lib()
    lib["devices"]["nolv"] = _dev([{"id": "qt", "connector": "jst-sh-4-header", "pinout": "qwiic",
                                    "power": {"signal": "3V3", "role": "sink", "range": [3, 5]}}])
    r = _check(_prod({"mcu": "adafruit-4900", "f": "nolv"}, [("mcu:qt", "f:qt")]), lib)
    assert r["result"] == "pass"
    assert "mcu:qt to f:qt: f:qt does not publish its logic level; check before joining" in _said(r, "note")
    assert not [t for t in _said(r, "warn") if "does not publish" in t]
