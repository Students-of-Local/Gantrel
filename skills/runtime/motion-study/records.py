"""Emit a JSON Schema or GBNF grammar or convert named numeric records into motion parts."""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import sys


SIZES = {"box": ("width", "depth", "height"), "cylinder": ("radius", "height")}
KEY = ("time", "x", "y", "z")


def inventory(data):
    if not isinstance(data, dict) or not 1 <= len(data) <= 32:
        raise ValueError("expected 1 to 32 named parts")
    for name, kind in data.items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,47}", name):
            raise ValueError("invalid part name")
        if kind not in ("box", "cylinder", "trace"):
            raise ValueError("unknown part type")
    if all(kind == "trace" for kind in data.values()):
        raise ValueError("need at least one solid")
    return data


def grammar(types):
    def record(fields):
        pairs = [json.dumps(json.dumps(k) + ":") + " " + value for k, value in fields.items()]
        return '"{" ' + ' "," '.join(pairs) + ' "}"'

    def numbers(names):
        return record(dict.fromkeys(names, "number"))

    def shape(kind):
        if kind == "trace":
            return record({"follows": "solid", "radius": "number", "color": "hexcolor"})
        return record({"dimensions": numbers(SIZES[kind]), "color": "hexcolor",
                       "keyframes": '"[" frame ("," frame)* "]"'})

    labels = [json.dumps(json.dumps(k)) for k, t in types.items() if t != "trace"]
    return "\n".join([
        "root ::= " + record({name: shape(t) for name, t in types.items()}),
        "frame ::= " + numbers(KEY),
        'number ::= "-"? ("0" | [1-9] [0-9]*) ("." [0-9]+)? ([eE] [+-]? [0-9]+)?',
        'hexcolor ::= ' + json.dumps('"') + ' [0-9a-fA-F]{6} ' + json.dumps('"'),
        "solid ::= " + " | ".join(labels),
    ])


def schema(types):
    """Describe the named records without supplying any measurements."""
    def obj(properties):
        return dict(type="object", properties=properties, required=list(properties),
                    additionalProperties=False)

    number = {"type": "number"}
    color = {"type": "string", "pattern": "^[a-fA-F0-9]{6}$"}
    solids = [name for name, kind in types.items() if kind != "trace"]
    frames = dict(type="array", items=obj(dict.fromkeys(KEY, number)), minItems=1)

    def shape(kind):
        if kind == "trace":
            return obj(dict(follows=dict(type="string", enum=solids), radius=number, color=color))
        return obj(dict(dimensions=obj(dict.fromkeys(SIZES[kind], number)),
                        color=color, keyframes=frames))

    return obj({name: shape(kind) for name, kind in types.items()})


def fields(row, keys):
    if not isinstance(row, dict) or row.keys() != set(keys):
        raise ValueError("expected fields " + ", ".join(keys))
    return [row[k] for k in keys]


def convert(types, reply, parts, motion):
    result = {}
    rows = fields(reply, types)
    for (name, kind), row in zip(types.items(), rows):
        if kind == "trace":
            target, radius, color = fields(row, ("follows", "radius", "color"))
            result[name] = dict(trace=target, radius=radius, color=color)
        else:
            size, color, frames = fields(row, ("dimensions", "color", "keyframes"))
            motion.require(isinstance(frames, list), "expected a keyframe list")
            result[name] = {kind: fields(size, SIZES[kind]), "color": color,
                            "move": [fields(frame, KEY) for frame in frames]}
        motion.require(isinstance(color, str) and re.fullmatch("[0-9a-fA-F]{6}", color),
                       "expected a six-digit hex color")
    total = 0
    for name, part in result.items():
        if "trace" in part:
            keys = parts.trace_keys(part, result, motion)
            total += len(keys)
            motion.require(total <= 65536, "trace key limit exceeded")
            parts.trace_path(part, keys, motion)
            motion.require(motion.num(part["radius"]) > 0, "expected positive radius")
        else:
            motion.require(min(motion.num(v) for v in part[types[name]]) > 0, "expected positive size")
            motion.track(part["move"], 0, 3)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("grammar", "schema", "convert"):
        cmd = commands.add_parser(action)
        cmd.add_argument("inventory", type=Path)
        if action == "convert":
            cmd.add_argument("response", type=Path)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location("parts", Path(__file__).resolve().with_name("parts.py"))
    parts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(parts)
    motion = parts.load_motion()
    try:
        types = inventory(motion.parse(args.inventory.read_text(encoding="utf-8")))
        if args.action == "grammar":
            print(grammar(types))
        elif args.action == "schema":
            print(json.dumps(schema(types), separators=(",", ":")))
        else:
            response = motion.parse(args.response.read_text(encoding="utf-8"))
            data = convert(types, response, parts, motion)
            print(json.dumps(data, allow_nan=False, separators=(",", ":")))
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc)[:160])


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
