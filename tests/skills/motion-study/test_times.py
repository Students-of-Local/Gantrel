"""Check the isolated timestamp adapter and the independent hold verifier."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3] / "skills/runtime/motion-study"
LIMIT = 1 << 20


class Times(unittest.TestCase):
    def cli(self, action, *docs, fail=False):
        script = ROOT / ("motion.py" if action == "verify" else "times.py")
        self.assertTrue(script.is_file(), str(script))
        args = [] if action == "verify" else [action]
        with tempfile.TemporaryDirectory() as folder:
            for name, doc in zip(["times.json", "reply.json"], docs):
                raw = doc if isinstance(doc, str) else json.dumps(doc)
                (Path(folder) / name).write_text(raw, encoding="utf-8")
                args.append(name)
            r = subprocess.run([sys.executable, "-I", script, *args], cwd=folder,
                               capture_output=True, text=True, timeout=15)
        if fail:
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(r.stdout, "")
            self.assertNotIn("Traceback", r.stderr)
            return r.stderr
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_schema(self):
        def fields(node, keys):
            self.assertEqual(node["type"], "object")
            self.assertIs(node["additionalProperties"], False)
            self.assertCountEqual(node["required"], keys)
            self.assertEqual(set(node["properties"]), set(keys))
            return node["properties"]

        schema = self.cli("schema", "[-2.500,-0.0,1e-7,1.25,2.0]")
        rows = fields(schema, ["-2.5", "0", "0.0000001", "1.25", "2"])
        for row in rows.values():
            for axis in fields(row, "xyz").values():
                self.assertEqual(axis["type"], "number")
                self.assertTrue({"default", "const", "enum"}.isdisjoint(axis))
        self.assertEqual(len(self.cli("schema", list(range(128)))["required"]), 128)

    def test_bad_times(self):
        for times in ["[", {}, [], list(range(129)), [1, 0], [1, 1.0], [-0.0, 0],
                      "[1,1.00000000000000001]", [True], ["1"], "[NaN]", "[1e309]",
                      [-1000001], [1000001], "[0]" + " " * (LIMIT-2)]:
            with self.subTest(times=str(times)[:24]):
                self.cli("schema", times, fail=True)
                self.cli("convert", times, {"0": dict(x=1, y=2, z=3)}, fail=True)

    def test_bad_reply(self):
        row = dict(x=1, y=2, z=3)
        good = json.dumps({"0": row})
        for bad in ["{", [], {}, {"1": row}, {"0.0": row}, {"0": row, "1": row},
                    {"0": [1, 2, 3]}, {"0": dict(x=1, y=2)}, {"0": dict(row, w=4)},
                    '{"0":{"x":1,"x":1,"y":2,"z":3}}', good[:-1] + "," + good[1:],
                    *({"0": dict(row, z=x)} for x in (True, "3", None, -1000001, float("inf"))),
                    good.ljust(LIMIT+1)]:
            with self.subTest(reply=str(bad)[:60]):
                self.cli("convert", [0], bad, fail=True)
        self.assertEqual(self.cli("convert", "[0]".ljust(LIMIT), good.ljust(LIMIT)), [[0, 1, 2, 3]])

    def test_late_error_has_no_partial_output(self):
        row = dict(x=1, y=-1000000, z=1000000)
        for reply in [{"0": row}, {"0": row, "1": dict(row, z=1000001)}]:
            self.cli("convert", [0, 1], reply, fail=True)
        self.assertEqual(self.cli("convert", [1000000], {"1000000": row}),
                         [[1000000, 1, -1000000, 1000000]])

    def test_wait_end(self):
        for end_x in (2, 3):
            reply = {"2.5": dict(z=3, x=end_x, y=-1), "0": dict(x=2, y=-1, z=3),
                     "-0.5": dict(y=5, z=8, x=0.125)}
            move = self.cli("convert", [-0.5, 0, 2.5], reply)
            # Preserve even a wrong center. Only the independent brief supplies the target.
            self.assertEqual(move, [[-0.5, 0.125, 5, 8], [0, 2, -1, 3], [2.5, end_x, -1, 3]])
            part = dict(box=[2, 1, 1], color="cc8833", move=move)
            scene = dict(camera=[8, 5, 9], target=[0, 0, 0], width=20, objects={"cart": part},
                         checks=[[[0, 2.5], "cart", [2, -1, 3], 0]])
            if end_x == 2:
                self.assertEqual(self.cli("verify", scene)["position_checks"], 1)
            else:
                self.assertIn("cart at 2.5 missed by", self.cli("verify", scene, fail=True))

    def test_explicit_holds(self):
        times = [-1, {"hold": 0}, {"hold": .5}, 1, {"hold": 3}]
        reply = {"1": dict(x=5, y=-4, z=8), "-1": dict(x=1, y=2, z=3)}
        self.assertEqual(self.cli("schema", times), self.cli("schema", [-1, 1]))
        move = self.cli("convert", times, reply)
        self.assertEqual(move, [[-1,1,2,3], [0,1,2,3], [.5,1,2,3], [1,5,-4,8], [3,5,-4,8]])
        scene = dict(camera=[8,5,9], target=[0,0,0], width=20,
                     objects={"cart": dict(box=[2,1,1], color="cc8833", move=move)},
                     checks=[[[1,3], "cart", [5,-4,8], 0]])
        self.assertEqual(self.cli("verify", scene)["position_checks"], 1)
        reply["1"]["x"] = 4
        scene["objects"]["cart"]["move"] = self.cli("convert", times, reply)
        self.assertIn("missed by", self.cli("verify", scene, fail=True))
        self.cli("convert", times, {**reply, "3": reply["1"]}, fail=True)
        self.cli("convert", times, {"-1": reply["-1"]}, fail=True)

    def test_hold_validation(self):
        for times in [[{"hold": 1}], [0, {"hold": 2}, 1], [0, {"hold": 1}, 1],
                      [0, {"hold": 0}], [0, {"hold": 1, "x": 2}], [0, {"wait": 1}],
                      [0, {"hold": True}], [0, {"hold": 1000001}], [0, {"hold": [2]}]]:
            with self.subTest(times=times):
                self.cli("schema", times, fail=True)
        limit = [0, *({"hold": i} for i in range(1, 128))]
        self.assertEqual(len(self.cli("convert", limit, {"0": dict(x=1, y=2, z=3)})), 128)
        self.cli("schema", [*limit, {"hold": 128}], fail=True)
