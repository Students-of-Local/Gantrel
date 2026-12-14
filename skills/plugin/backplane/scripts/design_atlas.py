"""Local Design Atlas v2 lookup and worst-corner comparison. No network or formula execution."""
import argparse
from decimal import Decimal
from fractions import Fraction
import json
import math
import os
from pathlib import Path

WORKFLOWS = ("backplane", "pcb", "printed_part", "machined_part")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(isinstance(key, str) and key.strip() and key not in result, "Blank or duplicate key/ID")
        result[key] = value
    return result


def names(values, *, empty=False):
    require(isinstance(values, list) and (values or empty), "Expected a list of names")
    return list(unique((v, None) for v in values))


def index(rows, key):
    require(isinstance(rows, list) and rows, f"Expected rows with {key}")
    return unique((row[key], row) for row in rows)


def fields(record, *keys):
    for key in keys:
        require(isinstance(record[key], str) and record[key].strip(), f"Missing text for {key}")
    return {key: record[key] for key in keys}


def workflow(atlas, name):
    eng = atlas["engineering"]
    plan = eng["workflows"][name]
    sheets = index(eng["quick_sheets"], "title")
    records = index(atlas["entries"], "id")
    selected, entries, formulas = [], {}, {}
    for title in names(plan["sheets"]):
        sheet = sheets[title]
        item = fields(sheet, "title", "prepare", "compare", "verify")
        for kind in ("reference_ids", "research_ids", "formula_ids"):
            item[kind] = names(sheet[kind], empty=True)
            for key in item[kind]:
                if kind == "formula_ids":
                    formulas[key] = fields(eng["formulas"][key], "title", "expression", "output_unit", "limits")
                else:
                    entries[key] = fields(records[key], "title", "source", "rights", "url")
        selected.append(item)
    return dict(workflow=name, **fields(plan, "variables", "hard_checks", "search"),
                sheets=selected, entries=entries, formulas=formulas)


def finite(value):
    require(math.isfinite(value), "Nonfinite reading or arithmetic overflow")
    return value


def number(value):
    require(type(value) in (int, float, Decimal), "Expected a number")
    finite(value)
    # Bound the exponent before constructing a rational from untrusted decimal input.
    if isinstance(value, Decimal):
        require(not value or value.adjusted() >= -4096, "Reading outside numeric range")
        if not value:
            return Fraction(0)
    return Fraction(str(value))


def score(table):
    """Keep exact ratios through gate, dominance and climb decisions. Round only for JSON."""
    corners = names(table["corners"])
    limits = table["limits"]
    require(isinstance(limits, dict) and limits, "Missing limits")
    rules = {}
    for key, rule in limits.items():
        require(isinstance(rule, list) and len(rule) == 3, "Expected [direction, bound, scale]")
        direction, bound, scale = rule
        require(direction in ("min", "max") and number(scale) > 0, f"Invalid limit {key}")
        rules[key] = (1 if direction == "min" else -1, number(bound), number(scale))

    rows = index(table["candidates"], "id")
    scores, margins, costs, edges = {}, {}, {}, {}
    for name, row in rows.items():
        costs[name] = number(row["cost"])
        require(costs[name] >= 0 and type(row["checks_passed"]) is bool, f"Invalid cost or gate for {name}")
        edges[name] = names(row["neighbors"], empty=True)
        require(all(j in rows for j in edges[name]), f"Unknown neighbor for {name}")
        readings = row["measurements"]
        require(isinstance(readings, dict) and set(readings) == set(corners), f"Corner mismatch for {name}")
        slacks = []
        for corner in corners:
            values = readings[corner]
            require(isinstance(values, dict) and values.keys() == rules.keys(), f"Metric mismatch for {name}/{corner}")
            for key, (sign, bound, scale) in rules.items():
                slack = sign * (number(values[key]) - bound) / scale
                slacks.append((finite(slack), corner, key))
        margin, corner, metric = min(slacks)
        margins[name] = margin
        failures = [[c, k] for s, c, k in slacks if s < 0]
        if not row["checks_passed"]:
            failures.append(["all", "checks_passed"])
        scores[name] = dict(feasible=not failures, margin=float(margin), limiting_corner=corner,
                            limiting_metric=metric, cost=row["cost"] if type(row["cost"]) is int else float(costs[name]),
                            failures=failures)

    feasible = {i for i in rows if scores[i]["feasible"]}
    # At a fixed cost only the best margin survives, including every exact tie.
    best = {}
    for i in feasible:
        cost = costs[i]
        best[cost] = max(best.get(cost, margins[i]), margins[i])
    frontier = {}
    peak = None
    for cost in sorted(best):
        if peak is None or best[cost] > peak:
            frontier[cost] = peak = best[cost]
    pareto = sorted(i for i in feasible if frontier.get(costs[i]) == margins[i])

    gain = number(table["min_gain"])
    require(gain >= 0, "Negative minimum gain")
    paths = []
    for start in names(table["starts"], empty=True):
        require(start in feasible, f"Start {start} must exist and pass all checks")
        path = [start]
        while True:
            i = path[-1]
            threshold = finite(margins[i] + gain)
            choices = [j for j in edges[i] if j in feasible and margins[j] > threshold]
            if not choices:
                break
            path.append(min(choices, key=lambda j: (-margins[j], costs[j], j)))
        paths.append(path)
    return dict(scores=scores, pareto_ids=pareto, climbs=paths)


def load(path):
    def invalid(token):
        raise ValueError(f"Invalid JSON number {token}")

    with Path(path).expanduser().open(encoding="utf-8") as stream:
        return json.load(stream, object_pairs_hook=unique, parse_float=Decimal, parse_constant=invalid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("score", help="Compare a standalone candidate table").add_argument("table")
    lookup = commands.add_parser("workflow", help="Resolve engineering sheets and sources")
    lookup.add_argument("name", choices=WORKFLOWS)
    for cmd in (lookup, commands.add_parser("example", help="Score the atlas example")):
        cmd.add_argument("--atlas", default=os.environ.get("DESIGN_ATLAS_PATH"))
    args = parser.parse_args()
    try:
        if args.command == "score":
            result = score(load(args.table))
        else:
            require(args.atlas, "Set DESIGN_ATLAS_PATH or pass --atlas PATH")
            atlas = load(args.atlas)
            result = (workflow(atlas, args.name) if args.command == "workflow"
                      else score(atlas["engineering"]["example"]["table"]))
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, RecursionError) as exc:
        parser.error(ascii(str(exc))[1:-1])


if __name__ == "__main__":
    main()
