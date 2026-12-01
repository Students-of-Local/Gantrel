"""A product: devices joined by connections, checked as a whole (`gantrel-parts product check`).

`compat` judges two ports. A product joins many, and some faults show only across a whole bus: two
supplies meeting through a sensor's pass-through port, two sensors at one I2C address, or more current
drawn than the supply gives. A port joined to others by connections, or by a board's own `buses`, is on
one bus.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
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
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise Refused(f"product: not valid JSON: {e}") from None
    except OSError as e:
        raise Refused(f"{path}: cannot read it: {e.strerror or e}") from None
    validate(prod, lib)
    return prod


# Refused in text that lands in exported files. Private-use glyphs (Co) are allowed: icon fonts use them.
NOT_PLAIN = ("Cc", "Cf", "Cs", "Cn", "Zl", "Zp")
PLAIN_RULE = "control, format, unassigned or line-separator characters"


def _plain(s: str) -> bool:
    return not any(unicodedata.category(ch) in NOT_PLAIN for ch in s)


def validate(prod: Any, lib: dict) -> None:
    if not isinstance(prod, dict):
        raise Refused("product: must be a JSON object")
    if set(prod) - KEYS:
        raise Refused(f"product: unknown keys {sorted(set(prod) - KEYS)}; allowed: {sorted(KEYS)}")
    if not (isinstance(prod.get("name"), str) and prod["name"]) \
            or not _plain(prod["name"]):
        raise Refused(f"product: name: must be a non-empty string without {PLAIN_RULE}")
    devs = prod.get("devices")
    if not (isinstance(devs, dict) and devs):
        raise Refused("product: devices: must map instance names to device ids")
    for inst, dev in devs.items():
        if not NAME_RE.fullmatch(inst):
            raise Refused(f"product: devices: {inst!r} must be lowercase letters, digits and dashes, 1 to 32")
        if not isinstance(dev, str) or dev not in lib["devices"]:
            raise Refused(f"product: devices.{inst}: unknown device {dev!r}; see gantrel-parts devices")
    conns = prod.get("connections")
    if not isinstance(conns, list):
        raise Refused("product: connections: must be a list")
    for i, c in enumerate(conns):
        if not (isinstance(c, dict) and set(c) == {"a", "b"} and all(isinstance(v, str) for v in c.values())):
            raise Refused(f"product: connections[{i}]: must be {{\"a\": \"inst:port\", \"b\": \"inst:port\"}}")
        for ref in (c["a"], c["b"]):
            devices._port(lib, ref, devs)
        if c["a"].partition(":")[0] == c["b"].partition(":")[0]:
            raise Refused(f"product: connections[{i}]: both ends are on {c['a'].partition(':')[0]}")
    i2c = prod.get("i2c", {})
    if not isinstance(i2c, dict):
        raise Refused("product: i2c: must map instance names to addresses")
    for inst, addr in i2c.items():
        if inst not in devs:
            raise Refused(f"product: i2c: unknown instance {inst!r}")
        if not (isinstance(addr, str) and devices.ADDR_RE.fullmatch(addr) and 0x08 <= int(addr, 16) <= 0x77):
            raise Refused(f"product: i2c.{inst}: {addr!r} must be a 7-bit address written 0x08 to 0x77")
    enc = prod.get("enclosure")
    if enc is not None:
        if not (isinstance(enc, str) and enc) or Path(enc).is_absolute() or enc.startswith(("/", "\\")) \
                or ".." in PurePosixPath(enc.replace("\\", "/")).parts \
                or not _plain(enc):
            raise Refused(f"product: enclosure: must be a path relative to the product file, without .. or "
                          f"{PLAIN_RULE}")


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
    """Give each instance one of its addresses, none shared, or None when no such choice exists. Pinned
    instances keep theirs; the rest try their lowest address first. This is bipartite matching (augmenting
    paths), so a product that can't fit fails in polynomial time instead of trying every order."""
    if len({int(a, 16) for a in fixed.values()}) < len(fixed):
        return None
    owner = {int(a, 16): i for i, a in fixed.items()}
    got = dict(fixed)

    def place(i: str, seen: set[int]) -> bool:
        mine = sorted(opts[i], key=lambda s: int(s, 16))
        for a in mine:  # the lowest free address first
            if int(a, 16) not in owner:
                owner[int(a, 16)], got[i] = i, a
                return True
        for a in mine:  # else move a device that has another free choice
            k = int(a, 16)
            if k not in seen:
                seen.add(k)
                if owner[k] not in fixed and place(owner[k], seen):
                    owner[k], got[i] = i, a
                    return True
        return False

    return got if all(place(i, set()) for i in order) else None


def check(lib: dict, prod: dict, base: Path) -> dict:
    """Judge every connection and every bus; `base` is the folder the product file is in."""
    names = prod["devices"]
    findings: list[dict] = []

    def add(level: str, text: str, bus: int | None = None) -> None:
        findings.append({"level": level, "bus": bus, "text": f"bus {bus}: {text}" if bus else text})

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
            # The bus pass judges power, so compat's pairwise power notes are dropped; missing data stays a note.
            if n.startswith(devices.SINKS_NOTE) or devices.POWER_UNKNOWN in n:
                continue
            add("note" if devices.LOGIC_UNKNOWN in n else "warn", f"{a} to {b}: {n}")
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
    direct = {frozenset((c["a"], c["b"])) for c in prod["connections"]}
    pinned = prod.get("i2c", {})
    checked: set[str] = set()
    supplies: dict[tuple[str, str], list[int]] = {}
    sinks_on: dict[tuple[str, str], list[int]] = {}
    for n, ports in enumerate(buses, 1):
        # Every port an instance has on this bus counts, not only the first.
        at = {r: port(r) for r in ports}
        on = {i: [at[r] for r in ports if r.partition(":")[0] == i]
              for i in sorted({r.partition(":")[0] for r in ports})}
        carries = {i: {s for p in ps for s in lib["pinouts"][p["pinout"]]["pins"].values()} for i, ps in on.items()}
        signals = set().union(*carries.values())
        out: dict = {"ports": ports, "i2c": {}, "power": {}}
        # compat judges each joined pair; this catches ports that share data lines only through a pass-through.
        talkers = [(r, p["logic_v"]) for r, p in at.items() if p.get("logic_v")
                   and set(lib["pinouts"][p["pinout"]]["pins"].values()) - devices.NOT_DATA]
        for x, (ra, la) in enumerate(talkers):
            for rb, lb in talkers[x + 1:]:
                if (ra.partition(":")[0] != rb.partition(":")[0] and frozenset((ra, rb)) not in direct
                        and max(la[0], lb[0]) > min(la[1], lb[1])):
                    add("warn", f"{ra} at {la[0]:g} to {la[1]:g} V and {rb} at {lb[0]:g} to {lb[1]:g} V share data "
                                "lines, but their logic levels do not overlap; add a level shifter", n)
        if "SDA" in signals:
            talk = sorted(i for i in on if "SDA" in carries[i])
            if not any(lib["devices"][names[i]]["kind"] == "board" for i in talk):
                add("error", f"no board on the I2C bus to control it ({', '.join(talk)})", n)
            opts = {i: sorted({a for p in on[i] for a in p.get("i2c_addresses") or []}, key=lambda s: int(s, 16))
                    for i in talk}
            for i in sorted(i for i in talk if not opts[i] and lib["devices"][names[i]]["kind"] != "board"):
                add("note", f"{i} does not publish its I2C address; the address check leaves it out", n)
            opts = {i: o for i, o in opts.items() if o}
            fixed = {}
            for i in sorted(set(pinned) & set(opts)):
                checked.add(i)
                match = [a for a in opts[i] if int(a, 16) == int(pinned[i], 16)]
                if match:
                    fixed[i] = match[0]
                else:
                    add("error", f"{i} at {pinned[i]} is not one of {', '.join(opts[i])}", n)
            got = _assign([i for i in sorted(opts) if i not in pinned], opts, fixed)
            if got is None:
                clash = [i for i in sorted(opts) if any(set(opts[i]) & set(opts[j]) for j in opts if j != i)]
                add("error", "no I2C address is free for every device: "
                             + "; ".join(f"{i} can use {', '.join(opts[i])}" for i in clash), n)
            else:
                out["i2c"] = dict(sorted(got.items()))
        for sig in sorted(signals & devices.POWER):
            rated, unrated = {}, []
            for i, ps in on.items():
                w = next((p["power"] for p in ps if (p.get("power") or {}).get("signal") == sig), None)
                if w is not None:
                    rated[i] = w
                elif sig in carries[i]:
                    if lib["devices"][names[i]]["kind"] == "board":  # only a board may be an unrated supply
                        unrated.append(i)
                    add("note", f"{i} does not publish what it does on {sig}; the {sig} checks leave it out", n)
            src = sorted(i for i, w in rated.items() if w["role"] == "source")
            sinks = sorted(i for i, w in rated.items() if w["role"] == "sink")
            if not src and unrated:  # missing data is a note, not a fault
                add("note", f"nothing that publishes its power supplies {sig}; check {', '.join(unrated)}", n)
                continue
            if not src:
                add("error", f"nothing supplies {sig}", n)
                continue
            if len(src) > 1:
                add("error", f"{', '.join(src)} all supply {sig}; a rail takes one source", n)
                continue
            s, v, cap = src[0], rated[src[0]]["v"], rated[src[0]].get("max_ma")
            supplies.setdefault((s, sig), []).append(n)
            for i in sinks:
                sinks_on.setdefault((i, sig), []).append(n)
                lo, hi = rated[i]["range"]
                if not lo <= v <= hi:
                    add("error", f"{v:g} V on {sig} from {s} is outside {i}'s {lo:g} to {hi:g} V", n)
            draws = {i: lib["devices"][names[i]].get("draw_ma") for i in sinks}
            total = sum(d for d in draws.values() if d is not None)
            for i in sorted(i for i, d in draws.items() if d is None):
                add("note", f"{i} does not publish its current; the {sig} budget leaves it out", n)
            if cap is None:
                add("note", f"{s} does not publish how much current it gives on {sig}", n)
            elif total > cap:
                add("error", f"{sig} draws {total:g} of {cap:g} mA from {s}", n)
            out["power"][sig] = {"source": s, "v": v, "draw_ma": total, "max_ma": cap}
        out_buses.append(out)
    for i in sorted(set(pinned) - checked):
        add("warn", f"{i} is pinned to {pinned[i]}, but it is on no I2C bus with a published address list, "
                    "so the pin was not checked")
    for (i, sig), ns in sorted(supplies.items()):
        if len(ns) > 1:
            add("note", f"{i} supplies {sig} on buses {', '.join(map(str, ns))}; each bus is budgeted alone, "
                        "so add them up if one regulator feeds them")
    for (i, sig), ns in sorted(sinks_on.items()):
        if len(ns) > 1 and lib["devices"][names[i]].get("draw_ma") is not None:
            add("note", f"{i} draws on {sig} from buses {', '.join(map(str, ns))}; its whole draw counts on each")

    enc = prod.get("enclosure")
    if enc is not None:
        # Resolve links first, so the check never says whether a file outside the product folder exists.
        target = Path(os.path.realpath(base / enc))
        if not target.is_relative_to(os.path.realpath(base)):
            add("error", f"enclosure {enc} leads outside the product folder")
        elif not target.exists():
            add("error", f"enclosure {enc} does not exist next to the product file")
        elif not target.is_file():
            add("error", f"enclosure {enc} is not a regular file")
    findings.sort(key=lambda f: (LEVELS.index(f["level"]), f["bus"] or 0, f["text"]))
    fail = any(f["level"] == "error" for f in findings)
    return {"ok": True, "result": "fail" if fail else "pass", "name": prod["name"], "connections": conns,
            "buses": out_buses, "findings": findings}
