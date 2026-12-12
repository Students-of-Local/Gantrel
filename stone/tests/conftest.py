"""During the split, check_sweep_layer.py runs these against the pinned assembly."""
from pathlib import Path

collect_ignore = []
if not (Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad").is_file():
    collect_ignore = [
        "test_bosl2_sweep.py",
        "test_bosl2_sweep_anchors.py",
        "test_bosl2_sweep_normals.py",
        "test_bosl2_sweep_grid.py",
        "test_bosl2_sweep_rounding.py",
        "test_bosl2_sweep_bore.py",
        "test_bosl2_joinery.py",
        "test_bosl2_partitions.py",
        "test_bosl2_threads.py",
        "test_bosl2_bearings.py",
        "test_bosl2_gears.py",
        "test_bosl2_gears_backing.py",
        "test_bosl2_gears_planets.py",
        "test_bosl2_gears_worm.py",
        "test_bosl2_bearings_pco.py",
        "test_bosl2_bearings_caps.py",
        "test_bosl2_bearings_metric.py",
        "test_bosl2_threads_nuts.py",
        "test_bosl2_threads_heads.py",
        "test_bosl2_partition_chamfer.py",
        "test_bosl2_partition_masks.py",
        "test_bosl2_joinery_contour.py",
        "test_bosl2_joinery_metaballs.py",
    ]
