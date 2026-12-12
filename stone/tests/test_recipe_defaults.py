"""Compare catalog defaults with the values used when opening each recipe directly."""
import json
from pathlib import Path
import re


def test_recipe_defaults():
    recipes = Path(__file__).resolve().parents[1] / "recipes"
    manifests = sorted(recipes.glob("*/recipe.json"))
    assert len(manifests) >= 26
    for path in manifests:
        spec = json.loads(path.read_text())
        source = path.with_suffix(".scad").read_text()
        seen = set()
        for param in spec["params"]:
            name, default = param["name"], param["default"]
            key = (path.parent.name, name)
            assert name not in seen, key
            seen.add(name)
            if "choices" in param:
                assert default in param["choices"], key
            if "min" in param:
                assert default >= param["min"], key
            if "max" in param:
                assert default <= param["max"], key
            # The image pipeline uses these before passing the mesh to OpenSCAD.
            if key in {("figure", "style"), ("figure", "seed")}:
                continue
            values = re.findall(r"^" + re.escape(name) + r"\s*=\s*([^;]+);", source, re.M)
            assert len(values) == 1, key
            actual = json.loads(values[0])
            assert actual == default and isinstance(actual, bool) == isinstance(default, bool), key
