"""Cross-check the transferred values against their recorded excerpts."""
from datetime import date
import json
from pathlib import Path
import re
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1] / "recipes/lib/refs"


def entries(name):
    return json.loads((ROOT / f"{name}.json").read_text())["entries"]


def test_record_provenance():
    seen = set()
    for name in ("design", "filament", "fit", "materials", "standards"):
        for row in entries(name):
            key = row["id"]
            assert key and key not in seen, key
            seen.add(key)
            link = urlsplit(row["url"])
            assert link.scheme in {"https", "http"} and link.hostname, key
            assert all(row[field].strip() for field in ("source", "cite", "quote")), key
            assert date.fromisoformat(row["checked"]).isoformat() == row["checked"], key
            assert row["value"] not in (None, ""), key
    assert len(seen) >= 282


def test_temperatures_match_quoted_ranges():
    pairs = set()
    for row in entries("filament"):
        if row["key"] not in {"bed", "nozzle"}:
            continue
        key = row["id"]
        match = re.search(r"(\d+)\s*([±-])\s*(\d+)", row["quote"])
        assert match, key
        a, b = int(match[1]), int(match[3])
        bounds = [a-b, a+b] if match[2] == "±" else [a, b]
        assert row["unit"] == "C" and row["value"] == bounds and bounds[0] < bounds[1], key
        assert key.endswith("." + row["key"]), key
        pairs.add((row["material"], row["key"]))
    assert len(pairs) >= 16
    assert {m for m, k in pairs if k == "bed"} == {m for m, k in pairs if k == "nozzle"}


def test_mechanical_values_match_quoted_axes():
    records = [r for r in entries("materials") if r["key"] in
               {"e_xy", "e_z", "tensile_xy", "tensile_z"}]
    assert len(records) >= 36
    for row in records:
        key, quote = row["id"], row["quote"]
        match = re.search(r"(\d+(?:\.\d+)?)\s*±", quote)
        assert match and float(match[1]) == row["value"], key
        assert row["unit"] == "MPa" and "mpa" in quote.lower(), key
        assert key.endswith("." + row["key"]), key
        if key == "tpu.e_z":
            assert row["assumption"].strip() and "(X-Y)" in quote, key
        elif key.endswith("_z"):
            assert "(Z)" in quote or "Interlayer Adhesion" in quote, key
        if key.endswith("_xy"):
            assert "(X-Y)" in quote or "(Horizontal)" in quote, key


def test_clearance_units_and_order():
    standards = entries("standards")
    assert sum(r["id"].startswith("iso273.m") for r in standards) >= 7
    assert sum(r["id"].startswith("us_clearance.") for r in standards) >= 4
    for row in standards:
        key, sizes = row["id"], row["value"]
        if key.startswith("iso273.m"):
            assert row["unit"] == "mm", key
            assert float(key.split(".m")[1]) < sizes["fine"] < sizes["medium"] < sizes["coarse"], key
        if key.startswith("us_clearance."):
            assert row["unit"] == "in" and 0 < sizes["close_fit"] < sizes["free_fit"], key
    fits = entries("fit")
    assert sum(r["id"].startswith("fit.class.") for r in fits) >= 5
    for row in fits:
        if row["id"].startswith("fit.class."):
            assert row["unit"] == "mm" and row["value"][0] < row["value"][1], row["id"]
            assert row["assumption"].strip() and "per side" in row["note"].lower(), row["id"]


def test_glass_transition_and_thermal_contraction():
    rows = {r["id"]: r for r in entries("materials")}
    for key, row in rows.items():
        if row["key"] != "tg":
            continue
        grade = key.split(".")[0]
        readings = [row, *row.get("others", [])]
        for reading in readings:
            assert float(re.search(r"([\d.]+)\s*°C$", reading["quote"])[1]) == reading["value"], key
        lowest = min(r["value"] for r in readings)
        assert row["value"] == lowest, key
        cte = rows[grade + ".cte"]["value"]
        assert rows[grade + ".shrink"]["value"] == round(cte * (lowest - 25) / 10000, 2), key


def test_z_strength_range_uses_only_tensile_tests():
    for row in entries("materials"):
        if row["key"] == "tensile_z" and "range" in row:
            values = [row["value"]] + [r["value"] for r in row["others"]
                                       if "interlayer adhesion" not in r["quote"].lower()]
            assert row["range"] == [min(values), max(values)], row["id"]


def test_fragment_floor():
    row = next(r for r in entries("fit") if r["id"] == "fit.fragments")
    assert "$fn>=3?$fn:3" in row["quote"]
    assert row["value"].startswith("n = max(3, $fn) if $fn > 0,")


def test_clearances_match_drill_tables():
    for row in entries("standards"):
        key, sizes = row["id"], row["value"]
        if key.startswith("iso273.m"):
            cols = row["quote"].split()[-8:]
            assert cols[0].lower() == key.split(".", 1)[1]
            assert [sizes[k] for k in ("fine", "medium", "coarse")] == list(map(float, cols[2::2]))
        if key.startswith("us_clearance."):
            screw, close, a, free, b = row["quote"].split(" (")[0].split(" | ")
            assert screw == "#" + key.split(".no")[1]
            for kind, drill, inches in (("close", close, a), ("free", free, b)):
                assert sizes[kind + "_drill"] == "#" + drill
                assert sizes[kind + "_fit"] == float(inches)
                assert sizes["value_mm"][kind + "_fit"] == round(float(inches) * 25.4, 3)
