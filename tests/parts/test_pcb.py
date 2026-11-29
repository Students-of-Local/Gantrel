"""Tests for gantrel_parts.pcb: KiCad .kicad_pcb footprint matching and Studio components.json staging."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from gantrel_parts import cli, pcb

from test_parts import env_stub, run_cli  # noqa: F401


SAMPLE_PCB = """(kicad_pcb (version 20240108) (generator pcbnew)
  (general (thickness 1.6))
  (gr_rect (start 100 50) (end 160 90) (layer "Edge.Cuts"))
  (footprint "Connector_USB:USB_C_Receptacle_GCT_USB4105"
    (layer "F.Cu")
    (at 130 52 180)
    (property "Reference" "J1")
    (property "Value" "USB_C")
    (model "${KICAD8_3DMODEL_DIR}/Connector_USB.3dshapes/USB_C_Receptacle_GCT_USB4105.wrl")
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


def test_match_pcb_extracts_heights_cutouts_and_flipped_y(env_stub, tmp_path, capsys):
    assert run_cli(["fetch", "--yes"], capsys)[0] == 0

    pcb_file = tmp_path / "board.kicad_pcb"
    pcb_file.write_text(SAMPLE_PCB, encoding="utf-8")

    code, res = run_cli(["match-pcb", str(pcb_file)], capsys)
    assert code == 0 and res["ok"]
    assert res["board_mm"] == [60.0, 40.0, 1.6]
    assert res["matched_count"] == 3 and res["unmatched_count"] == 1
    assert res["max_top_height_mm"] == 4.26
    assert res["max_bottom_height_mm"] == 14.5
    # 14.5 bottom + 1.6 board + 4.26 top + 2 * 0.30 FDM clearance = 20.96 mm
    assert res["recommended_min_internal_height_mm"] == 20.96

    by_ref = {m["reference"]: m for m in res["matched"]}
    assert by_ref["J1"]["match_quality"] == "exact_model"
    assert by_ref["J1"]["board_xy_mm"] == [30.0, 38.0]  # Y flipped: 90 - 52 = 38
    assert by_ref["J1"]["centered_xy_mm"] == [0.0, 18.0]  # centered: (130-130, 70-52)
    assert by_ref["J1"]["cutout"]["panel_cutout_mm"] == [9.54, 4.86]
    assert by_ref["U1"]["match_quality"] == "exact_footprint"
    assert "cutout" not in by_ref["U1"]
    assert by_ref["BT1"]["layer"] == "B.Cu"

    bad = tmp_path / "not_pcb.txt"
    bad.write_text("(something_else 1 2 3)")
    assert run_cli(["match-pcb", str(bad)], capsys)[0] == 2
    assert run_cli(["match-pcb", str(tmp_path / "missing.kicad_pcb")], capsys)[0] == 1


def test_place_place_pcb_unplace_and_job_containment(env_stub, tmp_path, monkeypatch, capsys):
    assert run_cli(["fetch", "--yes"], capsys)[0] == 0
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    pid = "Connector_USB__USB_C_Receptacle_GCT_USB4105"
    code, res = run_cli(
        ["place", pid, "--job", "enclosure-job", "--x", "12.5", "--y", "0", "--z", "3.2", "--rz", "90", "--label", "J1"],
        capsys,
    )
    assert code == 0 and res["ok"] and res["count"] == 1 and not res["glb_cached"]
    assert res["placed"]["position_mm"] == [12.5, 0.0, 3.2] and res["placed"]["rotation_z_deg"] == 90.0

    # Updating same label replaces in place instead of duplicating.
    code, res = run_cli(["place", pid, "--job", "enclosure-job", "--x", "15", "--label", "J1"], capsys)
    assert code == 0 and res["count"] == 1 and res["placed"]["position_mm"][0] == 15.0

    code, listed = run_cli(["placed", "--job", "enclosure-job"], capsys)
    assert code == 0 and listed["count"] == 1 and listed["components"][0]["label"] == "J1"

    code, unp = run_cli(["unplace", "J1", "--job", "enclosure-job"], capsys)
    assert code == 0 and unp["removed"] == 1 and unp["count"] == 0

    # place-pcb stages top and bottom components with centered XY and B.Cu flip_x.
    pcb_file = work / "board.kicad_pcb"
    pcb_file.write_text(SAMPLE_PCB, encoding="utf-8")
    code, staged = run_cli(["place-pcb", str(pcb_file), "--job", "pcb-job", "--z", "5.4"], capsys)
    assert code == 0 and staged["ok"] and staged["staged_count"] == 3 and staged["unmatched_count"] == 1
    manifest = json.loads((work / "pcb-job" / "components.json").read_text())
    by_label = {c["label"]: c for c in manifest["components"]}
    assert by_label["J1"]["position_mm"] == [0.0, 18.0, 5.4] and not by_label["J1"]["flip_x"]
    assert by_label["BT1"]["position_mm"] == [0.0, -5.0, 3.8] and by_label["BT1"]["flip_x"]

    # Path traversal, outside-cwd, symlink, and non-finite coords refused.
    assert run_cli(["place", pid, "--job", "../outside"], capsys)[0] == 2
    assert run_cli(["place", pid, "--job", str(tmp_path)], capsys)[0] == 2
    outside = tmp_path / "outside"
    outside.mkdir()
    (work / "link-job").symlink_to(outside)
    assert run_cli(["place", pid, "--job", "link-job"], capsys)[0] == 2
    with pytest.raises(pcb.catalog.Refused):
        pcb.place_part("enclosure-job", pid, x_mm=math.nan)
    with pytest.raises(pcb.catalog.Refused):
        pcb.place_part("enclosure-job", pid, tier="web")
