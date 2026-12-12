import concurrent.futures
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3] / "skills/runtime/motion-study"
SPEC = importlib.util.spec_from_file_location("motion", ROOT / "motion.py")
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


def study():
    return json.loads((ROOT / "latch.json").read_text())


class Motion(unittest.TestCase):
    def test_translation_and_arc_length(self):
        data = study()
        self.assertEqual(m.sample(data, 0)["stroke"]["points"], [])
        self.assertEqual(m.sample(data, 1)["stroke"]["points"][-1], [1, 1, 1])
        self.assertEqual(m.sample(data, 2)["stroke"]["points"][-1], [1, 3, 1])
        self.assertEqual(m.sample(data, 3)["stroke"]["points"][-1], [1, 1, 1])
        self.assertEqual(m.sample(data, 4)["stroke"]["points"], [])
        self.assertEqual(m.sample(data, 1)["latch"]["at"], [1, 1, 1])
        self.assertEqual(m.verify(data), 1)

    def test_contact(self):
        data = study()
        contact = data["checks"][0]
        contact[2] = [2, 1, 1]
        contact[3] = 1
        self.assertEqual(m.verify(data), 1)
        for point in [[2.001, 1, 1], [1.8, 1.8, 1]]:
            contact[2] = point
            with self.assertRaisesRegex(ValueError, "miss"):
                m.verify(data)
        for tolerance in [float("inf"), -1, False]:
            contact[3] = tolerance
            with self.assertRaises(ValueError):
                m.verify(data)

    def test_bad_inputs(self):
        for change in [
            lambda d: d["objects"].pop("latch"),
            lambda d: d["objects"]["stroke"].update(radius=-1),
            lambda d: d["objects"]["stroke"].update(span=[[0, 0, 2]]),
            lambda d: d["objects"]["latch"].update(move=[[1, 1, 1, 1], [0, 1, 1, 1]]),
            lambda d: d.update(camera=[0, float("nan"), 5]),
            lambda d: d.update(checks=[]),
        ]:
            data = study()
            change(data)
            with self.assertRaises(ValueError):
                m.verify(data)
        for raw in ['{"x": 3, "x": 4}', '[[', '{}', 'null']:
            with self.assertRaises(ValueError):
                m.verify(m.parse(raw))

    def test_exclusive_output(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "result.png"
            dest = Path(folder) / "output.png"
            source.write_bytes(b"ok")
            with self.assertRaises(FileExistsError):
                m.publish(source, source)

            def save(_):
                try:
                    m.publish(source, dest)
                    return 1
                except FileExistsError:
                    return 0

            with concurrent.futures.ThreadPoolExecutor(2) as pool:
                self.assertEqual(sum(pool.map(save, range(2))), 1)
            self.assertEqual(dest.read_bytes(), b"ok")
