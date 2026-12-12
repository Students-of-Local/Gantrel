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
    for name in ("design", "filament", "fit", "materials", "standards",
                 "printer_settings", "slicer", "failsim"):
        for row in entries(name):
            key = row["id"]
            assert key and key not in seen, key
            seen.add(key)
            assert row["source"].strip() and row["cite"].strip(), key
            if name == "failsim" and not row["url"]:
                assert row["assumption"].strip(), key
                if "range" in row:
                    low, high = row["range"]
                    assert low <= row["value"] <= high, key
            else:
                link = urlsplit(row["url"])
                assert link.scheme in {"https", "http"} and link.hostname, key
                if key == "failsim.pbd":
                    assert row["unit"] == "method" and row["note"].strip()
                elif key == "failsim.contamination":
                    assert row["assumption"].strip()
                    assert row["range"] == [round(4/231, 3), round(7.8/160, 3)]
                    assert row["value"] == row["range"][1]
                else:
                    assert row["quote"].strip(), key
            assert date.fromisoformat(row["checked"]).isoformat() == row["checked"], key
            if key == "failsim.no_peel":
                # Missing adhesion data must not become a numeric verdict.
                assert row["value"] == "" and row["assumption"].strip(), key
            else:
                assert row["value"] not in (None, ""), key
    assert len(seen) >= 605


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


def test_printer_material_coverage():
    materials = {"PLA", "PETG", "ABS", "ASA", "PC", "PA", "TPU", "PLA-CF", "PETG-CF"}
    profiles = {}
    for row in entries("printer_settings"):
        printer, kind = row["id"].rsplit(".", 1)
        profiles.setdefault(printer, {})[kind] = row["value"]
    assert len(profiles) >= 21
    for printer, profile in profiles.items():
        assert materials | {"process"} <= profile.keys(), printer
        process = profile["process"]
        assert process["layer"] > 0 and process["retract_mm"] >= 0, printer
        for group in ("widths", "speeds", "accels"):
            assert min(process[group].values()) > 0, (printer, group)
        for kind in materials:
            settings = profile[kind]
            assert 0 <= settings["fan_min"] <= settings["fan_max"] <= 100, (printer, kind)
            assert settings["fan_min_layer_s"] >= settings["fan_max_layer_s"] > 0, (printer, kind)
            assert settings["max_flow"] > 0 and settings["diameter"] > 0, (printer, kind)
            assert settings["nozzle"] > settings["bed"] >= 0, (printer, kind)


def test_k2_slicer_matches_process():
    printer = {r["id"]: r["value"] for r in entries("printer_settings")}
    process = printer["orca.creality_k2.process"]
    slicer = {r["id"]: r["value"] for r in entries("slicer")}
    for group in ("shells", "speeds", "widths", "accels"):
        expected = slicer["slicer.k2_" + group]
        # Jerk is recorded separately in mm/s, outside the acceleration map.
        assert process[group] == {k: v for k, v in expected.items() if not k.startswith("jerk_")}
    limits = slicer["slicer.k2_machine"]
    assert max(process["speeds"].values()) <= limits["max_speed_xy"]
    assert max(process["accels"].values()) <= limits["max_accel"]
