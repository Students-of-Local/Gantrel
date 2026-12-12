"""Local translational study. Coordinates and tolerances use one common unit."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def parse(text):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "duplicate key")
        return obj
    return json.loads(text, object_pairs_hook=unique)


def num(x):
    require(type(x) in (int, float) and -1e6 <= x <= 1e6, "expected finite number within +/-1e6")
    return x


def vec(v, n=3):
    require(isinstance(v, list) and len(v) == n, f"expected {n} numbers")
    return [num(x) for x in v]


def mix(a, b, u):
    return [x + (y - x) * u for x, y in zip(a, b)]


def track(keys, t, n):
    require(isinstance(keys, list) and keys, "empty track")
    rows = [vec(k, n+1) for k in keys]
    require(all(a[0] < b[0] for a, b in zip(rows, rows[1:])), "time must increase")
    if n == 2:
        require(all(0 <= a <= b <= 1 for _, a, b in rows), "span needs 0 <= start <= end <= 1")
    if t <= rows[0][0]:
        return rows[0][1:]
    for a, b in zip(rows, rows[1:]):
        if t == b[0]:
            return b[1:]
        if t < b[0]:
            return mix(a[1:], b[1:], (t-a[0]) / (b[0]-a[0]))
    return rows[-1][1:]


def section(points, low, high):
    require(isinstance(points, list) and len(points) >= 2, "need two or more path points")
    points = [vec(p) for p in points]
    edges = list(zip(points, points[1:]))
    lengths = [math.dist(a, b) for a, b in edges]
    require(min(lengths) > 0, "remove repeated adjacent point")
    start, stop = low * sum(lengths), high * sum(lengths)
    result, d = [], 0
    for (a, b), length in zip(edges, lengths):
        lo, hi = max(d, start), min(d + length, stop)
        if lo < hi:
            if not result:
                result.append(mix(a, b, (lo-d)/length))
            result.append(mix(a, b, (hi-d)/length))
        d += length
    return result


def sample(data, t):
    num(t)
    require(isinstance(data, dict) and set(data) == {"camera","target","width","objects","checks"},
            "expected camera, target, width, objects, checks")
    require(vec(data["camera"]) != vec(data["target"]) and num(data["width"]) > 0, "camera or width")
    objects = data["objects"]
    require(isinstance(objects, dict) and objects, "need named objects")
    result = {}
    for name, obj in objects.items():
        require(isinstance(obj, dict) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}", name), "bad object")
        forms = set(obj) & {"box", "cylinder", "path"}
        require(len(forms) == 1, name + ": choose box, cylinder or path")
        form = forms.pop()
        allowed = {form, "move", "color", "alpha"}
        if form == "path":
            allowed |= {"radius", "span"}
        require(not (set(obj)-allowed), name + ": unknown field")
        require(isinstance(obj.get("color"), str) and re.fullmatch("[a-fA-F0-9]{6}", obj["color"]),
                name + ": color needs six hex digits")
        require(0 < num(obj.get("alpha", 1)) <= 1, name + ": alpha must be positive through 1")
        state = {"at": track(obj.get("move", [[0,0,0,0]]), t, 3)}
        if form == "path":
            require(num(obj.get("radius")) > 0, name + ": need positive radius")
            state["points"] = section(obj[form], *track(obj.get("span", [[0,0,1]]), t, 2))
        else:
            require(min(vec(obj[form], 3 if form == "box" else 2)) > 0, name + ": nonpositive size")
        result[name] = state
    return result


def verify(data):
    sample(data, 0)
    checks = data["checks"]
    require(isinstance(checks, list) and checks, "supply independent contacts")
    for row in checks:
        require(isinstance(row, list) and len(row) == 4, "check needs time, object, position, tolerance")
        when, name, target, tol = row
        require(isinstance(name, str) and name in data["objects"] and num(tol) >= 0,
                "unknown name or bad tolerance")
        keys = data["objects"][name].get("move", [[0,0,0,0]])

        def check(t, position, expected):
            gap = math.dist(position, expected)
            require(gap <= tol, f"{name} at {t} missed by {gap} (limit {tol})")

        if isinstance(when, list):
            start, end = vec(when, 2)
            require(start < end, "hold needs increasing start and end times")
            if isinstance(target, list) and len(target) == 2:
                first, last = map(vec, target)
            else:
                first = last = vec(target)
            check(start, track(keys, start, 3), first)
            # The position error is linear between breakpoints. Its norm
            # cannot exceed the larger of the two endpoint errors.
            for key in keys:
                if start < key[0] < end:
                    expected = mix(first, last, (key[0]-start)/(end-start))
                    check(key[0], key[1:], expected)
            check(end, track(keys, end, 3), last)
        else:
            check(when, track(keys, num(when), 3), vec(target))
    return len(checks)


def publish(source, output):
    os.link(source, output)


def scene_at(data, t):
    import bpy
    from mathutils import Vector
    require(bpy.app.background, "use a fresh background process")
    states = sample(data, t)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 6
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 960, 640
    scene.render.resolution_percentage = 100
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (0.12, 0.14, 0.18)
    bpy.ops.object.camera_add(location=data["camera"])
    cam = scene.camera = bpy.context.object
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = w = data["width"]
    center = Vector(data["target"])
    cam.rotation_euler = (center-cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.clip_start = min(0.01, w / 1000, (center-cam.location).length / 1000)
    cam.data.clip_end = (center-cam.location).length + 5*w
    for x, y, z, energy in [(-0.6, -0.6, 1, 18), (0.4, 0.7, 0.5, 9)]:
        bpy.ops.object.light_add(type="AREA", location=center+Vector((x,y,z))*w)
        light = bpy.context.object
        light.rotation_euler = (center-light.location).to_track_quat("-Z", "Y").to_euler()
        light.data.energy, light.data.size = energy*w*w, w*0.7
    built = {}
    for name, state in states.items():
        obj = data["objects"][name]
        if "box" in obj:
            bpy.ops.mesh.primitive_cube_add(size=1)
            node = bpy.context.object
            node.dimensions = obj["box"]
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        elif "cylinder" in obj:
            r, h = obj["cylinder"]
            bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=r, depth=h)
            node = bpy.context.object
        elif state["points"]:
            curve = bpy.data.curves.new(name, "CURVE")
            curve.dimensions, curve.bevel_depth, curve.use_fill_caps = "3D", obj["radius"], True
            line = curve.splines.new("POLY")
            line.points.add(len(state["points"])-1)
            for point, xyz in zip(line.points, state["points"]):
                point.co = (*xyz, 1)
            node = bpy.data.objects.new(name, curve)
            scene.collection.objects.link(node)
        else:
            continue
        node.location, node.name = state["at"], name
        built[name] = node
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        inputs = mat.node_tree.nodes.get("Principled BSDF").inputs
        inputs["Base Color"].default_value = (*[(v/255)**2.2 for v in bytes.fromhex(obj["color"])], 1)
        inputs["Alpha"].default_value = obj.get("alpha", 1)
        node.data.materials.append(mat)
    return scene, built


def render(data, time, out):
    import bpy
    scene, _ = scene_at(data, time)
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        png = Path(folder) / "frame.png"
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(png)
        bpy.ops.render.render(write_still=True)
        publish(png, out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("study", type=Path)
    ap.add_argument("--time", type=float, default=0)
    ap.add_argument("--png", type=Path)
    ap.add_argument("--object")
    args = ap.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else None)
    try:
        data = parse(args.study.read_text(encoding="utf-8"))
        result = {"position_checks": verify(data), "time": args.time}
        states = sample(data, args.time)
        if args.object:
            require(args.object in states, "unknown object")
            result["state"] = states[args.object]
        if args.png:
            require("bpy" in sys.modules and sys.modules["bpy"].app.background,
                    "render with a fresh background Blender process")
            render(data, args.time, args.png.absolute())
        print(json.dumps(result, allow_nan=False))
    except (ValueError, OSError, RecursionError) as exc:
        ap.error(str(exc))
