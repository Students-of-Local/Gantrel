"""Assemble independent motion parts and emit a checked study on stdout."""
import argparse
import importlib.util
import json
import math
from pathlib import Path
import sys


def load_motion():
    spec = importlib.util.spec_from_file_location("motion", Path(__file__).resolve().with_name("motion.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def trace_keys(part, objects, motion):
    motion.require(set(part) <= {"trace", "radius", "color", "alpha"},
                   "trace takes only trace, radius, color and optional alpha")
    name = part["trace"]
    motion.require(isinstance(name, str) and name in objects, "unknown trace target")
    source = objects[name]
    motion.require(("box" in source or "cylinder" in source) and "move" in source,
                   "trace needs a moving solid")
    motion.require(isinstance(source["move"], list), "trace needs a motion track")
    return source["move"]


def trace_path(part, keys, motion):
    motion.track(keys, 0, 3)
    points = [keys[0][1:]]
    distances = [0.0]
    for _, *xyz in keys[1:]:
        previous = distances[-1]
        total = previous
        if xyz != points[-1]:
            total += math.dist(points[-1], xyz)
            motion.require(total > previous, "lost precision in trace length")
            points.append(xyz)
        distances.append(total)
    length = distances[-1]
    motion.require(length > 0, "trace target is stationary")
    fractions = [d / length for d in distances]
    for i in range(1, len(keys)):
        if distances[i] != distances[i-1]:
            motion.require(fractions[i] * length > fractions[i-1] * length,
                           "lost precision in trace fractions")
    shape = {k: v for k, v in part.items() if k != "trace"}
    shape["path"] = points
    shape["span"] = [[row[0], 0, f] for row, f in zip(keys, fractions)]
    return shape


def assemble(view, files, motion):
    motion.require(isinstance(view, dict) and set(view) == {"camera", "target", "width", "checks"},
                   "view needs exactly camera, target, width and checks")
    objects = {}
    for parts in files:
        motion.require(isinstance(parts, dict) and parts, "expected a nonempty map of parts")
        for name, part in parts.items():
            motion.require(name not in objects, "duplicate part name")
            motion.require(isinstance(part, dict), "expected a part object")
            objects[name] = part
    tracks = {name: trace_keys(part, objects, motion)
              for name, part in objects.items() if "trace" in part}
    motion.require(sum(map(len, tracks.values())) <= 65536, "trace key limit exceeded (65536)")
    expanded = dict(objects)
    for name, keys in tracks.items():
        expanded[name] = trace_path(objects[name], keys, motion)
    study = dict(view, objects=expanded)
    motion.verify(study)
    checked = {row[1] for row in view["checks"]}
    for name in tracks:
        source = objects[name]["trace"]
        motion.require(source in checked, f"missing position check for {source[:48]}")
    return study


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("view", type=Path)
    parser.add_argument("parts", type=Path, nargs="+")
    args = parser.parse_args()
    motion = load_motion()

    def read(path):
        return motion.parse(path.read_text(encoding="utf-8"))

    try:
        study = assemble(read(args.view), map(read, args.parts), motion)
        output = json.dumps(study, allow_nan=False, separators=(",", ":"), sort_keys=True)
    except (OSError, ValueError, RecursionError) as error:
        parser.error(str(error)[:180])
    print(output)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
