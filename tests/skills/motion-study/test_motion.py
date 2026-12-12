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
        contact[2] = [1,1,1]
        for tolerance in [float("inf"), float("nan"), -1, False]:
            contact[3] = tolerance
            with self.assertRaisesRegex(ValueError, "finite|tolerance"):
                m.verify(data)

    def test_hold_includes_subframe_motion(self):
        data = study()
        data["objects"]["latch"]["move"] = [
            [0,1,0,1], [1,1,0,1], [1.000005,1,0,1], [1.00001,1,2,1], [1.00002,1,0,1], [2,1,0,1]]
        data["checks"] = [[t,"latch",[1,0,1],0] for t in [1,2]]
        self.assertEqual(m.verify(data), 2)
        data["checks"] = [[[1,2],"latch",[1,0,1],0]]
        with self.assertRaisesRegex(ValueError, "latch at 1.00001 missed"):
            m.verify(data)
        data["checks"][0][3] = 2
        self.assertEqual(m.verify(data), 1)

    def test_hold_boundaries_and_static_origins(self):
        data = study()
        del data["objects"]["base"]["move"]
        data["checks"] = [
            [[-1,4],"base",[0,0,0],0], [[0,4],"stroke",[0,0,0],0],
            [[.5,1.5],"latch",[1,1,1],.5], [1,"latch",[1,1,1],0]]
        self.assertEqual(m.verify(data), 4)
        for interval in ([.49,1.5], [.5,1.51]):
            data["checks"][2][0] = interval
            with self.assertRaisesRegex(ValueError, "missed"):
                m.verify(data)
        self.assertLessEqual((ROOT / "format.md").stat().st_size, 667)

    def test_straight_move(self):
        data = study()
        move = data["objects"]["latch"]["move"] = [[0,0,0,0], [1,2,3,4], [2,4,6,8]]
        data["checks"] = [
            [[.5,1.5],"latch",[[1,1.5,2],[3,4.5,6]],0],
            [[-1,0],"latch",[0,0,0],0], [2,"latch",[4,6,8],0],
            [[0,3],"stroke",[[0,0,0],[0,0,0]],0]]
        self.assertEqual(m.verify(data), 4)
        # Same line, wrong speed. Neither endpoint alone catches this.
        move[1] = [1,3,4.5,6]
        data["checks"][0] = [[0,2],"latch",[[0,0,0],[4,6,8]],0]
        with self.assertRaisesRegex(ValueError, "latch at 1 missed"):
            m.verify(data)

    def test_subframe_detour(self):
        data = study()
        data["objects"]["latch"]["move"] = [
            [0,0,0,0], [.4999,4.999,0,0], [.5,5,4,0], [.5001,5.001,0,0], [1,10,0,0]]
        data["checks"] = [[[0,1],"latch",[[0,0,0],[10,0,0]],4]]
        self.assertEqual(m.verify(data), 1)
        data["checks"][0][3] = 3.999
        with self.assertRaisesRegex(ValueError, "latch at 0.5 missed by 4"):
            m.verify(data)

    def test_segment_boundaries(self):
        data = study()
        data["checks"] = [[[-1,3],"latch",[[1,-1,1],[1,3,1]],1]]
        self.assertEqual(m.verify(data), 1)
        data["checks"][0][3] = .99
        with self.assertRaisesRegex(ValueError, "latch at -1 missed"):
            m.verify(data)
        # Recomputing the final target by subtraction would lose precision.
        data["objects"]["latch"]["move"] = [[0,1e6,0,0],[1,.1,0,0]]
        data["checks"] = [[[0,1],"latch",[[1e6,0,0],[.1,0,0]],0]]
        self.assertEqual(m.verify(data), 1)

    def test_only_final_target_misses(self):
        data = study()
        data["checks"] = [[[0,2],"latch",[[1,0,1],[1,3,1]],.5]]
        with self.assertRaisesRegex(ValueError, "latch at 2 missed by 1"):
            m.verify(data)

    def test_invalid_segment(self):
        data = study()
        p = [1,1,1]
        for t, target in [(0,[p,p]), ([0,1],[p,1]), ([0,1],[p,[1,1]]),
                          ([0,1],[[False,0,0],p]), ([0,1],[p,[0,0,1e7]])]:
            with self.subTest(target=target), self.assertRaises(ValueError):
                data["checks"] = [[t,"latch",target,1]]
                m.verify(data)

    def test_bad_hold(self):
        data = study()
        for times in [[], [1], [0,1,2], [2,1], [2,2], [False,1], [0,float("nan")],
                      [0,1e7], [-1e7,0], ["0",1], [0,None]]:
            with self.subTest(times=times), self.assertRaises(ValueError):
                data["checks"][0][0] = times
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
        with self.assertRaisesRegex(ValueError, "duplicate"):
            m.parse('{"abc":0,"abc":2}')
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
            source.unlink()
            source.write_bytes(b"different")
            self.assertEqual(save(None), 0)
            self.assertEqual(dest.read_bytes(), b"ok")

    def test_exact_keys(self):
        data = study()
        data["objects"]["latch"]["move"] = [[0,1,0,0], [1,0.1,0,0], [2,0.4,0,0]]
        data["checks"] = [[1,"latch",[0.1,0,0],0], [2,"latch",[0.4,0,0],0]]
        self.assertEqual(m.verify(data), 2)
        data["objects"]["stroke"]["span"] = [[0,0.01,1], [1,0.1,0.1]]
        self.assertEqual(m.sample(data, 1)["stroke"]["points"], [])


if __name__ == "__main__":
    import bpy

    data = study()
    for time, y in enumerate([None, 1, 3, 1, None]):
        _, parts = m.scene_at(data, time)
        if tuple(parts["latch"].location) != (1, min(time, 2), 1):
            raise ValueError("Solid did not follow its track")
        if y is None:
            if "stroke" in parts:
                raise ValueError("Zero extent should be invisible")
        elif tuple(parts["stroke"].data.splines[0].points[-1].co) != (1, y, 1, 1):
            raise ValueError("Curve endpoint did not follow the sampled path")
    data["objects"] = {"a": {"color": "cabaca", "box": [1,1,1]},
                       "b": {"color": "ffeecc", "box": [1,1,1], "move": [[0,1,1,0]]}}
    data.update(camera=[0,0,0.05], target=[0,0,0], width=.04)
    scene, parts = m.scene_at(data, 0)
    bpy.context.view_layer.update()

    def corners(node):
        obj = node.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return {tuple(obj.matrix_world @ v.co) for v in obj.data.vertices}

    shared = corners(parts["a"]) & corners(parts["b"])
    if shared != {(.5,.5,-.5), (.5,.5,.5)} or not 0 < scene.camera.data.clip_start < .045:
        raise ValueError("Expected edge contact and a visible near plane")
    print("Checked common box edge and near plane")
