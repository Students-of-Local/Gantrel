"""Device library: boards, sensors and connectors, which plugs mate, and whether two ports connect.

The data is `data/devices.json` (its `_about` says how it is written). Every fact names the page it came
from; a value no primary page publishes is null. Pure standard library, no network.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, NoReturn

from .catalog import PART_ID_RE, Refused

DATA = Path(__file__).parent / "data" / "devices.json"
KINDS = ("board", "sensor", "display", "module")
GENDERS = ("header", "housing")
SIGNALS = frozenset({"GND", "3V3", "5V", "VBUS", "SDA", "SCL", "TX", "RX", "MOSI", "MISO", "SCK", "CS", "D+", "D-",
                     "NC"})
POWER = frozenset({"3V3", "5V", "VBUS"})
# Not facts: labels, the cite map, containers checked field by field, and model_id (checked against the catalog).
NOT_FACTS = frozenset({"id", "name", "kind", "cite", "ports", "datasheet", "model_id"})
TOP = ("sources", "connectors", "pinouts", "mates", "cables", "devices")
LCSC_RE = re.compile(r"C[0-9]+")
ADDR_RE = re.compile(r"0x[0-9A-Fa-f]{2}")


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
    try:
        lib = json.loads(Path(path or DATA).read_text(encoding="utf-8"), object_pairs_hook=_no_dupes)
    except json.JSONDecodeError as e:
        raise Refused(f"devices.json: not valid JSON: {e}") from None
    validate(lib)
    return lib


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _need(item: str, obj: dict, *keys: str) -> None:
    for k in keys:
        if k not in obj:
            _fail(item, k, "missing")


def _range(item: str, field: str, r: Any) -> None:
    if not (isinstance(r, list) and len(r) == 2 and all(_num(x) for x in r)):
        _fail(item, field, "must be [lo, hi]")
    if r[0] > r[1]:
        _fail(item, field, f"lo {r[0]} > hi {r[1]}")


def _positive(item: str, obj: dict, *keys: str) -> None:
    for k in keys:
        if obj.get(k) is not None and not (_num(obj[k]) and obj[k] > 0):
            _fail(item, k, "must be a positive number or null")


def _lcsc(item: str, field: str, v: Any) -> None:
    if v is not None and not (isinstance(v, str) and LCSC_RE.fullmatch(v)):
        _fail(item, field, f"LCSC number {v!r} must look like C160404")


def _model(item: str, v: Any) -> None:
    if v is not None and not (isinstance(v, str) and PART_ID_RE.match(v)):
        _fail(item, "model_id", "not a kicad-3d-glb id")


def _cites(item: str, obj: dict, facts: dict, sources: dict) -> None:
    """Every non-null fact names known sources in `cite`, and every cite names a field."""
    cite = obj.get("cite") or {}
    for path, value in facts.items():
        if value is None:
            continue
        keys = cite.get(path)
        keys = [keys] if isinstance(keys, str) else keys
        if not keys or not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
            _fail(item, path, "no cite")
        for k in keys:
            if k not in sources:
                _fail(item, path, f"cites unknown source {k!r}")
    for path in cite:
        if path not in facts:
            _fail(item, f"cite.{path}", "names no field")


def _facts(obj: dict) -> dict:
    return {k: v for k, v in obj.items() if k not in NOT_FACTS}


def _pins(lib: dict, item: str, field: str, conn: str, pins: list[str]) -> None:
    n = lib["connectors"][conn]["pins"]
    for p in pins:
        if p not in {str(i) for i in range(1, n + 1)}:
            _fail(item, field, f"pin {p!r} is not on {conn} ({n} pins)")


def _wires(lib: dict, item: str, ends: tuple[str, str], wires: Any) -> None:
    """Each wire joins one pin on each end; no pin carries two wires."""
    if not (isinstance(wires, list) and all(isinstance(w, list) and len(w) == 2 for w in wires)):
        _fail(item, "wires", "must be a list of [pin, pin]")
    for side, conn in enumerate(ends):
        pins = [w[side] for w in wires]
        _pins(lib, item, "wires", conn, pins)
        dup = sorted({p for p in pins if pins.count(p) > 1})
        if dup:
            _fail(item, "wires", f"pin {dup[0]!r} on {conn} has two wires")


def validate(lib: dict) -> None:
    for k in TOP:
        if not isinstance(lib.get(k), list if k == "mates" else dict):
            _fail("top level", k, "missing")
    sources = lib["sources"]
    for k, url in sources.items():
        if not (isinstance(url, str) and url.startswith("https://")):
            _fail(f"sources.{k}", "url", "must be https")
    for cid, c in lib["connectors"].items():
        item = f"connectors.{cid}"
        if c.get("gender") not in GENDERS:
            _fail(item, "gender", f"must be one of {GENDERS}")
        if not (isinstance(c.get("pins"), int) and not isinstance(c["pins"], bool) and c["pins"] > 0):
            _fail(item, "pins", "must be a positive count")
        _positive(item, c, "pitch_mm", "rated_a", "rated_v")
        for i, part in enumerate(c.get("parts") or []):
            _lcsc(item, f"parts[{i}].lcsc", part.get("lcsc"))
        _model(item, c.get("model_id"))
        _cites(item, c, _facts(c), sources)
    for pid, po in lib["pinouts"].items():
        item = f"pinouts.{pid}"
        _need(item, po, "pins")
        bad = sorted(set(po["pins"].values()) - SIGNALS)
        if bad:
            _fail(item, "pins", f"unknown signals {bad}")
        _cites(item, po, _facts(po), sources)
    for i, m in enumerate(lib["mates"]):
        item = f"mates[{i}]"
        _need(item, m, "a", "b", "wires")
        for end in ("a", "b"):
            if m[end] not in lib["connectors"]:
                _fail(item, end, f"unknown connector {m[end]!r}")
        _wires(lib, item, (m["a"], m["b"]), m["wires"])
        _cites(item, m, _facts(m), sources)
    for cid, c in lib["cables"].items():
        item = f"cables.{cid}"
        _need(item, c, "ends", "wires")
        ends = c["ends"]
        if not (isinstance(ends, list) and len(ends) == 2 and all(e in lib["connectors"] for e in ends)):
            _fail(item, "ends", "must name two known connectors")
        _wires(lib, item, (ends[0], ends[1]), c["wires"])
        _positive(item, c, "length_mm")
        _lcsc(item, "lcsc", c.get("lcsc"))
        _cites(item, c, _facts(c), sources)
    for did, d in lib["devices"].items():
        _device(lib, f"devices.{did}", d)


def _device(lib: dict, item: str, d: dict) -> None:
    _need(item, d, "kind", "datasheet", "ports")
    if d["kind"] not in KINDS:
        _fail(item, "kind", f"must be one of {KINDS}")
    if d["datasheet"] not in lib["sources"]:
        _fail(item, "datasheet", "must name a source key")
    _lcsc(item, "lcsc", d.get("lcsc"))
    _model(item, d.get("model_id"))
    s = d.get("size_mm")
    if s is not None and not (isinstance(s, list) and len(s) == 2 and all(_num(x) and x > 0 for x in s)
                              and s[0] <= s[1]):
        _fail(item, "size_mm", "must be [short, long] in mm, both positive")
    facts = _facts(d)
    ids = [p.get("id") for p in d["ports"]]
    if len(set(ids)) != len(ids):
        _fail(item, "ports", "duplicate port id")
    for p in d["ports"]:
        f = f"ports.{p.get('id')}"
        _need(f"{item}: {f}", p, "id", "connector", "pinout")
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
                if not _num(pw.get("v")):
                    _fail(item, f"{f}.power", "a source gives v")
            elif pw.get("role") == "sink":
                _range(item, f"{f}.power", pw.get("range"))
            else:
                _fail(item, f"{f}.power", "role must be source or sink")
        for a in p.get("i2c_addresses") or []:
            if not (isinstance(a, str) and ADDR_RE.fullmatch(a) and 0x08 <= int(a, 16) <= 0x77):
                _fail(item, f"{f}.i2c_addresses", f"{a!r} is not a 7-bit address in 0x08 to 0x77")
        # Every port field but its id is a fact, so a new or misspelled field needs a cite too.
        facts |= {f"{f}.{k}": v for k, v in p.items() if k != "id"}
    _cites(item, d, facts, lib["sources"])


# ---------------------------------------------------------------- compat


def _pinkey(p: str) -> tuple[int, str]:
    return (int(p), "") if p.isdigit() else (1 << 30, p)


def _agree(x: str, y: str) -> bool:
    """Two joined pins agree: the same signal, a TX on an RX, or either one not connected."""
    if "NC" in (x, y):
        return True
    if {x, y} <= {"TX", "RX"}:
        return x != y
    return x == y


def _port(lib: dict, ref: str) -> tuple[str, dict]:
    dev, sep, pid = ref.partition(":")
    if not sep:
        raise Refused(f"{ref!r}: write DEVICE:PORT")
    d = lib["devices"].get(dev)
    if d is None:
        raise Refused(f"unknown device {dev!r}; see gantrel-parts devices")
    for p in d["ports"]:
        if p["id"] == pid:
            return dev, p
    raise Refused(f"{dev} has no port {pid!r}; its ports: {', '.join(p['id'] for p in d['ports'])}")


def _mate(lib: dict, x: str, y: str) -> dict | None:
    """Connector x's pins to connector y's when the two plug together, else None."""
    for m in lib["mates"]:
        if (m["a"], m["b"]) == (x, y):
            return {a: b for a, b in m["wires"]}
        if (m["b"], m["a"]) == (x, y):
            return {b: a for a, b in m["wires"]}
    return None


def _paths(lib: dict, ca: str, cb: str) -> list[tuple[str, dict]]:
    """(via, a pin -> b pin): the direct mate first, then each cable by id that fits both ends."""
    out = []
    m = _mate(lib, ca, cb)
    if m is not None:
        out.append(("mate", m))
    for cid in sorted(lib["cables"]):
        c = lib["cables"][cid]
        fwd = {a: b for a, b in c["wires"]}
        back = {b: a for a, b in fwd.items()}
        for e0, e1, w in ((c["ends"][0], c["ends"][1], fwd), (c["ends"][1], c["ends"][0], back)):
            ma, mb = _mate(lib, ca, e0), _mate(lib, e1, cb)
            if ma is not None and mb is not None:
                out.append((cid, {pa: mb[w[x]] for pa, x in ma.items() if x in w and w[x] in mb}))
                break
    return out


def _power(pa: dict | None, pb: dict | None) -> tuple[str | None, str | None]:
    """(why the supplies clash, a note) for two ports' power pins of the same signal."""
    if not pa or not pb or pa["signal"] != pb["signal"]:
        return None, None
    sig = pa["signal"]
    if pa["role"] == pb["role"] == "source":
        return f"both ports supply {sig}: two sources joined on {sig}", None
    if pa["role"] == pb["role"] == "sink":
        return None, f"neither port supplies {sig}; the bus needs a source"
    src, snk = (pa, pb) if pa["role"] == "source" else (pb, pa)
    lo, hi = snk["range"]
    if not lo <= src["v"] <= hi:
        return f"{src['v']:g} V on {sig} is outside the sink's {lo:g} to {hi:g} V", None
    return None, None


def _by_name(sa: dict, sb: dict) -> list[dict] | None:
    """Pins paired by signal name, when every data signal on one side has a match on the other."""
    da = {s for s in sa.values() if s not in POWER | {"GND", "NC"}}
    db = {s for s in sb.values() if s not in POWER | {"GND", "NC"}}
    small, big = (da, db) if len(da) <= len(db) else (db, da)
    if not small or not all(any(_agree(s, t) and "NC" not in (s, t) for t in big) for s in small):
        return None
    rows = []
    for p in sorted(sa, key=_pinkey):
        q = next((q for q in sorted(sb, key=_pinkey) if "NC" not in (sa[p], sb[q]) and _agree(sa[p], sb[q])), None)
        if q is not None:
            rows.append({"a_pin": p, "a_signal": sa[p], "b_pin": q, "b_signal": sb[q]})
    return rows


def compat(lib: dict, a: str, b: str) -> dict:
    """Whether port `a` ("device:port") connects to port `b`: direct, cable, adapter or no, and why."""
    da, pa = _port(lib, a)
    db, pb = _port(lib, b)
    if da == db:
        raise Refused(f"both ports are on {da}; compat joins two devices")
    sa, sb = lib["pinouts"][pa["pinout"]]["pins"], lib["pinouts"][pb["pinout"]]["pins"]
    clash, note = _power(pa.get("power"), pb.get("power"))
    out: dict = {"a": a, "b": b, "result": "no", "via": None, "wiring": [], "needs": [], "reasons": [],
                 "notes": [note] if note else []}
    if clash:
        out["reasons"].append(clash)
        return out
    paths = _paths(lib, pa["connector"], pb["connector"])
    for via, m in paths:
        rows = [{"a_pin": p, "a_signal": sa[p], "b_pin": m[p], "b_signal": sb[m[p]]} for p in sorted(m, key=_pinkey)]
        bad = [r for r in rows if not _agree(r["a_signal"], r["b_signal"])]
        if bad:
            out["reasons"].append(f"{via}: " + "; ".join(
                f"pin {r['a_pin']} {r['a_signal']} meets pin {r['b_pin']} {r['b_signal']}" for r in bad))
            continue
        out.update(result="direct" if via == "mate" else "cable", via=via, wiring=rows)
        break
    else:
        if not paths:
            out["reasons"].append(f"no mate or cable listed joins {pa['connector']} and {pb['connector']}")
        rows = _by_name(sa, sb)
        if rows is None:
            out["reasons"].append("no data signal on one port matches the other")
            return out
        out.update(result="adapter", wiring=rows, needs=["wiring"])
    la, lb = pa.get("logic_v"), pb.get("logic_v")
    if la and lb and max(la[0], lb[0]) > min(la[1], lb[1]):
        out["result"] = "adapter"
        out["needs"] = sorted(set(out["needs"]) | {"level shifter"})
        out["reasons"].append(f"logic {la[0]:g} to {la[1]:g} V and {lb[0]:g} to {lb[1]:g} V do not overlap")
    return out
