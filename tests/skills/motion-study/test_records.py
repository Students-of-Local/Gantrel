"""Exercise the local record adapter from an independent job directory."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3] / "skills/runtime/motion-study"


class Records(unittest.TestCase):
    def setUp(self):
        self.inventory = {"wake": "trace", "raft_2": "box", "Buoy-A": "cylinder"}
        self.first = dict(time=0, x=-2, y=1, z=3)
        self.last = dict(time=4, x=6, y=1, z=-1)
        self.box = dict(dimensions=dict(width=7, depth=3, height=1), color="1a2233",
                        keyframes=[self.first, self.last])
        self.buoy = dict(dimensions=dict(radius=1, height=5), color="ee1122",
                         keyframes=[dict(time=0, x=7, y=9, z=2)])
        self.wake = dict(follows="raft_2", radius=0.08, color="abcdef")
        self.reply = {"Buoy-A": self.buoy, "raft_2": self.box, "wake": self.wake}

    def cli(self, action, *docs, fail=False):
        script = ROOT / ("parts.py" if action == "assemble" else "records.py")
        self.assertTrue(script.is_file(), str(script))
        args = [] if action == "assemble" else [action]
        with tempfile.TemporaryDirectory() as folder:
            inputs = {}
            for i, doc in enumerate(docs):
                path = Path(folder) / f"job {i}.json"
                raw = doc if isinstance(doc, str) else json.dumps(doc)
                inputs[path] = raw.encode()
                path.write_bytes(inputs[path])
            r = subprocess.run([sys.executable, "-I", script, *args, *inputs], cwd=folder,
                               capture_output=True, timeout=15)
            self.assertEqual({p: p.read_bytes() for p in Path(folder).iterdir()}, inputs)
        self.assertEqual(r.returncode, 2 if fail else 0, r.stderr)
        if fail:
            self.assertEqual(r.stdout, b"")
            self.assertNotIn(b"Traceback", r.stderr)
            self.assertTrue(0 < len(r.stderr) < 512, r.stderr)
        else:
            self.assertEqual(r.stderr, b"")
            return r.stdout.decode()

    def test_schema(self):
        raw = self.cli("schema", self.inventory)
        self.assertEqual(raw, self.cli("schema", self.inventory))

        def fields(node, expected):
            self.assertEqual(node["type"], "object")
            self.assertFalse(node["additionalProperties"])
            self.assertEqual(node["required"], list(expected))
            self.assertEqual(set(node["properties"]), set(expected))
            return node["properties"]

        parts = fields(json.loads(raw), self.inventory)
        trace = fields(parts["wake"], self.wake)
        self.assertEqual(trace["follows"], {"type": "string", "enum": ["raft_2", "Buoy-A"]})
        self.assertEqual(trace["radius"], {"type": "number"})
        for name, source in [("Buoy-A", self.buoy), ("raft_2", self.box)]:
            solid = fields(parts[name], source)
            self.assertEqual(solid["color"], trace["color"])
            self.assertEqual(solid["color"], {"type": "string", "pattern": "^[a-fA-F0-9]{6}$"})
            dims = fields(solid["dimensions"], source["dimensions"])
            frames = solid["keyframes"]
            self.assertEqual((frames["type"], frames["minItems"]), ("array", 1))
            coords = fields(frames["items"], self.first)
            for value in [*dims.values(), *coords.values()]:
                self.assertEqual(value, {"type": "number"})
        for bad in [{}, {"ink": "trace"}, {"bad name": "box"}, {"gear": "sphere"}]:
            self.cli("schema", bad, fail=True)

    def test_grammar(self):
        grammar = self.cli("grammar", self.inventory)
        self.assertIn("root ::=", grammar)
        quote = json.dumps('"')
        self.assertIn(f"hexcolor ::= {quote} [0-9a-fA-F]{{6}} {quote}", grammar.splitlines())
        self.assertIn(json.dumps('"follows":') + " solid ", grammar.splitlines()[0])
        offsets = [grammar.index(name) for name in self.inventory]
        self.assertEqual(offsets, sorted(offsets))
        # The trace target alternatives must include each solid, never the trace itself.
        targets = next(line for line in grammar.splitlines() if line.startswith("solid ::="))
        choices = [json.loads(x) for x in targets.split("::=", 1)[1].split("|")]
        self.assertCountEqual(choices, ['"raft_2"', '"Buoy-A"'])
        for field in ["width", "depth", "height", "follows", "radius", "color", "keyframes", "time"]:
            self.assertIn(field, grammar)
        self.cli("grammar", {"A" * 48: "box", **{f"p{i}": "cylinder" for i in range(31)}})

    def test_bad_inventory(self):
        for inv in [{}, [], {"x": "trace"}, {"x": "path"}, {"x": []}, '{"a":"box","a":"box"}',
                    {f"p{i}": "box" for i in range(33)},
                    *({k: "box"} for k in ["", "2bad", "a|b", 'a"b', "x\nroot", "café", "a" * 49])]:
            with self.subTest(inv=inv):
                self.cli("grammar", inv, fail=True)
                names = json.loads(inv) if isinstance(inv, str) else inv
                self.cli("convert", inv, {k: self.box for k in names}, fail=True)

    def test_reordered_reply_with_independent_view(self):
        saved = self.cli("convert", self.inventory, self.reply)
        objects = json.loads(saved)
        self.assertEqual(list(objects), list(self.inventory))
        self.assertEqual(objects, {
            "raft_2": dict(box=[7, 3, 1], move=[[0, -2, 1, 3], [4, 6, 1, -1]], color="1a2233"),
            "Buoy-A": dict(cylinder=[1, 5], move=[[0, 7, 9, 2]], color="ee1122"),
            "wake": dict(trace="raft_2", radius=0.08, color="abcdef"),
        })
        view = dict(camera=[9, 7, 8], target=[0, 1, 2], width=19, checks=[[2, "raft_2", [2, 1, 1], 0]])
        scene = json.loads(self.cli("assemble", view, saved))
        self.assertEqual(scene["objects"]["wake"]["path"], [[-2, 1, 3], [6, 1, -1]])
        view["checks"][0][2][0] += 0.01
        self.cli("assemble", view, saved, fail=True)

    def test_malformed_records(self):
        raw = json.dumps(self.reply)
        for bad in ["{", [], None, self.reply | {"unknown": self.box}, self.reply | {"wake": None},
                    self.reply | {"raft_2": self.buoy}, {"raft_2": self.box, "wake": self.wake},
                    raw.replace('"wake":', '"wake":{}, "wake":'),
                    raw.replace('"depth":', '"depth":3, "depth":'),
                    raw.replace('"width": 7, ', ''), raw.replace('"x": 7, ', '')]:
            with self.subTest(bad=bad):
                self.cli("convert", self.inventory, bad, fail=True)

    def test_invalid_solid(self):
        dims = self.box["dimensions"]
        for change in [dict(color="#123456"), dict(color="gggggg"), dict(spin=90),
                       dict(dimensions=dict(dims, extra=1)), dict(dimensions=[]),
                       *(dict(dimensions=dict(dims, width=x)) for x in [True, "7", 0, -1, float("inf")]),
                       *(dict(keyframes=keys) for keys in [[], [None], [self.last, self.first],
                           [self.first, dict(self.last, time=0)], [dict(self.first, x=False)],
                           [dict(self.first, z=float("nan"))], [dict(self.first, heading=3)]])]:
            with self.subTest(change=change):
                self.cli("convert", {"hull": "box"}, {"hull": self.box | change}, fail=True)

    def test_any_moving_solid_can_be_traced(self):
        buoy = dict(self.buoy, keyframes=[self.first, self.last])
        reply = self.reply | {"Buoy-A": buoy, "wake": dict(self.wake, follows="Buoy-A")}
        records = json.loads(self.cli("convert", self.inventory, reply))
        self.assertEqual(records["wake"]["trace"], "Buoy-A")

    def test_invalid_trace(self):
        for change in [dict(follows=v) for v in ["absent", "wake", "Buoy-A", []]] + [
                dict(radius=True), dict(radius=0), dict(color="blue"), dict(keyframes=[])]:
            with self.subTest(change=change):
                self.cli("convert", self.inventory, dict(self.reply, wake=self.wake | change), fail=True)

    def test_stationary_track_with_distinct_times(self):
        still = dict(self.box, keyframes=[self.first, dict(self.first, time=1)])
        self.cli("convert", self.inventory, self.reply | {"raft_2": still}, fail=True)

    def test_shared_track_counts_once_per_trace(self):
        inventory = self.inventory | {"echo": "trace"}
        keys = [dict(self.first, time=i, x=i) for i in range(32768)]
        reply = self.reply | {"echo": self.wake, "raft_2": dict(self.box, keyframes=keys)}
        self.cli("convert", inventory, reply)
        keys.append(dict(self.first, time=len(keys), x=0))
        self.cli("convert", inventory, reply, fail=True)

    def test_card_sizes(self):
        self.assertLessEqual((ROOT / "SKILL.md").stat().st_size, 3501)
        self.assertLessEqual((ROOT / "records.md").stat().st_size, 768)
