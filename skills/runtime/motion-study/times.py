"""Constrain one part's motion to times from the brief, or convert its XYZ reply."""
import argparse
from decimal import Decimal
import importlib.util
import json
from pathlib import Path
import sys


def read(path, motion):
    limit = 1 << 20
    with path.open("rb") as source:
        data = source.read(limit + 1)
    motion.require(len(data) <= limit, "input exceeds 1 MiB")
    return motion.parse(data.decode("utf-8"))


def labels(times, motion):
    motion.require(isinstance(times, list) and 1 <= len(times) <= 128, "expected 1 to 128 times")
    for t in times:
        motion.num(t)
    motion.require(all(a < b for a, b in zip(times, times[1:])), "times must increase")
    keys = [format(Decimal(str(t)).normalize(), "f") if t else "0" for t in times]
    motion.require(len(set(keys)) == len(keys), "timestamps collide")
    return keys


def schema(keys):
    def closed(fields):
        return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)

    number = dict(type="number")
    return closed(dict.fromkeys(keys, closed(dict.fromkeys("xyz", number))))


def convert(times, keys, reply, motion):
    motion.require(isinstance(reply, dict) and reply.keys() == set(keys), "expected exact time keys")
    rows = []
    for t, key in zip(times, keys):
        point = reply[key]
        motion.require(isinstance(point, dict) and point.keys() == set("xyz"), f"expected xyz at {key}")
        rows.append([t, *motion.vec([point[k] for k in "xyz"])])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("schema", "convert"):
        command = commands.add_parser(action)
        command.add_argument("times", type=Path)
        if action == "convert":
            command.add_argument("reply", type=Path)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location("motion", Path(__file__).resolve().with_name("motion.py"))
    motion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(motion)
    try:
        times = read(args.times, motion)
        keys = labels(times, motion)
        data = schema(keys) if args.action == "schema" else convert(times, keys, read(args.reply, motion), motion)
        print(json.dumps(data, allow_nan=False, separators=(",", ":")))
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc)[:160])


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
