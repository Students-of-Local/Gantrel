"""During the split, check_sweep_layer.py runs these against the pinned assembly."""
from pathlib import Path

collect_ignore = []
if (Path(__file__).resolve().parents[1] / "vendor/BOSL2/skin.scad.part").is_file():
    collect_ignore = [
        "test_bosl2_sweep.py",
        "test_bosl2_sweep_anchors.py",
        "test_bosl2_sweep_normals.py",
    ]
