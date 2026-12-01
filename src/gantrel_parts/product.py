"""A product: devices joined by connections, checked as a whole (`gantrel-parts product check`).

`compat` judges two ports. A product joins many, and some faults show only across a whole bus: two
supplies meeting through a sensor's pass-through port, two sensors at one I2C address, or more current
drawn than the supply gives. A port joined to others by connections, or by a board's own `buses`, is on
one bus.
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from typing import Any

from . import devices
from .catalog import Refused

NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,31}")
KEYS = {"name", "devices", "connections", "i2c", "enclosure"}
LEVELS = ("error", "warn", "note")


def _no_dupes(pairs: list[tuple[str, Any]]) -> dict:
    keys = [k for k, _ in pairs]
    for k in keys:
        if keys.count(k) > 1:
            raise Refused(f"product: duplicate key {k!r}")
    return dict(pairs)


def load(path: str | Path, lib: dict) -> dict:
    """Read and validate a product file; a malformed one raises Refused naming the field."""
    try:
        prod = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_no_dupes)
    except FileNotFoundError:
        raise Refused(f"{path}: no such file") from None
    except json.JSONDecodeError as e:
        raise Refused(f"product: not valid JSON: {e}") from None
    validate(prod, lib)
    return prod


def validate(prod: Any, lib: dict) -> None:
    if not isinstance(prod, dict):
        raise Refused("product: must be a JSON object")
    if set(prod) - KEYS:
        raise Refused(f"product: unknown keys {sorted(set(prod) - KEYS)}; allowed: {sorted(KEYS)}")
    if not (isinstance(prod.get("name"), str) and prod["name"]):
        raise Refused("product: name: must be a non-empty string")
    devs = prod.get("devices")
    if not (isinstance(devs, dict) and devs):
        raise Refused("product: devices: must map instance names to device ids")
    for inst, dev in devs.items():
        if not NAME_RE.fullmatch(inst):
            raise Refused(f"product: devices: {inst!r} must be lowercase letters, digits and dashes, 1 to 32")
        if dev not in lib["devices"]:
            raise Refused(f"product: devices.{inst}: unknown device {dev!r}; see gantrel-parts devices")
    conns = prod.get("connections")
    if not isinstance(conns, list):
        raise Refused("product: connections: must be a list")
    for i, c in enumerate(conns):
        if not (isinstance(c, dict) and set(c) == {"a", "b"} and all(isinstance(v, str) for v in c.values())):
            raise Refused(f"product: connections[{i}]: must be {{\"a\": \"inst:port\", \"b\": \"inst:port\"}}")
        for ref in (c["a"], c["b"]):
            devices._port(lib, ref, devs)
    i2c = prod.get("i2c", {})
    if not isinstance(i2c, dict):
        raise Refused("product: i2c: must map instance names to addresses")
    for inst, addr in i2c.items():
        if inst not in devs:
            raise Refused(f"product: i2c: unknown instance {inst!r}")
        if not (isinstance(addr, str) and devices.ADDR_RE.fullmatch(addr)):
            raise Refused(f"product: i2c.{inst}: {addr!r} must be written 0x..")
    enc = prod.get("enclosure")
    if enc is not None:
        if not (isinstance(enc, str) and enc) or Path(enc).is_absolute() or enc.startswith(("/", "\\")) \
                or ".." in PurePosixPath(enc.replace("\\", "/")).parts:
            raise Refused("product: enclosure: must be a path relative to the product file, without ..")


class _Union:
    def __init__(self, items: list[str]):
        self.up = {x: x for x in items}

    def find(self, x: str) -> str:
        while self.up[x] != x:
            self.up[x] = self.up[self.up[x]]
            x = self.up[x]
        return x

    def join(self, x: str, y: str) -> None:
        self.up[self.find(x)] = self.find(y)


def _assign(order: list[str], opts: dict[str, list[str]], fixed: dict[str, str]) -> dict[str, str] | None:
    """Give each instance one of its addresses, none shared: pinned ones first, then the lowest free."""
    out = dict(fixed)
    if len({int(a, 16) for a in fixed.values()}) < len(fixed):
        return None

    def go(i: int) -> bool:
        if i == len(order):
            return True
        taken = {int(a, 16) for a in out.values()}
        for a in sorted(opts[order[i]], key=lambda s: int(s, 16)):
            if int(a, 16) not in taken:
                out[order[i]] = a
                if go(i + 1):
                    return True
                del out[order[i]]
        return False

    return out if go(0) else None


def check(lib: dict, prod: dict, base: Path) -> dict:
    """Judge every connection and every bus; `base` is the folder the product file is in."""
    names = prod["devices"]
    findings: list[dict] = []

    def add(level: str, text: str) -> None:
        findings.append({"level": level, "text": text})

    def port(ref: str) -> dict:
        return devices._port(lib, ref, names)[1]

    conns, refs = [], []
    for c in prod["connections"]:
        a, b = c["a"], c["b"]
        refs += [a, b]
        r = devices.compat(lib, a, b, names=names)
        conns.append({"a": a, "b": b, "result": r["result"], "via": r["via"], "needs": r["needs"]})
        if r["result"] == "no":
            add("error", f"{a} to {b}: " + "; ".join(r["reasons"]))
        elif r["result"] == "adapter":
            add("warn", f"{a} to {b} needs: {', '.join(r['needs'])}")
        for n in r["notes"]:
            if not n.startswith(devices.SINKS_NOTE):
                add("warn", f"{a} to {b}: {n}")
    for ref in sorted(set(refs)):
        if refs.count(ref) > 1:
            add("error", f"{ref} is in {refs.count(ref)} connections; a port takes one plug")
    joined = {ref.partition(":")[0] for ref in refs}
    for inst in sorted(set(names) - joined):
        add("warn", f"{inst} is not connected")

    every = [f"{i}:{p['id']}" for i in sorted(names) for p in lib["devices"][names[i]]["ports"]]
    u = _Union(every)
    for c in prod["connections"]:
        u.join(c["a"], c["b"])
    for inst in names:
        for bus in lib["devices"][names[inst]].get("buses") or []:
            for p in bus[1:]:
                u.join(f"{inst}:{bus[0]}", f"{inst}:{p}")
    groups: dict[str, list[str]] = {}
    for ref in every:
        groups.setdefault(u.find(ref), []).append(ref)
    buses = sorted((sorted(g) for g in groups.values() if set(g) & set(refs)), key=lambda g: g[0])

    out_buses = []
    pinned = prod.get("i2c", {})
    for n, ports in enumerate(buses, 1):
        pins = {ref: lib["pinouts"][port(ref)["pinout"]]["pins"] for ref in ports}
        signals = {s for ps in pins.values() for s in ps.values()}
        insts = sorted({ref.partition(":")[0] for ref in ports})
        first = {i: port(next(r for r in ports if r.startswith(f"{i}:"))) for i in insts}
        out: dict = {"ports": ports, "i2c": {}, "power": {}}
        if "SDA" in signals:
            opts = {i: first[i]["i2c_addresses"] for i in insts if first[i].get("i2c_addresses")}
            fixed = {}
            for i in sorted(set(pinned) & set(opts)):
                match = [a for a in opts[i] if int(a, 16) == int(pinned[i], 16)]
                if match:
                    fixed[i] = match[0]
                else:
                    add("error", f"bus {n}: {i} at {pinned[i]} is not one of {', '.join(opts[i])}")
            order = [i for i in sorted(opts) if i not in pinned]
            got = _assign(order, opts, fixed)
            if got is None:
                clash = [i for i in sorted(opts) if any(set(opts[i]) & set(opts[j]) for j in opts if j != i)]
                add("error", f"bus {n}: no I2C address is free for every device: "
                             + "; ".join(f"{i} can use {', '.join(opts[i])}" for i in clash))
            else:
                out["i2c"] = dict(sorted(got.items()))
        for sig in sorted(signals & devices.POWER):
            rated = {i: first[i]["power"] for i in insts
                     if (first[i].get("power") or {}).get("signal") == sig}
            src = sorted(i for i, w in rated.items() if w["role"] == "source")
            sinks = sorted(i for i, w in rated.items() if w["role"] == "sink")
            if not src:
                add("error", f"bus {n}: nothing supplies {sig}")
                continue
            if len(src) > 1:
                add("error", f"bus {n}: {', '.join(src)} all supply {sig}; a rail takes one source")
                continue
            s, v, cap = src[0], rated[src[0]]["v"], rated[src[0]].get("max_ma")
            for i in sinks:
                lo, hi = rated[i]["range"]
                if not lo <= v <= hi:
                    add("error", f"bus {n}: {v:g} V on {sig} from {s} is outside {i}'s {lo:g} to {hi:g} V")
            draws = {i: lib["devices"][names[i]].get("draw_ma") for i in sinks}
            total = sum(d for d in draws.values() if d is not None)
            for i in sorted(i for i, d in draws.items() if d is None):
                add("note", f"bus {n}: {i} does not publish its current; the {sig} budget leaves it out")
            if cap is None:
                add("note", f"bus {n}: {s} does not publish how much current it gives on {sig}")
            elif total > cap:
                add("error", f"bus {n}: {sig} draws {total:g} of {cap:g} mA from {s}")
            out["power"][sig] = {"source": s, "v": v, "draw_ma": total, "max_ma": cap}
        out_buses.append(out)

    enc = prod.get("enclosure")
    if enc is not None and not (base / enc).exists():
        add("error", f"enclosure {enc} does not exist next to the product file")
    findings.sort(key=lambda f: (LEVELS.index(f["level"]), f["text"]))
    fail = any(f["level"] == "error" for f in findings)
    return {"ok": True, "result": "fail" if fail else "pass", "name": prod["name"], "connections": conns,
            "buses": out_buses, "findings": findings}
