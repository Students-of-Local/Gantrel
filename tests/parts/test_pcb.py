"""Tests for gantrel_parts.manifest and gantrel_parts.pcb."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from gantrel_parts import manifest, pcb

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
      (offset (xyz 2 1 0.5))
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
    (at 130 75 0)
    (property "Reference" "BT1")
    (property "Value" "18650")
    (model "${KICAD8_3DMODEL_DIR}/Battery.3dshapes/BatteryHolder_Keystone_1042_1x18650.step"
      (offset (xyz 0 5 1))
      (rotate (xyz 0 0 90))
    )
  )
  (footprint "Connector_USB:USB_C_Receptacle_GCT_USB4105"
    (layer "F.Cu")
    (at 115 60 0)
    (property "Reference" "DNP1")
    (model "${KICAD8_3DMODEL_DIR}/Connector_USB.3dshapes/USB_C_Receptacle_GCT_USB4105.step" (hide yes))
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


def test_match_pcb_hidden_models_bcu_transforms_heights_and_arcs(env_stub, tmp_path, capsys):
    assert run_cli(["fetch", "--yes"], capsys)[0] == 0

    pcb_file = tmp_path / "board.kicad_pcb"
    pcb_file.write_text(SAMPLE_PCB, encoding="utf-8")

    code, res = run_cli(["match-pcb", str(pcb_file), "--json"], capsys)
    assert code == 0 and res["ok"]
    assert res["board_mm"] == [60.0, 40.0, 1.6]
    # DNP1 has only a hidden model so it stays unmatched alongside R1.
    assert res["matched_count"] == 3 and res["unmatched_count"] == 2
    assert res["max_top_height_mm"] == 4.76  # J1: 4.26 + off_z 0.5
    assert res["max_bottom_height_mm"] == 15.5  # BT1: 14.5 + off_z 1.0
    # 15.5 bottom + 1.6 board + 4.76 top + 2 * 0.30 FDM clearance = 22.46 mm
    assert res["recommended_min_internal_height_mm"] == 22.46

    by_ref = {m["reference"]: m for m in res["matched"]}
    # J1 at (130, 52, rot=180) with model offset (2, 1, 0.5) -> rotated 180 deg = (-2, -1) -> board (28, 37), centered (-2, 17).
    assert by_ref["J1"]["composed_rz_deg"] == 90.0
    assert by_ref["J1"]["board_xy_mm"] == [28.0, 37.0]
    assert by_ref["J1"]["centered_xy_mm"] == [-2.0, 17.0]
    assert by_ref["J1"]["cutout"]["panel_cutout_mm"] == [9.54, 4.86]
    # BT1 on B.Cu at (130, 75, rot=0) with offset (0, 5, 1) and rotate (0, 0, 90): Rx(180) flips off_y -> -5 and rz -> +90.
    assert by_ref["BT1"]["centered_xy_mm"] == [0.0, -10.0]
    assert by_ref["BT1"]["composed_rz_deg"] == 90.0

    # Non-planar rx/ry rotation emits an explicit warning.
    tilted = tmp_path / "tilted.kicad_pcb"
    tilted.write_text(
        '(kicad_pcb (gr_rect (start 0 0) (end 40 30) (layer "Edge.Cuts"))'
        '(footprint "RF_Module:ESP-WROOM-02" (layer "F.Cu") (at 20 15 0) (property "Reference" "U9")'
        ' (model "RF_Module.3dshapes/ESP-WROOM-02.step" (rotate (xyz 90 0 0)))))'
    )
    code, t_res = run_cli(["match-pcb", str(tilted)], capsys)
    assert code == 0 and any("non-planar model rotation" in w for w in t_res["warnings"])

    # KiCad 6+ and KiCad 5 gr_arc cardinal extrema.
    arc6 = tmp_path / "arc6.kicad_pcb"
    arc6.write_text('(kicad_pcb (gr_arc (start 0 10) (mid 17.071 2.929) (end 10 20) (layer "Edge.Cuts")))')
    code, arc_res = run_cli(["match-pcb", str(arc6)], capsys)
    assert code == 0 and arc_res["board_mm"][0] == pytest.approx(20.0, abs=0.05) and arc_res["board_mm"][1] == pytest.approx(20.0, abs=0.05)
    arc5 = tmp_path / "arc5.kicad_pcb"
    arc5.write_text('(kicad_pcb (gr_arc (start 10 10) (end 20 10) (angle 180) (layer "Edge.Cuts")))')
    code, arc5_res = run_cli(["match-pcb", str(arc5)], capsys)
    assert code == 0 and arc5_res["board_mm"][0] == pytest.approx(20.0, abs=0.05) and arc5_res["board_mm"][1] == pytest.approx(10.0, abs=0.05)


def test_place_pcb_dedup_append_unplace_and_security_boundaries(env_stub, tmp_path, monkeypatch, capsys):
    assert run_cli(["fetch", "--yes"], capsys)[0] == 0
    work = tmp_path / "work"
    work.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setenv("PWD", str(tmp_path))

    pid = "Connector_USB__USB_C_Receptacle_GCT_USB4105"
    assert run_cli(["place", pid, "--job", str(outside)], capsys)[0] == 2
    assert run_cli(["place", pid, "--job", "../outside"], capsys)[0] == 2

    # Explicit workspace_root works independently of process cwd.
    alt_ws = tmp_path / "alt-ws"
    alt_ws.mkdir()
    p_alt = manifest.place_part("job-a", pid, label="A1", workspace_root=alt_ws)
    assert p_alt["ok"] and (alt_ws / "job-a" / "components.json").is_file()
    assert manifest.list_placed("job-a", workspace_root=alt_ws)["count"] == 1

    # Duplicate PCB refs ("J?", "J?") and leading-punctuation ref ("-J1") disambiguate cleanly.
    dup_pcb = work / "dup.kicad_pcb"
    dup_pcb.write_text(
        '(kicad_pcb (gr_rect (start 0 0) (end 40 40) (layer "Edge.Cuts"))'
        '(footprint "Connector_USB:USB_C_Receptacle_GCT_USB4105" (layer "F.Cu") (at 10 20 0) (property "Reference" "J?"))'
        '(footprint "Connector_USB:USB_C_Receptacle_GCT_USB4105" (layer "F.Cu") (at 20 20 0) (property "Reference" "J?"))'
        '(footprint "RF_Module:ESP-WROOM-02" (layer "F.Cu") (at 30 20 0) (property "Reference" "-U1")))'
    )
    code, staged = run_cli(["place-pcb", str(dup_pcb), "--job", "dup-job", "--json"], capsys)
    assert code == 0 and staged["staged_count"] == 3 and staged["total_count"] == 3
    labels = [c["label"] for c in json.loads((work / "dup-job" / "components.json").read_text())["components"]]
    assert labels == ["J", "J_2", "U1"]

    # --append merges without dropping existing parts; single-target unplace removes one; conflicting target+--all refuses.
    code, extra = run_cli(["place", pid, "--job", "dup-job", "--label", "KEEP", "--json"], capsys)
    assert code == 0 and extra["count"] == 4
    code, app = run_cli(["place-pcb", str(dup_pcb), "--job", "dup-job", "--append", "--json"], capsys)
    assert code == 0 and app["replaced"] is False and app["total_count"] == 4
    code, unp = run_cli(["unplace", "KEEP", "--job", "dup-job", "--json"], capsys)
    assert code == 0 and unp["removed"] == 1 and unp["count"] == 3
    assert run_cli(["unplace", "J", "--all", "--job", "dup-job"], capsys)[0] == 2
    assert run_cli(["unplace", "--all", "--job", "never-created-job"], capsys)[0] == 0
    assert not (work / "never-created-job").exists()

    # PCB without Edge.Cuts refused by place-pcb; 0-match PCB still validates job/tier/z_mm.
    no_edge = work / "no_edge.kicad_pcb"
    no_edge.write_text('(kicad_pcb (footprint "RF_Module:ESP-WROOM-02" (layer "F.Cu") (at 10 10 0) (property "Reference" "U1")))')
    assert run_cli(["place-pcb", str(no_edge), "--job", "dup-job"], capsys)[0] == 2
    empty_pcb = work / "empty.kicad_pcb"
    empty_pcb.write_text(EMPTY_PCB)
    assert run_cli(["place-pcb", str(empty_pcb), "--job", "../outside"], capsys)[0] == 2

    # Symlink job_dir AND symlink components.json are both refused via O_NOFOLLOW.
    (outside / "components.json").write_text(json.dumps({"attribution": "LEAK", "components": [{"id": pid, "label": "S1"}]}))
    (work / "link-job").symlink_to(outside)
    res_sym_dir = manifest.resolve_manifest(work / "link-job")
    assert res_sym_dir["refused"] and not res_sym_dir["exists"] and res_sym_dir["attribution"] is None

    sym_file_job = work / "sym-file-job"
    sym_file_job.mkdir()
    (sym_file_job / "components.json").symlink_to(outside / "components.json")
    assert run_cli(["placed", "--job", "sym-file-job"], capsys)[0] == 2
    assert manifest.resolve_manifest(sym_file_job)["refused"]


def test_resolve_manifest_hydration_validation_and_unfetched_catalog(env_stub, tmp_path, monkeypatch, capsys):
    stub, cache, _ = env_stub
    pid = "Connector_USB__USB_C_Receptacle_GCT_USB4105"

    job = tmp_path / "mjob"
    job.mkdir()
    (job / "components.json").write_text(json.dumps({
        "components": [
            {"label": "J1", "id": pid, "tier": "engine"},
            {"label": "U1", "id": "RF_Module__ESP-WROOM-02", "tier": "engine"},
            {"label": "BAD_FLIP", "id": pid, "tier": "engine", "flip_x": "false"},
            {"label": "BAD_POS", "id": pid, "tier": "engine", "position_mm": ["bad", 0, 0]},
            {"label": "W1", "id": pid, "tier": "web"},
            {"label": "X1", "id": "No_Such_Part", "tier": "engine"},
        ]
    }))

    # Before catalog fetch: resolve_manifest reports catalog_error (not unknown_part).
    before = manifest.resolve_manifest(job)
    assert before["exists"] and before["error"] is not None
    assert before["components"][0]["status"] == "catalog_error"

    # Fetch catalog and USB-C GLB; minimal manifest entries hydrate canonical title/size_mm from verified catalog.
    assert run_cli(["fetch", "--yes"], capsys)[0] == 0
    assert run_cli(["fetch", "--yes", "--id", pid, "--tier", "engine"], capsys)[0] == 0
    after = manifest.resolve_manifest(job)
    by_lbl = {c["label"]: c for c in after["components"]}
    assert by_lbl["J1"]["status"] == "cached" and ("engine", pid) in after["glb_paths"]
    assert by_lbl["J1"]["size_mm"] == [8.94, 4.26, 7.78] and "USB C" in by_lbl["J1"]["title"]
    assert by_lbl["U1"]["status"] == "not_fetched" and by_lbl["U1"]["size_mm"] == [18.0, 2.927, 20.0]
    assert by_lbl["BAD_FLIP"]["status"] == "invalid_entry" and by_lbl["BAD_FLIP"]["flip_x"] is False
    assert by_lbl["BAD_POS"]["status"] == "invalid_entry"
    assert by_lbl["W1"]["status"] == "disallowed_tier"
    assert by_lbl["X1"]["status"] == "unknown_part"

    # Corrupting cached GLB surfaces status="invalid_glb".
    glb_path = after["glb_paths"][("engine", pid)]
    glb_path.write_bytes(b"corrupt")
    bad_glb = manifest.resolve_manifest(job)
    assert {c["label"]: c for c in bad_glb["components"]}["J1"]["status"] == "invalid_glb"
