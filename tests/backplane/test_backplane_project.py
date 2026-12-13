"""Tests for KiCad PCB inspection, .fab.json validation, RTL/firmware checks, and PCB-to-enclosure handoff."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from gantrel_solid import build as solid_build

# Compact wearable EMG-sensor PCB fixture (42 x 26 x 1.6 mm, 4 layers, 4 M2.5 mounting holes)
GOOD_PCB = """(kicad_pcb (version 20240108) (generator pcbnew)
  (general (thickness 1.6))
  (layers
    (0 "F.Cu" signal)
    (1 "In1.Cu" power)
    (2 "In2.Cu" signal)
    (31 "B.Cu" signal)
    (44 "Edge.Cuts" user)
  )
  (net 0 "")
  (net 1 "GND")
  (net 2 "+3V3")
  (gr_rect (start 100 50) (end 142 76) (layer "Edge.Cuts"))
  (segment (start 105 55) (end 120 55) (width 0.2) (layer "F.Cu") (net 2))
  (via (at 115 60) (size 0.65) (drill 0.3) (layers "F.Cu" "B.Cu") (net 1))
  (footprint "MountingHole:MountingHole_2.7mm_M2.5" (layer "F.Cu") (at 103 53)
    (pad "" np_thru_hole circle (at 0 0) (size 2.7 2.7) (drill 2.7) (layers "*.Cu" "*.Mask"))
  )
  (footprint "MountingHole:MountingHole_2.7mm_M2.5" (layer "F.Cu") (at 139 53)
    (pad "" np_thru_hole circle (at 0 0) (size 2.7 2.7) (drill 2.7) (layers "*.Cu" "*.Mask"))
  )
  (footprint "MountingHole:MountingHole_2.7mm_M2.5" (layer "F.Cu") (at 103 73)
    (pad "" np_thru_hole circle (at 0 0) (size 2.7 2.7) (drill 2.7) (layers "*.Cu" "*.Mask"))
  )
  (footprint "MountingHole:MountingHole_2.7mm_M2.5" (layer "F.Cu") (at 139 73)
    (pad "" np_thru_hole circle (at 0 0) (size 2.7 2.7) (drill 2.7) (layers "*.Cu" "*.Mask"))
  )
)
"""

# Asymmetric mounting holes: grounded Pad_Via with small stitching vias, custom MH ref, rotated offset pad,
# and a non-mounting through-hole connector that must not be treated as a mounting hole.
ASYM_GROUNDED_PCB = """(kicad_pcb (version 20240108)
  (general (thickness 1.6))
  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
  (gr_rect (start 100 50) (end 142 76) (layer "Edge.Cuts"))
  (footprint "MountingHole:MountingHole_3.2mm_M3_Pad_Via" (layer "F.Cu") (at 104 54)
    (property "Reference" "H1")
    (pad "1" thru_hole circle (at 0 0) (size 6.0 6.0) (drill 3.2) (layers "*.Cu" "*.Mask") (net 1 "GND"))
    (pad "1" thru_hole circle (at 2.4 0) (size 0.8 0.8) (drill 0.4) (layers "*.Cu" "*.Mask") (net 1 "GND"))
    (pad "1" thru_hole circle (at -2.4 0) (size 0.8 0.8) (drill 0.4) (layers "*.Cu" "*.Mask") (net 1 "GND"))
  )
  (footprint "Mechanical:M3_GND_Boss" (layer "F.Cu") (at 135 70)
    (property "Reference" "MH2")
    (pad "1" thru_hole circle (at 0 0) (size 5.6 5.6) (drill 3.2) (layers "*.Cu" "*.Mask") (net 1 "GND"))
  )
  (footprint "MountingHole:Offset_Test" (layer "F.Cu") (at 120 60 90)
    (pad "" np_thru_hole circle (at 5 0) (size 2.7 2.7) (drill 2.7) (layers "*.Cu" "*.Mask"))
  )
  (footprint "Connector_BarrelJack:BarrelJack_THT" (layer "F.Cu") (at 110 65)
    (property "Reference" "J1")
    (pad "1" thru_hole circle (at 0 0) (size 3.2 3.2) (drill 2.2) (layers "*.Cu" "*.Mask") (net 2 "+5V"))
  )
)
"""

BAD_DFM_PCB = """(kicad_pcb (version 20240108)
  (general (thickness 1.6))
  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
  (gr_line (start 0 0) (end 40 0) (layer "Edge.Cuts"))
  (segment (start 5 5) (end 10 5) (width 0.08) (layer "F.Cu") (net 1))
  (via (at 8 8) (size 0.40) (drill 0.20) (layers "F.Cu" "B.Cu") (net 1))
)
"""

GOOD_RTL = """module tt_um_emg_dsp (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
    reg [7:0] acc;
    integer i;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            acc <= 8'd0;
        end else if (ena) begin
            for (i = 0; i < 4; i = i + 1) begin
                acc <= acc + ui_in;
            end
        end
    end
    assign uo_out = acc;
    assign uio_out = 8'd0;
    assign uio_oe = 8'd0;
endmodule
"""

BAD_RTL = """module tt_um_bad (input wire clk, input wire [7:0] ui_in, output reg [7:0] uo_out);
    reg [7:0] stage1;
    always @(posedge clk) begin
        stage1 <= ui_in;
        if (stage1 != 8'd0) begin
            uo_out = stage1;
        end
    end
endmodule
"""


def make_project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "emg_band.kicad_pcb").write_text(GOOD_PCB)
    (root / "emg_band.kicad_sch").write_text("(kicad_sch)\n")
    (root / "emg_band.fab.json").write_text(json.dumps({
        "kind": "pcb",
        "name": "EMG Wristband Main",
        "source": "emg_band.kicad_pcb",
        "qty": 5,
        "options": {"layers": 4, "thickness_mm": 1.6, "finish": "enig", "copper_oz": 1},
        "features": {"width_mm": 42.0, "height_mm": 26.0, "min_drill_mm": 0.30},
    }))
    (root / "rtl").mkdir()
    (root / "rtl" / "tt_um_emg_dsp.v").write_text(GOOD_RTL)
    (root / "firmware").mkdir()
    (root / "firmware" / "Cargo.toml").write_text('[package]\nname = "emg-fw"\nversion = "0.1.0"\n')
    return root


def test_inspect_reads_pcb_fab_rtl_and_firmware(run):
    proj = make_project(run.work / "emg-band")
    code, out = run("inspect", str(proj))
    assert code == 0 and out["ok"] is True, out
    board = out["boards"][0]
    assert board["width_mm"] == 42.0 and board["height_mm"] == 26.0 and board["copper_layers"] == 4
    assert board["edge_cuts_closed"] is True and board["dfm_ok"] is True
    assert len(board["mounting_holes"]) == 4
    # KiCad (103, 53) is 3 mm below top (y=50) -> CAD +Y-up y_mm = 76 - 53 = 23.0
    assert board["mounting_holes"][0] == {
        "footprint": "MountingHole:MountingHole_2.7mm_M2.5",
        "x_mm": 3.0,
        "y_mm": 23.0,
        "drill_mm": 2.7,
        "plated": False,
    }
    assert out["fab_checks"][0]["ok"] is True
    assert out["silicon"]["present"] is True and out["silicon"]["tiny_tapeout"] is True and out["silicon"]["ok"] is True
    assert out["firmware"]["present"] is True and "firmware/Cargo.toml" in out["firmware"]["manifests"]


def test_inspect_catches_pcb_dfm_and_multistatement_rtl_faults(run):
    proj = run.work / "bad-proj"
    proj.mkdir()
    (proj / "bad.kicad_pcb").write_text(BAD_DFM_PCB)
    (proj / "tt_um_bad.v").write_text(BAD_RTL)
    code, out = run("inspect", str(proj))
    assert code == 0 and out["ok"] is False
    fixes = "\n".join(out["fixes"])
    assert "Edge.Cuts" in fixes
    assert "0.127" in fixes
    assert "0.3" in fixes
    assert "annular ring" in fixes
    assert "Tiny Tapeout" in fixes
    assert "blocking assignment" in fixes


def test_inspect_catches_blocking_assignment_in_unbraced_clocked_if_else_and_case(run):
    for name, src in [
        (
            "unbraced_if_else.sv",
            "module m(input logic clk, rst_n, input logic [7:0] d, output logic [7:0] q);\n"
            "  always_ff @(posedge clk or negedge rst_n)\n"
            "    if (!rst_n) q <= 8'd0;\n"
            "    else q = d;\n"
            "endmodule\n",
        ),
        (
            "unbraced_case.sv",
            "module m(input logic clk, input logic sel, input logic [7:0] a, b, output logic [7:0] q);\n"
            "  always_ff @(posedge clk)\n"
            "    unique case (sel)\n"
            "      1'b0: q <= a;\n"
            "      default: q = b;\n"
            "    endcase\n"
            "endmodule\n",
        ),
    ]:
        proj = run.work / name.replace(".", "_")
        proj.mkdir()
        (proj / name).write_text(src)
        code, out = run("inspect", str(proj))
        assert code == 0 and out["silicon"]["ok"] is False, (name, out)
        assert any("blocking assignment" in i for i in out["silicon"]["issues"]), out


def test_asymmetric_grounded_mounting_holes_and_stitching_vias(run):
    proj = run.work / "asym-proj"
    proj.mkdir()
    pcb = proj / "asym.kicad_pcb"
    pcb.write_text(ASYM_GROUNDED_PCB)

    code, out = run("inspect", str(proj))
    assert code == 0 and out["ok"] is True, out
    holes = out["boards"][0]["mounting_holes"]
    # 3 mounting holes only: 0.4 mm stitching vias and J1 connector lead excluded
    assert len(holes) == 3, holes
    # H1 at KiCad (104, 54) -> CAD x=4.0, y=76-54=22.0 (plated)
    assert holes[0] == {
        "footprint": "MountingHole:MountingHole_3.2mm_M3_Pad_Via",
        "x_mm": 4.0,
        "y_mm": 22.0,
        "drill_mm": 3.2,
        "plated": True,
    }
    # MH2 at KiCad (135, 70) -> CAD x=35.0, y=76-70=6.0 (plated)
    assert holes[1] == {
        "footprint": "Mechanical:M3_GND_Boss",
        "x_mm": 35.0,
        "y_mm": 6.0,
        "drill_mm": 3.2,
        "plated": True,
    }
    # Rotated +90 deg CCW from (120, 60) with pad (5, 0) -> KiCad (120, 55) -> CAD x=20.0, y=76-55=21.0
    assert holes[2]["x_mm"] == pytest.approx(20.0, abs=0.01)
    assert holes[2]["y_mm"] == pytest.approx(21.0, abs=0.01)

    code, enc = run("enclosure", str(pcb), "--clearance", "0.5", "--wall", "2.4", "--height", "14", "--out", "asym/design.json")
    assert code == 0 and enc["ok"] is True, enc
    assert enc["bosses"][0]["x_mm"] == pytest.approx(2.4 + 0.5 + 4.0, abs=0.01)
    assert enc["bosses"][0]["y_mm"] == pytest.approx(2.4 + 0.5 + 22.0, abs=0.01)
    assert enc["bosses"][1]["x_mm"] == pytest.approx(2.4 + 0.5 + 35.0, abs=0.01)
    assert enc["bosses"][1]["y_mm"] == pytest.approx(2.4 + 0.5 + 6.0, abs=0.01)


def test_fab_check_catches_stale_features_bad_options_booleans_and_path_escape(run):
    proj = make_project(run.work / "fab-proj")
    code, out = run("fab-check", str(proj))
    assert code == 0 and out["ok"] is True

    stale = proj / "stale.fab.json"
    stale.write_text(json.dumps({
        "kind": "pcb",
        "name": "Stale",
        "source": "emg_band.kicad_pcb",
        "qty": True,
        "options": {"layers": True, "finish": "gold_spray"},
        "features": {"width_mm": 50.0, "height_mm": 26.0, "min_drill_mm": 0.45},
    }))
    code, out = run("fab-check", str(stale))
    assert code == 1 and out["ok"] is False
    text = "\n".join(out["issues"])
    assert "qty must be a positive integer" in text
    assert "layers=True" in text and "finish='gold_spray'" in text
    assert "stale features.width_mm" in text and "stale features.min_drill_mm" in text

    escape = proj / "escape.fab.json"
    escape.write_text(json.dumps({"kind": "pcb", "name": "Esc", "source": "../secret.kicad_pcb", "qty": 1}))
    code, out = run("fab-check", str(escape))
    assert code == 1 and out["ok"] is False and "escapes" in "\n".join(out["issues"])


def test_enclosure_generates_single_body_solidcraft_design_and_blocks_symlinks(run, tmp_path):
    proj = make_project(run.work / "enc-proj")
    code, out = run("enclosure", str(proj), "--clearance", "0.5", "--wall", "2.4", "--height", "14", "--out", "solid-job/design.json")
    assert code == 0 and out["ok"] is True, out
    # 42 + 2*(0.5 + 2.4) = 47.8 mm; 26 + 2*(0.5 + 2.4) = 31.8 mm
    assert out["outer_mm"] == [47.8, 31.8, 14.0]
    assert out["inner_mm"] == [43.0, 27.0, 11.6]
    assert out["boss_count"] == 4
    # First hole at KiCad (103, 53) -> CAD (3.0, 23.0) -> enclosure (5.9, 25.9)
    assert out["bosses"][0]["x_mm"] == pytest.approx(5.9, abs=0.01)
    assert out["bosses"][0]["y_mm"] == pytest.approx(25.9, abs=0.01)

    design = json.loads((run.work / "solid-job" / "design.json").read_text())
    parsed = solid_build.parse_design(design)
    assert len(parsed["sources"]) >= 3 and "emg_band.kicad_pcb" in parsed["sources"][0]
    cmds = [c["command"] for c in parsed["commands"]]
    assert cmds[0] == "solid.box" and cmds[1] == "solid.shell"
    assert "solid.extrude" not in cmds
    assert "solid.combine" in cmds
    combine = next(c for c in parsed["commands"] if c["command"] == "solid.combine")
    assert combine["params"] == {
        "target": "Enclosure",
        "tools": ["Boss_1", "Boss_2", "Boss_3", "Boss_4"],
        "operation": "join",
    }
    cuts = [c for c in parsed["commands"] if c["command"] == "solid.cylinder" and c["params"].get("operation") == "cut"]
    assert len(cuts) == 4 and all(c["params"]["targets"] == ["Enclosure"] for c in cuts)

    # Path traversal refused (exit 2)
    code, bad = run("enclosure", str(proj), "--out", "../escape.json")
    assert code == 2 and bad["ok"] is False and ".." in bad["error"]
    assert not (run.work.parent / "escape.json").exists()

    # Leaf symlink escape refused (exit 2)
    outside = tmp_path / "outside"
    outside.mkdir()
    victim = outside / "victim.json"
    victim.write_text("KEEP\n")
    (run.work / "leaf-link.json").symlink_to(victim)
    code, bad = run("enclosure", str(proj), "--out", "leaf-link.json")
    assert code == 2 and bad["ok"] is False and "symlink" in bad["error"]
    assert victim.read_text() == "KEEP\n"

    # Directory symlink escape refused (exit 2)
    (run.work / "dir-link").symlink_to(outside)
    code, bad = run("enclosure", str(proj), "--out", "dir-link/sub/design.json")
    assert code == 2 and bad["ok"] is False and "symlink" in bad["error"]
    assert not (outside / "sub").exists()
