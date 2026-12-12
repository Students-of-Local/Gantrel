"""Run the isolated assembler and read its output with the existing motion tool."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3] / "skills/runtime/motion-study"
SPEC = importlib.util.spec_from_file_location("motion", ROOT / "motion.py")
motion = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(motion)


class Parts(unittest.TestCase):
    def setUp(self):
        self.view = dict(camera=[7, -9, 4], target=[0, 2, 1], width=15,
                         checks=[[3, "sensor", [1, 0, 2], 0]])
        self.solid = dict(cylinder=[0.2, 1], color="aad433", move=[
            [0, -1, 0, 2], [2, -1, 0, 2], [4, 3, 0, 2],
            [5, 3, 0, 2], [6, 3, 3, 2], [7, 3, 3, 2],
        ])
        self.trace = dict(trace="sensor", radius=0.01, color="a3b855", alpha=0.6)

    def cli(self, *docs, ok=False):
        with tempfile.TemporaryDirectory() as folder:
            inputs = {}
            for i, doc in enumerate(docs):
                p = Path(folder) / f"input {i}.json"
                inputs[p] = doc if isinstance(doc, str) else json.dumps(doc)
                p.write_text(inputs[p], encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-I", ROOT / "parts.py", *inputs],
                cwd=folder, capture_output=True, text=True, timeout=15)
            self.assertEqual(set(Path(folder).iterdir()), set(inputs))
            for p, original in inputs.items():
                self.assertEqual(p.read_text(encoding="utf-8"), original)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, "")
            data = motion.parse(result.stdout)
            self.assertGreater(motion.verify(data), 0)
            return data
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertTrue(0 < len(result.stderr) < 512, result.stderr)
        return result.stderr

    def test_independent_workers(self):
        a = {"sensor": self.solid, "base": dict(box=[5, 6, 1], color="111aaa")}
        b = {"wire": dict(path=[[2, 0, 0], [1, 0, 0]], radius=0.1, color="ff0033")}
        for workers in [(a, b), (b, a), ({**a, **b},)]:
            self.assertEqual(self.cli(self.view, *workers, ok=True),
                             dict(self.view, objects={**a, **b}))

    def test_distance_and_pauses(self):
        data = self.cli(self.view, {"route": self.trace}, {"sensor": self.solid}, ok=True)
        route = data["objects"]["route"]
        self.assertEqual(route["path"], [[-1, 0, 2], [3, 0, 2], [3, 3, 2]])
        self.assertEqual((route["radius"], route["alpha"], route["color"]),
                         (0.01, 0.6, "a3b855"))
        for t in [-1, 0, 1, 2]:
            self.assertEqual(motion.sample(data, t)["route"]["points"], [])
        for t, pos in [(2.5, [0, 0, 2]), (3, [1, 0, 2]), (4.5, [3, 0, 2]),
                       (5.5, [3, 1.5, 2]), (6.8, [3, 3, 2]), (8, [3, 3, 2])]:
            state = motion.sample(data, t)
            self.assertEqual(state["sensor"]["at"], pos)
            self.assertEqual(state["route"]["points"][-1], pos)

    def test_bad_files_and_checks(self):
        a = {"sensor": self.solid}
        pair = json.dumps(self.solid)
        duplicate = '{"sensor":' + pair + ',"sensor":' + pair + '}'
        self.assertIn("duplicate", self.cli(self.view, duplicate))
        for docs in [(self.view,), (self.view, {}), (self.view, a, a), (self.view, a, []),
                     (self.view, a, '{"bad":'),
                     (dict(self.view, objects={}), a), (dict(self.view, checks=[]), a),
                     (dict(self.view, checks=[[3, "sensor", [1, 0, 3], 0.1]]), a),
                     (self.view, {"sensor": dict(self.solid, box=[1, 1, 1])}),
                     (self.view, {"sensor": dict(self.solid, cylinder=[0, 1])}),
                     (self.view, {"other": self.solid}), (self.view, {"sensor": None})]:
            with self.subTest(docs=docs):
                self.cli(*docs)

    def test_check_each_traced_solid(self):
        objects = {"sensor": self.solid, "other": self.solid,
                   "a": self.trace, "b": dict(self.trace, trace="other")}
        self.assertIn("other", self.cli(self.view, objects))
        view = dict(self.view, checks=self.view["checks"] + [[3, "other", [1, 0, 2], 0]])
        self.cli(view, objects, ok=True)
        self.cli({k: v for k, v in view.items() if k != "checks"}, objects)

    def test_total_trace_keys(self):
        solid = dict(self.solid, move=[[i, i, 0, 2] for i in range(257)])
        view = dict(self.view, checks=[[3, "sensor", [3, 0, 2], 0]])
        objects = {f"curve{i}": self.trace for i in range(256)}
        self.assertIn("trace key", self.cli(view, {"sensor": solid}, objects))

    def test_invalid_traces(self):
        for change in [dict(trace="missing"), dict(trace="self"), dict(trace=[]),
                       dict(radius=False), dict(alpha=float("nan")), dict(span=[]),
                       dict(move=[[2, 3, 4, 5]]), dict(color="red"), dict(box=[1, 2, 3])]:
            with self.subTest(change=change):
                self.cli(self.view, {"sensor": self.solid, "self": dict(self.trace, **change)})
        for source in [dict(box=[1, 2, 3], color="ff0012"),
                       dict(path=[[1, 0, 0], [2, 0, 0]], radius=0.1, color="ff0012",
                            move=self.solid["move"]),
                       dict(self.solid, move=[[0, 1, 0, 2], [4, 1, 0, 2]]),
                       dict(self.solid, move=[[0, 1, 0, 2], [0, 2, 0, 0]])]:
            with self.subTest(source=source):
                self.cli(self.view, {"sensor": source, "route": self.trace})

    def test_precision_collapse(self):
        for positions in [([0, 0, 0], [1e6, 0, 0], [1e6, 1e-14, 0]),
                          ([0, 0, 0], [0, 1e-320, 0], [1e6, 1e-320, 0])]:
            solid = dict(self.solid, move=[[i, *v] for i, v in enumerate(positions)])
            view = dict(self.view, checks=[[0, "sensor", positions[0], 0]])
            err = self.cli(view, {"sensor": solid}, {"route": self.trace})
            self.assertIn("precision", err)

    def test_card_size(self):
        self.assertLessEqual((ROOT / "parts.md").stat().st_size, 768)
