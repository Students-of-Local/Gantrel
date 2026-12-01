"""gantrel-parts product check: the slice 5b case table, on the seed library and test fixtures."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from gantrel_parts import catalog, cli, devices, product

from test_devices import SEED, _lib


def _prod(devs: dict, conns: list[tuple[str, str]], **extra) -> dict:
    return {"name": "t", "devices": devs, "connections": [{"a": a, "b": b} for a, b in conns], **extra}


def _check(prod: dict, lib: dict = SEED, base: Path = Path(".")) -> dict:
    product.validate(prod, lib)
    return product.check(lib, prod, base)


def _errors(r: dict) -> list[str]:
    return [f["text"] for f in r["findings"] if f["level"] == "error"]


WEATHER = _prod({"mcu": "adafruit-4900", "th": "adafruit-4885", "oled": "adafruit-4440"},
                [("mcu:qt", "th:qt1"), ("th:qt2", "oled:qt1")])


def test_01_weather_station_passes():
    r = _check(WEATHER)
    assert r["result"] == "pass" and len(r["buses"]) == 1
    bus = r["buses"][0]
    assert bus["ports"] == ["mcu:qt", "oled:qt1", "oled:qt2", "th:qt1", "th:qt2"]
    assert bus["i2c"] == {"oled": "0x3C", "th": "0x44"}
    assert bus["power"] == {"3V3": {"source": "mcu", "v": 3.3, "draw_ma": 20, "max_ma": 500}}
    assert r["findings"] == [{"level": "note", "text": "bus 1: th does not publish its current; the 3V3 budget "
                                                       "leaves it out"}]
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
    assert r["result"] == "pass" and {"level": "warn", "text": "spare is not connected"} in r["findings"]


def test_11_a_connection_compat_refuses():
    r = _check(_prod({"mcu": "adafruit-4900", "b2": "board2"}, [("mcu:qt", "b2:qt")]), _lib())
    assert r["result"] == "fail"
    assert any(e.startswith("mcu:qt to b2:qt: adafruit-4210: both ports supply 3V3") for e in _errors(r))


def test_12_a_level_shifter_is_a_warning():
    r = _check(_prod({"mcu": "adafruit-4900", "l5": "logic5"}, [("mcu:qt", "l5:qt")]), _lib())
    assert r["result"] == "pass"
    assert {"level": "warn", "text": "mcu:qt to l5:qt needs: level shifter"} in r["findings"]


@pytest.mark.parametrize("edit, msg", [
    (lambda p: p["devices"].update(x="nope"), "devices.x: unknown device 'nope'"),
    (lambda p: p["devices"].update(Bad="adafruit-4885"), "'Bad' must be lowercase"),
    (lambda p: p.update(enclosure="../x.json"), "enclosure: must be a path relative"),
    (lambda p: p.update(enclosure="/etc/x"), "enclosure: must be a path relative"),
    (lambda p: p.update(extra=1), "unknown keys ['extra']"),
    (lambda p: p["connections"].append({"a": "mcu:zz", "b": "th:qt1"}), "has no port 'zz'"),
    (lambda p: p["connections"].append({"a": "who:qt", "b": "th:qt1"}), "unknown instance 'who'"),
    (lambda p: p.update(i2c={"th": "68"}), "i2c.th: '68' must be written 0x.."),
])
def test_13_malformed_products_are_refused(edit, msg):
    p = copy.deepcopy(WEATHER)
    edit(p)
    with pytest.raises(catalog.Refused, match=None) as e:
        product.validate(p, SEED)
    assert msg in str(e.value)


def test_14_enclosure_must_exist(tmp_path):
    p = copy.deepcopy(WEATHER) | {"enclosure": "case.json"}
    assert "enclosure case.json does not exist next to the product file" in _errors(_check(p, base=tmp_path))
    (tmp_path / "case.json").write_text("{}")
    assert _check(p, base=tmp_path)["result"] == "pass"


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
