"""Device library: boards, sensors and connectors, and which plugs mate.

The data is `data/devices.json` (its `_about` says how it is written). Every fact names the page it came
from; a value no primary page publishes is null. Pure standard library, no network.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NoReturn

from .catalog import PART_ID_RE, Refused

DATA = Path(__file__).parent / "data" / "devices.json"
KINDS = ("board", "sensor", "display", "module")
GENDERS = ("header", "housing")
SIGNALS = frozenset({"GND", "3V3", "5V", "VBUS", "SDA", "SCL", "TX", "RX", "MOSI", "MISO", "SCK", "CS", "D+", "D-",
                     "NC"})
POWER = frozenset({"3V3", "5V", "VBUS"})
NOT_FACTS = frozenset({"name", "kind", "cite", "ports", "datasheet"})
PORT_FACTS = ("connector", "pinout", "logic_v", "power", "i2c_addresses")


def _fail(item: str, field: str, why: str) -> NoReturn:
    raise Refused(f"devices.json: {item}: {field}: {why}")


def _no_dupes(pairs: list[tuple[str, Any]]) -> dict:
    out: dict = {}
    for k, v in pairs:
        if k in out:
            raise Refused(f"devices.json: duplicate key {k!r}")
        out[k] = v
    return out


def load(path: str | Path | None = None) -> dict:
    """Read and validate the library; any break raises Refused naming the item and field."""
    lib = json.loads(Path(path or DATA).read_text(encoding="utf-8"), object_pairs_hook=_no_dupes)
    validate(lib)
    return lib


def _range(item: str, field: str, r: Any) -> None:
    if not (isinstance(r, list) and len(r) == 2 and all(isinstance(x, (int, float)) for x in r)):
        _fail(item, field, "must be [lo, hi]")
    if r[0] > r[1]:
        _fail(item, field, f"lo {r[0]} > hi {r[1]}")


def _lcsc(item: str, field: str, v: Any) -> None:
    if v is not None and not (isinstance(v, str) and v[:1] == "C" and v[1:].isdigit()):
        _fail(item, field, f"LCSC number {v!r} must look like C160404")


def _cites(item: str, obj: dict, facts: dict, sources: dict) -> None:
    """Every non-null fact names known sources in `cite`, and every cite names a field."""
    cite = obj.get("cite") or {}
    for path, value in facts.items():
        if value is None:
            continue
        keys = cite.get(path)
        if keys is None:
            _fail(item, path, "no cite")
        for k in [keys] if isinstance(keys, str) else keys:
            if k not in sources:
                _fail(item, path, f"cites unknown source {k!r}")
    for path in cite:
        if path not in facts:
            _fail(item, f"cite.{path}", "names no field")


def _pins(lib: dict, item: str, field: str, conn: str, pins: list[str]) -> None:
    n = lib["connectors"][conn]["pins"]
    for p in pins:
        if p not in {str(i) for i in range(1, n + 1)}:
            _fail(item, field, f"pin {p!r} is not on {conn} ({n} pins)")


def validate(lib: dict) -> None:
    sources = lib["sources"]
    for k, url in sources.items():
        if not (isinstance(url, str) and url.startswith("https://")):
            _fail(f"sources.{k}", "url", "must be https")
    for cid, c in lib["connectors"].items():
        item = f"connectors.{cid}"
        if c.get("gender") not in GENDERS:
            _fail(item, "gender", f"must be one of {GENDERS}")
        if not (isinstance(c.get("pins"), int) and c["pins"] > 0):
            _fail(item, "pins", "must be a positive count")
        for i, part in enumerate(c.get("parts") or []):
            _lcsc(item, f"parts[{i}].lcsc", part.get("lcsc"))
        if c.get("model_id") is not None and not PART_ID_RE.match(c["model_id"]):
            _fail(item, "model_id", "not a kicad-3d-glb id")
        _cites(item, c, {k: v for k, v in c.items() if k not in NOT_FACTS}, sources)
    for pid, po in lib["pinouts"].items():
        bad = sorted(set(po["pins"].values()) - SIGNALS)
        if bad:
            _fail(f"pinouts.{pid}", "pins", f"unknown signals {bad}")
        _cites(f"pinouts.{pid}", po, {"pins": po["pins"]}, sources)
    for i, m in enumerate(lib["mates"]):
        item = f"mates[{i}]"
        for end in ("a", "b"):
            if m[end] not in lib["connectors"]:
                _fail(item, end, f"unknown connector {m[end]!r}")
        _pins(lib, item, "wires", m["a"], [w[0] for w in m["wires"]])
        _pins(lib, item, "wires", m["b"], [w[1] for w in m["wires"]])
        _cites(item, m, {k: m[k] for k in ("a", "b", "wires")}, sources)
    for cid, c in lib["cables"].items():
        item = f"cables.{cid}"
        if len(c["ends"]) != 2 or any(e not in lib["connectors"] for e in c["ends"]):
            _fail(item, "ends", "must name two known connectors")
        _pins(lib, item, "wires", c["ends"][0], [w[0] for w in c["wires"]])
        _pins(lib, item, "wires", c["ends"][1], [w[1] for w in c["wires"]])
        _lcsc(item, "lcsc", c.get("lcsc"))
        _cites(item, c, {k: v for k, v in c.items() if k not in NOT_FACTS}, sources)
    for did, d in lib["devices"].items():
        _device(lib, f"devices.{did}", d)


def _device(lib: dict, item: str, d: dict) -> None:
    if d.get("kind") not in KINDS:
        _fail(item, "kind", f"must be one of {KINDS}")
    if d.get("datasheet") not in lib["sources"]:
        _fail(item, "datasheet", "must name a source key")
    _lcsc(item, "lcsc", d.get("lcsc"))
    if d.get("model_id") is not None and not PART_ID_RE.match(d["model_id"]):
        _fail(item, "model_id", "not a kicad-3d-glb id")
    facts = {k: v for k, v in d.items() if k not in NOT_FACTS}
    ids = [p["id"] for p in d["ports"]]
    if len(set(ids)) != len(ids):
        _fail(item, "ports", "duplicate port id")
    for p in d["ports"]:
        f = f"ports.{p['id']}"
        if p["connector"] not in lib["connectors"]:
            _fail(item, f"{f}.connector", f"unknown connector {p['connector']!r}")
        if p["pinout"] not in lib["pinouts"]:
            _fail(item, f"{f}.pinout", f"unknown pinout {p['pinout']!r}")
        pins = lib["pinouts"][p["pinout"]]["pins"]
        n = lib["connectors"][p["connector"]]["pins"]
        if len(pins) != n:
            _fail(item, f"{f}.pinout", f"{len(pins)} pins on a {n}-pin connector")
        _pins(lib, item, f"{f}.pinout", p["connector"], list(pins))
        if p.get("logic_v") is not None:
            _range(item, f"{f}.logic_v", p["logic_v"])
        pw = p.get("power")
        if pw is not None:
            if pw.get("signal") not in set(pins.values()) & POWER:
                _fail(item, f"{f}.power", "signal must be a power pin of the pinout")
            if pw.get("role") == "source":
                if not isinstance(pw.get("v"), (int, float)):
                    _fail(item, f"{f}.power", "a source gives v")
            elif pw.get("role") == "sink":
                _range(item, f"{f}.power", pw.get("range"))
            else:
                _fail(item, f"{f}.power", "role must be source or sink")
        for a in p.get("i2c_addresses") or []:
            ok = isinstance(a, str) and a[:2] == "0x" and len(a) == 4
            if not ok or not 0x08 <= int(a, 16) <= 0x77:
                _fail(item, f"{f}.i2c_addresses", f"{a!r} is not a 7-bit address in 0x08 to 0x77")
        facts |= {f"{f}.{k}": p.get(k) for k in PORT_FACTS}
    _cites(item, d, facts, lib["sources"])

