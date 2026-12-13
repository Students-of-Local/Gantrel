"""Only delivered geometry can establish a model's size."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import models_grade as mg


@pytest.mark.parametrize("fault", ["none", "external", "link", "scale", "nonfinite", "duplicate", "empty", "damaged"])
def test_size_is_measured_on_delivered_rigid_parts(tmp_path, fault):
    job = tmp_path / "job"
    folder = job / "build/model"
    folder.mkdir(parents=True)
    stl = job / "tower.stl"
    trimesh.creation.box((10, 10, 5 if fault == "scale" else 10)).export(stl)
    if fault in {"external", "link"}:
        outside = stl.rename(tmp_path / "tower.stl")
        if fault == "link":
            stl.symlink_to(outside)
        else:
            stl = outside
    if fault == "damaged":
        stl.write_bytes(b"broken")
    transform = np.eye(4)
    if fault == "scale":
        transform[2, 2] = .5
    if fault == "nonfinite":
        transform[0, 0] = float("nan")
    item = {"file": str(stl), "to_print": transform.tolist()}
    parts = [] if fault == "empty" else [item] * (2 if fault == "duplicate" else 1)
    (folder / "parts.json").write_text(json.dumps({"parts": parts, "passed": True}))
    (job / "credits.txt").write_text("Tower by Maker\nLicense: CC BY 4.0\nSource: https://example.org/tower\n")
    model = {"bed": [220] * 3, "size": {"mode": "z", "mm": 10}}
    result = mg.grade(job, {"expect": {"models": model}}, checks=False)
    assert result["pass"] is (fault == "none"), result
