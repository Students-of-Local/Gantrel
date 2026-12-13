"""Print checks for files imported without a recipe."""
import trimesh

from smoothstone import modelprint


def test_checked_model_fits_the_selected_bed(tmp_path):
    path = tmp_path / "cube.stl"
    trimesh.creation.box((20, 20, 20)).apply_translation((0, 0, 10)).export(path)
    for bed, fits in [((220, 220, 220), True), ((15, 15, 15), False)]:
        checks = modelprint.found_checks(str(path), bed)["checks"]
        assert next(c["ok"] for c in checks if c["name"] == "bed") == fits
        assert all(c["ok"] for c in checks) == fits
