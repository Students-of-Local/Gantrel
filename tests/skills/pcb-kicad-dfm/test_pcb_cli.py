"""The checker must reach its own decision even if a caller supplies a verdict."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

from gantrel_printer.plan import pcb_verify

CHECKER = Path(pcb_verify.__file__)
GEOMETRY = "fab trace_mm=0.127 space_mm=0.13 via_drill_mm=0.4 via_pad_mm=0.7 copper_to_edge_mm=0.3"
FAB = GEOMETRY + " profile=standard"
SHOP = " min_trace_mm=0.2 min_space_mm=0.15 min_drill_mm=0.3 min_annular_ring_mm=0.15 min_edge_mm=0.3"
LDO = "ldo vin_v=5 vout_v=3.3 iout_a=0.5 ta_c=25 rth_ja_c_per_w=50 tj_max_c=67.5"


def run(cmd, expected_code, verdict):
    proc = subprocess.run([sys.executable, str(CHECKER), *cmd.split()], text=True, capture_output=True)
    assert proc.returncode == expected_code, proc
    answer = json.loads(proc.stdout)
    assert answer["verdict"] == verdict
    return answer


def test_geometry_at_the_limit_and_below():
    assert run(FAB, 0, "PASS")["annular_ring_mm"] == 0.15
    for dim, smaller in [("0.127", "0.1269999"), ("0.7", "0.6999999")]:
        failed = run(FAB.replace(dim, smaller), 1, "FAIL")
        assert len(failed["errors"]) == 1
    assert "trace width" in run(GEOMETRY + SHOP, 1, "FAIL")["errors"][0]


def test_thermal_boundary_and_calculations():
    assert run(LDO, 0, "PASS")["tj_c"] == 67.5
    assert run(LDO.replace("67.5", "67.4999999"), 1, "FAIL")["errors"]
    assert run("rc r_ohm=1000 c_farad=100e-9", 0, "CALCULATED")["fc_hz"] == pytest.approx(1591.54943)
    trace = "trace current_a=2 temp_rise_c=10 copper_oz=1 external="
    inner = run(trace + "false", 0, "CALCULATED")
    outer = run(trace + "true", 0, "CALCULATED")
    assert inner["width_mm"] / outer["width_mm"] == pytest.approx(2.6, rel=0.01)


@pytest.mark.parametrize("command", [
    "", "pcb", "fab", FAB + " verdict=PASS", FAB + " trace_mm=0.8",
    FAB.replace("0.127", "0.1269999999999999999"),
    FAB.replace("0.13", "nan"), FAB.replace("0.7", "inf"), FAB + " min_trace_mm=-1",
    FAB.replace("0.13", "5mil"), FAB.replace("0.13", "true"), LDO.replace("0.5", "-1"),
    LDO.rsplit(" ", 1)[0], "rc r_ohm=1e-300 c_farad=1e-300", "rc r_ohm=1e300 c_farad=1e300",
    "trace current_a=2 temp_rise_c=10 copper_oz=1 external=maybe",
])
def test_ambiguous_or_invalid_inputs_never_pass(command):
    answer = run(command, 2, "INCOMPLETE")
    assert answer["errors"] and "Traceback" not in str(answer)


def test_python_api_cannot_pass_non_finite_or_negative_inputs():
    with pytest.raises(ValueError):
        pcb_verify.check_pcb_fab_dfm(trace_mm=float("nan"), space_mm=.2, via_drill_mm=.3,
                                     via_pad_mm=.6, copper_to_edge_mm=.4)
    with pytest.raises(ValueError):
        pcb_verify.check_ldo_thermal(vin_v=5, vout_v=3, iout_a=-2, ta_c=20, rth_ja_c_per_w=10)


def test_shop_limits_are_complete_or_explicitly_standard():
    assert "profile=standard" in str(run(GEOMETRY, 2, "INCOMPLETE")["errors"])
    errors = str(run(GEOMETRY + " min_trace_mm=0.127", 2, "INCOMPLETE")["errors"])
    for name in ("min_space_mm", "min_drill_mm", "min_annular_ring_mm", "min_edge_mm"):
        assert name in errors
    for cmd in (FAB + SHOP, FAB + " profile=standard", GEOMETRY + " profile=custom"):
        run(cmd, 2, "INCOMPLETE")
    assert run(FAB, 0, "PASS")["inputs"]["min_space_mm"] == 0.127
    shop = run(GEOMETRY + SHOP, 1, "FAIL")
    assert len(shop["errors"]) == 2
    assert shop["inputs"]["min_space_mm"] == 0.15 and shop["inputs"]["space_mm"] == 0.13


def test_zero_clearances_report_both_violations():
    failures = run(FAB.replace("0.13 ", "0 ").replace("edge_mm=0.3", "edge_mm=0"), 1, "FAIL")
    assert len(failures["errors"]) == 2
    assert "trace spacing" in failures["errors"][0] and "copper-to-edge" in failures["errors"][1]


def test_incomplete_diagnostics_and_trace_direction():
    for command, name in ((FAB.replace(" space_mm=0.13", ""), "space_mm"),
                          (LDO.split(" tj_max")[0], "tj_max_c"),
                          ("trace current_a=2 temp_rise_c=10 copper_oz=1", "external")):
        assert name in str(run(command, 2, "INCOMPLETE")["errors"])
    trace = run("trace current_a=2 temp_rise_c=10 copper_oz=1 external=false", 0, "CALCULATED")
    assert trace["inputs"]["external"] is False


def test_callers_decimal_precision_cannot_round_a_failure_to_a_pass():
    from decimal import localcontext

    with localcontext() as context:
        context.prec = 3
        assert pcb_verify.evaluate(FAB.replace("0.7 ", "0.6999 ").split())["verdict"] == "FAIL"
        assert pcb_verify.evaluate(LDO.replace("0.5 ", "0.5001 ").split())["verdict"] == "FAIL"


def test_thermal_excess_smaller_than_a_float_step_is_visible():
    command = "ldo vin_v=5 vout_v=4 iout_a=0.5000000000000001 ta_c=25 rth_ja_c_per_w=1 tj_max_c=25.5"
    failure = run(command, 1, "FAIL")
    assert "25.5000000000000001 C" in failure["errors"][0]
    error = run(GEOMETRY + SHOP.replace("min_trace_mm=0.2", "min_trace_mm=-1"), 2, "INCOMPLETE")
    assert "min_trace_mm must be positive" in error["errors"][0]
