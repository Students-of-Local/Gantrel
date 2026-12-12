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
