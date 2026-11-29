"""Tests for gantrel_parts.pcb: KiCad .kicad_pcb matching, arc/model transforms, and manifest seam."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from gantrel_parts import pcb

from test_parts import env_stub, run_cli  # noqa: F401


SAMPLE_PCB = """(kicad_pcb (version 20240108) (generator pcbnew)
  (general (thickness 1.6))
  (gr_rect (start 100 50) (end 160 90) (layer "Edge.Cuts"))
  (footprint "Connector_USB:USB_C_Receptacle_GCT_USB4105"
    (layer "F.Cu")
    (at 130 52 180)
    (property "Reference" "J1")
    (property "Value" "USB_C")
    (model "${KICAD8_3DMODEL_DIR}/RF_Module.3dshapes/ESP-WROOM-02.step" (hide yes))
    (model "${KICAD8_3DMODEL_DIR}/Connector_USB.3dshapes/USB_C_Receptacle_GCT_USB4105.wrl"
      (offset (xyz 0 0 0.5))
      (rotate (xyz 0 0 90))
    )
  )
  (footprint "RF_Module:ESP-WROOM-02"
    (layer "F.Cu")
    (at 120 70 0)
    (fp_text reference "U1")
    (fp_text value "ESP-WROOM-02")
  )
  (footprint "Battery:BatteryHolder_Keystone_1042_1x18650"
    (layer "B.Cu")
    (at 130 75 90)
    (property "Reference" "BT1")
    (property "Value" "18650")
  )
  (footprint "Resistor_SMD:R_0603_1608Metric"
    (layer "F.Cu")
    (at 110 60 0)
    (property "Reference" "R1")
    (property "Value" "10k")
  )
)"""

EMPTY_PCB = """(kicad_pcb (version 20240108)
  (gr_rect (start 0 0) (end 40 30) (layer "Edge.Cuts"))
  (footprint "Resistor_SMD:R_0603_1608Metric" (layer "F.Cu") (at 10 10 0) (property "Reference" "R1"))
)"""


def test_match_pcb_models_transforms_arcs_and_flipped_y(env_stub, tmp_path, capsys):
    assert run_cli(["fetch", "--yes"], capsys)[0] == 0

    pcb_file = tmp_path / "board.kicad_pcb"
    pcb_file.write_text(SAMPLE_PCB, encoding="utf-8")

    code, res = run_cli(["match-pcb", str(pcb_file)], capsys)
    assert code == 0 and res["ok"]
    assert res["board_mm"] == [60.0, 40.0, 1.6]
    assert res["matched_count"] == 3 and res["unmatched_count"] == 1
    assert res["max_top_height_mm"] == 4.26
    assert res["max_bottom_height_mm"] == 14.5
    assert res["recommended_min_internal_height_mm"] == 20.96

    by_ref = {m["reference"]: m for m in res["matched"]}
    # Hidden model skipped; visible USB-C model matched with rotate z=90 -> 180 - 90 = 90 deg and offset z=0.5.
    assert by_ref["J1"]["part"]["package"] == "USB-C"
    assert by_ref["J1"]["match_quality"] == "exact_model"
    assert by_ref["J1"]["composed_rz_deg"] == 90.0
    assert by_ref["J1"]["model_offset_mm"] == [0.0, 0.0, 0.5]
    assert by_ref["J1"]["board_xy_mm"] == [30.0, 38.0]
    assert by_ref["J1"]["centered_xy_mm"] == [0.0, 18.0]
    assert by_ref["J1"]["cutout"]["panel_cutout_mm"] == [9.54, 4.86]
    assert by_ref["U1"]["match_quality"] == "exact_footprint"
    assert by_ref["BT1"]["layer"] == "B.Cu"

    # KiCad 6+ gr_arc crossing cardinal extremum (radius 10 centered at 10,10: top half from 0,10 via 10,0 to 20,10 + bottom arc).
    arc6 = tmp_path / "arc6.kicad_pcb"
    arc6.write_text(
        '(kicad_pcb (gr_arc (start 0 10) (mid 17.071 2.929) (end 10 20) (layer "Edge.Cuts")))',
        encoding="utf-8",
    )
    code, arc_res = run_cli(["match-pcb", str(arc6)], capsys)
    assert code == 0 and arc_res["board_mm"][0] == pytest.approx(20.0, abs=0.05) and arc_res["board_mm"][1] == pytest.approx(20.0, abs=0.05)

    # KiCad 5 gr_arc (start = center, end = arc start, angle = sweep deg).
    arc5 = tmp_path / "arc5.kicad_pcb"
    arc5.write_text(
        '(kicad_pcb (gr_arc (start 10 10) (end 20 10) (angle 180) (layer "Edge.Cuts")))',
        encoding="utf-8",
    )
    code, arc5_res = run_cli(["match-pcb", str(arc5)], capsys)
    assert code == 0 and arc5_res["board_mm"][0] == pytest.approx(20.0, abs=0.05) and arc5_res["board_mm"][1] == pytest.approx(10.0, abs=0.05)

    bad = tmp_path / "not_pcb.txt"
    bad.write_text("(something_else 1 2 3)")
    assert run_cli(["match-pcb", str(bad)], capsys)[0] == 2
    assert run_cli(["match-pcb", str(tmp_path / "missing.kicad_pcb")], capsys)[0] == 1


def test_place_place_pcb_unplace_and_security_boundaries(env_stub, tmp_path, monkeypatch, capsys):
    assert run_cli(["fetch", "--yes"], capsys)[0] == 0
    work = tmp_path / "work"
    work.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.chdir(work)
    # Stale inherited PWD pointing at parent dir must NEVER allow outside-cwd job paths.
    monkeypatch.setenv("PWD", str(tmp_path))

    pid = "Connector_USB__USB_C_Receptacle_GCT_USB4105"
    assert run_cli(["place", pid, "--job", str(outside)], capsys)[0] == 2
    assert run_cli(["place", pid, "--job", "../outside"], capsys)[0] == 2

    code, res = run_cli(
        ["place", pid, "--job", "enclosure-job", "--x", "12.5", "--y", "0", "--z", "3.2", "--rz", "90", "--label", "J1"],
        capsys,
    )
    assert code == 0 and res["ok"] and res["count"] == 1 and not res["glb_cached"]

    # Updating an existing label succeeds even when at MAX_PLACED.
    monkeypatch.setattr(pcb, "MAX_PLACED", 1)
    code, res = run_cli(["place", pid, "--job", "enclosure-job", "--x", "15", "--label", "J1"], capsys)
    assert code == 0 and res["count"] == 1 and res["placed"]["position_mm"][0] == 15.0
    assert run_cli(["place", pid, "--job", "enclosure-job", "--label", "J2"], capsys)[0] == 2
    monkeypatch.setattr(pcb, "MAX_PLACED", 128)

    # place-pcb replaces prior staged parts by default so deleted/renamed parts do not linger.
    pcb_file = work / "board.kicad_pcb"
    pcb_file.write_text(SAMPLE_PCB, encoding="utf-8")
    code, staged = run_cli(["place-pcb", str(pcb_file), "--job", "enclosure-job", "--z", "5.4"], capsys)
    assert code == 0 and staged["replaced"] is True and staged["staged_count"] == 3 and staged["total_count"] == 3
    manifest = json.loads((work / "enclosure-job" / "components.json").read_text())
    by_label = {c["label"]: c for c in manifest["components"]}
    assert by_label["J1"]["position_mm"] == [0.0, 18.0, 5.9] and by_label["J1"]["rotation_z_deg"] == 90.0
    assert by_label["BT1"]["position_mm"] == [0.0, -5.0, 3.8] and by_label["BT1"]["flip_x"]

    # 0-match PCB still validates job, tier, and z_mm (cannot bypass containment or NaN).
    empty_pcb = work / "empty.kicad_pcb"
    empty_pcb.write_text(EMPTY_PCB, encoding="utf-8")
    assert run_cli(["place-pcb", str(empty_pcb), "--job", "../outside"], capsys)[0] == 2
    with pytest.raises(pcb.catalog.Refused):
        pcb.place_pcb(empty_pcb, "enclosure-job", tier="web")
    with pytest.raises(pcb.catalog.Refused):
        pcb.place_pcb(empty_pcb, "enclosure-job", z_mm=math.nan)

    # unplace --all clears all staged parts.
    code, cleared = run_cli(["unplace", "--all", "--job", "enclosure-job"], capsys)
    assert code == 0 and cleared["removed"] == 3 and cleared["count"] == 0

    # Symlink components.json is refused by placed, place, unplace, and resolve_manifest.
    sym_job = work / "sym-manifest-job"
    sym_job.mkdir()
    secret = outside / "secret.json"
    secret.write_text(json.dumps({"attribution": "leaked", "components": [{"id": pid, "label": "S1"}]}))
    (sym_job / "components.json").symlink_to(secret)
    assert run_cli(["placed", "--job", "sym-manifest-job"], capsys)[0] == 2
    assert run_cli(["place", pid, "--job", "sym-manifest-job"], capsys)[0] == 2
    assert run_cli(["unplace", "S1", "--job", "sym-manifest-job"], capsys)[0] == 2
    res_m = pcb.resolve_manifest(sym_job)
    assert not res_m["exists"] and res_m["attribution"] is None and res_m["components"] == []

    # Symlink job directory is refused.
    (work / "link-job").symlink_to(outside)
    assert run_cli(["place", pid, "--job", "link-job"], capsys)[0] == 2


def test_resolve_manifest_explicit_statuses_and_stable_keys(env_stub, tmp_path, monkeypatch, capsys):
    assert run_cli(["fetch", "--yes"], capsys)[0] == 0
    pid = "Connector_USB__USB_C_Receptacle_GCT_USB4105"
    assert run_cli(["fetch", "--yes", "--id", pid, "--tier", "engine"], capsys)[0] == 0

    job = tmp_path / "manifest-job"
    job.mkdir()
    (job / "components.json").write_text(json.dumps({
        "components": [
            {"label": "J1", "id": pid, "tier": "engine", "position_mm": [1, 2, 3]},
            {"label": "U1", "id": "RF_Module__ESP-WROOM-02", "tier": "engine"},
            {"label": "W1", "id": pid, "tier": "web"},
            {"label": "X1", "id": "No_Such_Part", "tier": "engine"},
        ]
    }))
    res = pcb.resolve_manifest(job)
    assert res["exists"] and res["error"] is None
    by_lbl = {c["label"]: c for c in res["components"]}
    assert by_lbl["J1"]["status"] == "cached" and ("engine", pid) in res["glb_paths"]
    assert by_lbl["U1"]["status"] == "not_fetched"
    assert by_lbl["W1"]["status"] == "disallowed_tier"
    assert by_lbl["X1"]["status"] == "unknown_part"
