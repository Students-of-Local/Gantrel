"""Compare user-supplied component quotes. Money is integer millionths of one currency."""
import argparse
from datetime import date
from decimal import Decimal
from itertools import product
import json
from math import prod
from pathlib import Path
import re


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def text(value):
    require(isinstance(value, str) and 0 < len(value) <= 256 and value.isprintable() and value == value.strip(),
            "expected nonblank text")
    return value


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(text(key) not in result, "duplicate key or reference")
        result[key] = value
    return result


def schema(row, fields):
    require(isinstance(row, dict) and row.keys() == set(fields.split()),
            "expected exactly " + fields)


def array(values):
    require(isinstance(values, list) and values, "expected nonempty array")
    return values


def mapping(values):
    require(isinstance(values, dict) and values, "expected nonempty object")
    return values


def count(value, minimum=0):
    require(type(value) is int and minimum <= value <= 10**15, "invalid integer count or amount")
    return value


def reading(value):
    require(type(value) in (int, Decimal) and Decimal(value).is_finite(), "invalid measurement")
    return value


def day(value):
    parsed = date.fromisoformat(text(value))
    require(parsed.isoformat() == value, "use YYYY-MM-DD")
    return parsed


def screen(job, group, offer):
    schema(offer, "mpn supplier datasheet quote footprint active pinout electrical mechanical "
                  "worst currency quoted valid_until days stock moq multiple tiers")
    for key in ("mpn", "supplier", "datasheet", "quote", "footprint"):
        text(offer[key])
    require(offer["currency"] == job["currency"] and offer["supplier"] in job["shipping"],
            "currency mismatch or missing shipping")
    failed = []
    for gate in ("active", "pinout", "electrical", "mechanical"):
        require(type(offer[gate]) is bool, "expected boolean " + gate)
        if not offer[gate]:
            failed.append(gate)
    if offer["footprint"] != group["footprint"]:
        failed.append("footprint")
    start, end = day(offer["quoted"]), day(offer["valid_until"])
    require(start <= end, "reversed quote dates")
    if not start <= day(job["as_of"]) <= end:
        failed.append("quote date")
    if count(offer["days"]) > job["max_days"]:
        failed.append("lead time")
    limits = mapping(group["limits"])
    require(mapping(offer["worst"]).keys() == limits.keys(), "missing or extra measurements")
    for key, rule in limits.items():
        direction, bound, unit = array(rule)
        text(unit)
        require(direction in ("min", "max"), "expected min or max")
        actual, bound = reading(offer["worst"][key]), reading(bound)
        if (direction == "min" and actual < bound) or (direction == "max" and actual > bound):
            failed.append(key)
    return failed


def line(offer, fitted, spares):
    pack, stock = count(offer["multiple"], 1), count(offer["stock"])
    need = max(fitted + spares, count(offer["moq"]))
    tiers = []
    for tier in array(offer["tiers"]):
        threshold, price = array(tier)
        count(threshold, 1)
        require(not tiers or threshold > tiers[-1][0], "tiers must increase")
        tiers.append((threshold, count(price)))
    # Within a flat price tier only its smallest legal order can improve cost.
    options = []
    for i, (threshold, price) in enumerate(tiers):
        qty = (max(need, threshold) + pack - 1) // pack * pack
        if qty <= stock and (i + 1 == len(tiers) or qty < tiers[i + 1][0]):
            options.append((qty * price, qty, price))
    if not options:
        return None
    amount, qty, price = min(options)
    return dict(fitted=fitted, spares=spares, order=qty, extra=qty - fitted - spares, unit=price, amount=amount)


def batch(job, size):
    lines, excluded, choices = {}, {}, []
    for group in job["groups"]:
        eligible = []
        for name, offer in group["offers"].items():
            failed = screen(job, group, offer)
            item = line(offer, size * len(group["refs"]), group["spares"])
            if item is None:
                failed.append("stock")
            if failed:
                excluded[name] = failed
                continue
            eligible.append(name)
            lines[name] = dict(item, refs=group["refs"], **{k: offer[k] for k in
                               ("supplier", "mpn", "days", "quote", "datasheet")})
        choices.append(eligible)

    require(prod(map(len, choices)) * len(choices) * len(job["batches"]) <= 100000, "too many combinations")
    build = job["fixed"] + size * job["per_board"]
    baskets = []
    for ids in product(*choices):
        cart = [lines[k] for k in ids]
        suppliers = sorted({item["supplier"] for item in cart})
        shipping = sum(job["shipping"][s] for s in suppliers)
        parts = sum(item["amount"] for item in cart)
        total = parts + shipping + build
        baskets.append(dict(offers=ids, parts=parts, shipping=shipping, build=build, total=total,
                            per_board_ceiling=(total + size - 1) // size, days=max(t["days"] for t in cart)))
    front, over = [], None
    for basket in sorted(baskets, key=lambda b: (b["total"], b["days"], b["offers"])):
        if basket["total"] > size * job["budget_each"]:
            if not front:
                over = basket
            break
        if not front or basket["days"] < front[-1]["days"] or (
                basket["days"] == front[-1]["days"] and basket["total"] == front[-1]["total"]):
            front.append(basket)
    return dict(boards=size, lines=lines, excluded=excluded, front=front, over_budget=over)


def compare(job):
    schema(job, "as_of currency batches budget_each max_days shipping fixed per_board fitted groups")
    require(re.fullmatch("[A-Z]{3}", text(job["currency"])), "expected currency code")
    for amount in [job["fixed"], job["per_board"], job["budget_each"], job["max_days"],
                   *mapping(job["shipping"]).values()]:
        count(amount)
    unique((key.casefold(), None) for key in job["shipping"])
    sizes = [count(n, 1) for n in array(job["batches"])]
    require(len(sizes) == len(set(sizes)) <= 32, "use up to 32 distinct lot sizes")
    fitted = unique((text(r), None) for r in array(job["fitted"]))
    unique((r.casefold(), None) for r in fitted)
    require(len(fitted) <= 5000, "too many fitted references")
    refs, labels, parts, pools = [], set(), {}, set()
    for i, group in enumerate(array(job["groups"])):
        schema(group, "refs footprint limits spares offers")
        refs.extend(text(r) for r in array(group["refs"]))
        text(group["footprint"])
        count(group["spares"])
        for name, offer in mapping(group["offers"]).items():
            require(len(name) <= 64, "offer ID too long")
            part = text(offer["mpn"]).casefold()
            pool = (part, text(offer["supplier"]).casefold())
            require(name not in labels and pool not in pools and parts.setdefault(part, i) == i,
                    "reused offer ID, stock pool or part across groups")
            labels.add(name)
            pools.add(pool)
    require(unique((r, None) for r in refs) == fitted, "fitted reference mismatch")
    require(sum(len(g["refs"]) * len(g["offers"]) for g in job["groups"]) * len(sizes)
            <= 50000, "too many quoted positions")
    batches = [batch(job, n) for n in sizes]
    return dict(currency=job["currency"], as_of=job["as_of"], millionths=True, batches=batches)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("quotes", type=Path)
    args = parser.parse_args()
    try:
        with args.quotes.open("rb") as source:
            raw = source.read(2_000_001)
        require(len(raw) <= 2_000_000, "input too large")
        result = compare(json.loads(raw, object_pairs_hook=unique, parse_float=Decimal))
        print(json.dumps(result, allow_nan=False))
    except (ValueError, KeyError, TypeError, ArithmeticError, RecursionError, OSError) as exc:
        parser.error("invalid BOM: " + ascii(str(exc))[:240])
    raise SystemExit(0 if all(b["front"] for b in result["batches"]) else 1)
