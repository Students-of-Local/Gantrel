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


def _positive_or_null(item: str, field: str, v: Any) -> None:
    if v is not None and not (_num(v) and v > 0):
        _fail(item, field, "must be a positive number or null")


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
    h = d.get("holes")
    if h is not None and not (isinstance(h, dict) and set(h) == {"count", "diameter_mm"}
                              and isinstance(h["count"], int) and not isinstance(h["count"], bool) and h["count"] > 0
                              and (h["diameter_mm"] is None or (_num(h["diameter_mm"]) and h["diameter_mm"] > 0))):
        _fail(item, "holes", "must be {count, diameter_mm}: a positive count, a positive diameter or null")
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
                if set(pw) - {"signal", "role", "v", "max_ma"}:
                    _fail(item, f"{f}.power", "a source has only signal, role, v and max_ma")
                _positive_or_null(item, f"{f}.power.max_ma", pw.get("max_ma"))
            elif pw.get("role") == "sink":
                _range(item, f"{f}.power", pw.get("range"))
                if set(pw) - {"signal", "role", "range"}:
                    _fail(item, f"{f}.power", "a sink has only signal, role and range")
            else:
                _fail(item, f"{f}.power", "role must be source or sink")
        for a in p.get("i2c_addresses") or []:
            if not (isinstance(a, str) and ADDR_RE.fullmatch(a) and 0x08 <= int(a, 16) <= 0x77):
                _fail(item, f"{f}.i2c_addresses", f"{a!r} is not a 7-bit address in 0x08 to 0x77")
        # Every port field but its id is a fact, so a new or misspelled field needs a cite too.
        facts |= {f"{f}.{k}": v for k, v in p.items() if k != "id"}
    _positive_or_null(item, "draw_ma", d.get("draw_ma"))
    buses = d.get("buses")
    if buses is not None:
        if not (isinstance(buses, list) and all(isinstance(b, list) and len(b) >= 2
                                                and all(isinstance(x, str) for x in b) for b in buses)):
            _fail(item, "buses", "must be a list of port-id lists, each with two or more ports")
        seen = [x for b in buses for x in b]
        if set(seen) - set(ids) or len(seen) != len(set(seen)):
            _fail(item, "buses", "each port must exist and be on at most one bus")
        pinout = {p["id"]: p["pinout"] for p in d["ports"]}
        for b in buses:
            if len({pinout[x] for x in b}) > 1:
                _fail(item, "buses", f"ports {', '.join(b)} must share one pinout to be wired pin for pin")
    _cites(item, d, facts, lib["sources"])


# ---------------------------------------------------------------- compat

# Signals that only work together: half of one of these buses is no bus. (TX and RX are not grouped: a
# transmit-only device, such as a GPS, is a real UART.)
GROUPS = (frozenset({"SDA", "SCL"}), frozenset({"D+", "D-"}))
NOT_DATA = POWER | {"GND", "NC"}
SINKS_NOTE = "neither port supplies"  # a pairwise note; a product check judges power over the whole bus
# Notes for data a port leaves out; a product check matches on these.
POWER_UNKNOWN = "does not publish what it does on"
LOGIC_UNKNOWN = "does not publish its logic level"


def cite_keys(obj: dict) -> list[str]:
    """Every source key an item's `cite` names, sorted."""
    return sorted({k for v in (obj.get("cite") or {}).values() for k in ([v] if isinstance(v, str) else v)})


def _pinkey(p: str) -> tuple[int, str]:
    return (int(p), "") if p.isdigit() else (1 << 30, p)


def _agree(x: str, y: str) -> bool:
    """Two joined pins agree: the same signal (NC on NC), or a TX on an RX."""
    if {x, y} <= {"TX", "RX"}:
        return x != y
    return x == y


def _port(lib: dict, ref: str, names: dict | None = None) -> tuple[str, dict]:
    """(the ref's left side, the port). With `names`, the left side is an instance mapped to a device id."""
    left, sep, pid = ref.partition(":")
    if not sep:
        raise Refused(f"{ref!r}: write DEVICE:PORT")
    if names is not None and left not in names:
        raise Refused(f"unknown instance {left!r}")
    dev = names[left] if names is not None else left
    d = lib["devices"].get(dev)
    if d is None:
        raise Refused(f"unknown device {dev!r}; see gantrel-parts devices")
    for p in d["ports"]:
        if p["id"] == pid:
            return left, p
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
    """(via, a pin -> b pin): the direct mate first, then each cable by id, each way round that fits."""
    out = []
    m = _mate(lib, ca, cb)
    if m is not None:
        out.append(("mate", m))
    for cid in sorted(lib["cables"]):
        c = lib["cables"][cid]
        fwd = {a: b for a, b in c["wires"]}
        back = {b: a for a, b in fwd.items()}
        seen: list[dict] = []
        for e0, e1, w in ((c["ends"][0], c["ends"][1], fwd), (c["ends"][1], c["ends"][0], back)):
            ma, mb = _mate(lib, ca, e0), _mate(lib, e1, cb)
            if ma is not None and mb is not None:
                path = {pa: mb[w[x]] for pa, x in ma.items() if x in w and w[x] in mb}
                if path not in seen:
                    seen.append(path)
                    out.append((cid, path))
    return out


def _judge(rows: list[dict], a: str, sa: dict, b: str, sb: dict) -> list[str]:
    """Why a path fails: a wire joining signals that differ, or a live pin on either port with no wire."""
    why = [f"pin {r['a_pin']} {r['a_signal']} meets pin {r['b_pin']} {r['b_signal']}"
           for r in rows if not _agree(r["a_signal"], r["b_signal"])]
    for ref, pins, wired in ((a, sa, {r["a_pin"] for r in rows}), (b, sb, {r["b_pin"] for r in rows})):
        why += [f"{ref} pin {p} {pins[p]} has no wire"
                for p in sorted(pins, key=_pinkey) if pins[p] != "NC" and p not in wired]
    return why


def _power(pa: dict, pb: dict) -> tuple[str | None, str | None]:
    """(why the supplies clash, a note) for two ports' ratings on one joined rail."""
    sig = pa["signal"]
    if pa["role"] == pb["role"] == "source":
        return f"both ports supply {sig}: two sources joined on {sig}", None
    if pa["role"] == pb["role"] == "sink":
        return None, f"{SINKS_NOTE} {sig}; the bus needs a source"
    src, snk = (pa, pb) if pa["role"] == "source" else (pb, pa)
    lo, hi = snk["range"]
    if not lo <= src["v"] <= hi:
        return f"{src['v']:g} V on {sig} is outside the sink's {lo:g} to {hi:g} V", None
    return None, None


def _rails(rows: list[dict], a: str, pa: dict, b: str, pb: dict) -> tuple[list[str], list[str]]:
    """(clashes, notes) for every power rail the wiring joins; an unrated side gets a note, not a pass."""
    clash, notes = [], []
    for sig in sorted({r["a_signal"] for r in rows if r["a_signal"] in POWER and r["b_signal"] == r["a_signal"]}):
        wa = pa.get("power") if (pa.get("power") or {}).get("signal") == sig else None
        wb = pb.get("power") if (pb.get("power") or {}).get("signal") == sig else None
        if wa and wb:
            why, note = _power(wa, wb)
            clash += [why] if why else []
            notes += [note] if note else []
        notes += [f"{ref} {POWER_UNKNOWN} {sig}; check before joining"
                  for ref, w in ((a, wa), (b, wb)) if w is None]
    return clash, notes


def _by_name(sa: dict, sb: dict) -> tuple[list[dict] | None, str | None]:
    """Pins paired by signal name, or why they can't be: every data signal on the port with fewer must find
    a match, a bus goes whole, and two power-only ports pair when they share a rail."""
    da = {s for s in sa.values() if s not in NOT_DATA}
    db = {s for s in sb.values() if s not in NOT_DATA}
    if not da and not db:
        if not set(sa.values()) & set(sb.values()) & POWER:
            return None, "the ports share no signal"
    else:
        small, big = (da, db) if len(da) <= len(db) else (db, da)
        if not small or not all(any(_agree(s, t) for t in big) for s in small):
            return None, "no data signal on one port matches the other"
        for g in GROUPS:
            if small & g and not g <= small:
                have, lack = " and ".join(sorted(small & g)), " and ".join(sorted(g - small))
                return None, f"{have} without {lack}: the bus needs both"
    rows = []
    for p in sorted(sa, key=_pinkey):
        q = next((q for q in sorted(sb, key=_pinkey) if sa[p] != "NC" and _agree(sa[p], sb[q])), None)
        if q is not None:
            rows.append({"a_pin": p, "a_signal": sa[p], "b_pin": q, "b_signal": sb[q]})
    return rows, None


def compat(lib: dict, a: str, b: str, names: dict | None = None) -> dict:
    """Whether port `a` ("device:port") connects to port `b`: direct, cable, adapter or no, and why. With
    `names` ({instance: device id}) the refs are "instance:port", so two copies of one board can be joined."""
    da, pa = _port(lib, a, names)
    db, pb = _port(lib, b, names)
    if da == db:
        raise Refused(f"both ports are on {da}; compat joins two devices")
    sa, sb = lib["pinouts"][pa["pinout"]]["pins"], lib["pinouts"][pb["pinout"]]["pins"]
    out: dict = {"a": a, "b": b, "result": "no", "via": None, "wiring": [], "needs": [], "reasons": [], "notes": []}
    paths = _paths(lib, pa["connector"], pb["connector"])
    for via, m in paths:
        rows = [{"a_pin": p, "a_signal": sa[p], "b_pin": m[p], "b_signal": sb[m[p]]} for p in sorted(m, key=_pinkey)]
        clash, notes = _rails(rows, a, pa, b, pb)
        why = _judge(rows, a, sa, b, sb) + clash
        if why:
            out["reasons"].append(f"{via}: " + "; ".join(why))
            continue
        out.update(result="direct" if via == "mate" else "cable", via=via, wiring=rows, notes=notes)
        break
    else:
        if not paths:
            out["reasons"].append(f"no mate or cable listed joins {pa['connector']} and {pb['connector']}")
        rows, why = _by_name(sa, sb)
        if rows is None:
            out["reasons"].append(why)
            return out
        clash, notes = _rails(rows, a, pa, b, pb)
        if clash:
            out["reasons"] += clash
            return out
        out.update(result="adapter", wiring=rows, needs=["wiring"], notes=notes)
    la, lb = pa.get("logic_v"), pb.get("logic_v")
    data = any(r["a_signal"] not in NOT_DATA for r in out["wiring"])
    if data and la and lb and max(la[0], lb[0]) > min(la[1], lb[1]):
        out["result"] = "adapter"
        out["needs"] = sorted(set(out["needs"]) | {"level shifter"})
        out["reasons"].append(f"logic {la[0]:g} to {la[1]:g} V and {lb[0]:g} to {lb[1]:g} V do not overlap")
    if data:
        out["notes"] += [f"{ref} {LOGIC_UNKNOWN}; check before joining"
                         for ref, lv in ((a, la), (b, lb)) if lv is None]
    out["notes"] = sorted(set(out["notes"]))
    return out
