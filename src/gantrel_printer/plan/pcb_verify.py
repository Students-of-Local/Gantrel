"""Deterministic Electrical / PCB / KiCad DFM & Pre-Compliance Verifier.

Pure Python standard library + math only (zero network, zero subprocess).
Covers:
  - IPC-2221 trace current capacity & minimum trace width for external/internal 1 oz / 2 oz copper.
  - Linear regulator (LDO) power dissipation Pd = (Vin - Vout) * Iout and junction temp Tj = Ta + Pd * Rth_ja.
  - RC low-pass filter cutoff frequency fc = 1 / (2 * pi * R * C).
  - Standard 2-4 layer PCB fab DFM minimums (trace/space >= 0.127 mm / 5 mil, min drill >= 0.3 mm,
    annular ring >= 0.15 mm, copper-to-edge >= 0.3 mm).
EMC, layout, ERC and DRC still require independent evidence.
"""
from __future__ import annotations

from decimal import Context, Decimal
from fractions import Fraction
import inspect
import json
import math
import sys
from typing import Any


def _display(value: float | Fraction) -> str:
    """Print an exact terminating fraction even if the calling code changed decimal precision."""
    if not isinstance(value, Fraction):
        return str(value)
    # Every denominator here contains only factors of 2 and 5. Each factor
    # needs at most one more digit when converting to a power of ten.
    digits = len(str(abs(value.numerator))) + value.denominator.bit_length()
    return str(Context(prec=digits).divide(Decimal(value.numerator), Decimal(value.denominator)))


def _finite(**fields: float) -> None:
    for name, value in fields.items():
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number")


def _positive(**fields: float) -> None:
    _finite(**fields)
    for name, value in fields.items():
        if value <= 0:
            raise ValueError(f"{name} must be positive")


def ipc2221_min_trace_width_mm(
    current_a: float,
    temp_rise_c: float = 10.0,
    copper_oz: float = 1.0,
    external: bool = True,
) -> dict[str, Any]:
    """Compute IPC-2221 minimum trace width in mm and mils.

    IPC-2221: I = k * (dT^0.44) * (A_mil2^0.725), k=0.048 (external) or 0.024 (internal).
    Thickness per 1 oz copper = 1.378 mil (0.035 mm).
    """
    _positive(current_a=current_a, temp_rise_c=temp_rise_c, copper_oz=copper_oz)
    if type(external) is not bool:
        raise ValueError("external must be true or false")
    k = 0.048 if external else 0.024
    area_mil2 = (current_a / (k * (temp_rise_c ** 0.44))) ** (1.0 / 0.725)
    thickness_mil = 1.378 * copper_oz
    width_mil = area_mil2 / thickness_mil
    width_mm = width_mil * 0.0254
    _positive(area_mil2=area_mil2, width_mm=width_mm)
    return {
        "area_mil2": area_mil2,
        "width_mil": width_mil,
        "width_mm": width_mm,
    }


def check_ldo_thermal(
    *,
    vin_v: float,
    vout_v: float,
    iout_a: float,
    ta_c: float,
    rth_ja_c_per_w: float,
    tj_max_c: float = 125.0,
) -> dict[str, Any]:
    """Compute LDO power dissipation Pd = (Vin - Vout) * Iout and junction temperature Tj."""
    _finite(**locals())
    _positive(vin_v=vin_v, vout_v=vout_v, rth_ja_c_per_w=rth_ja_c_per_w)
    if iout_a < 0 or min(ta_c, tj_max_c) < -273.15:
        raise ValueError("check load current and absolute temperature limits")
    vin, vout, current, ambient, resistance, limit = (
        Fraction(str(n)) for n in (vin_v, vout_v, iout_a, ta_c, rth_ja_c_per_w, tj_max_c)
    )
    pd_w = (vin - vout) * current
    tj_c = ambient + pd_w * resistance
    _finite(power_w=float(pd_w), tj_c=float(tj_c))
    errors: list[str] = []
    if vin_v <= vout_v:
        errors.append("Vin must exceed Vout for linear regulation")
    if tj_c > limit:
        errors.append(f"junction temp {_display(tj_c)} C exceeds Tj_max {tj_max_c} C")
    return {
        "ok": not errors,
        "power_w": float(pd_w),
        "tj_c": float(tj_c),
        "errors": errors,
    }


def rc_cutoff_hz(r_ohm: float, c_farad: float) -> float:
    """Compute first-order RC low-pass -3 dB cutoff frequency fc = 1 / (2*pi*R*C)."""
    _positive(r_ohm=r_ohm, c_farad=c_farad)
    denominator = 2.0 * math.pi * r_ohm * c_farad
    _positive(denominator=denominator)
    cutoff = 1.0 / denominator
    _positive(fc_hz=cutoff)
    return cutoff


def check_pcb_fab_dfm(
    *,
    trace_mm: float,
    space_mm: float,
    via_drill_mm: float,
    via_pad_mm: float,
    copper_to_edge_mm: float,
    min_trace_mm: float = 0.127,
    min_space_mm: float = 0.127,
    min_drill_mm: float = 0.30,
    min_annular_ring_mm: float = 0.15,
    min_edge_mm: float = 0.30,
) -> dict[str, Any]:
    """Verify standard 2/4-layer PCB fab minimums (annular ring = (pad - drill) / 2)."""
    _finite(space_mm=space_mm, copper_to_edge_mm=copper_to_edge_mm)
    if space_mm < 0 or copper_to_edge_mm < 0:
        raise ValueError("measured spacing and edge clearance cannot be negative")
    _positive(**{key: value for key, value in locals().items()
                 if key not in ("space_mm", "copper_to_edge_mm")})
    # Exact subtraction keeps 0.7 mm pad / 0.4 mm drill exactly at a 0.15 mm ring.
    annular = (Fraction(str(via_pad_mm)) - Fraction(str(via_drill_mm))) / 2
    checks = [
        ("trace width", trace_mm, min_trace_mm),
        ("trace spacing", space_mm, min_space_mm),
        ("via drill", via_drill_mm, min_drill_mm),
        ("annular ring", annular, Fraction(str(min_annular_ring_mm))),
        ("copper-to-edge", copper_to_edge_mm, min_edge_mm),
    ]
    errors = [f"{name} {_display(actual)} mm < {_display(minimum)} mm" for name, actual, minimum in checks if actual < minimum]
    return {"ok": not errors, "annular_ring_mm": float(annular), "errors": errors}


CHECKS = {"fab": check_pcb_fab_dfm, "ldo": check_ldo_thermal,
          "rc": rc_cutoff_hz, "trace": ipc2221_min_trace_width_mm}


def evaluate(args: list[str]) -> dict:
    """Parse one named check. Only the documented fab profile supplies default limits."""
    if not args or args[0] not in CHECKS:
        raise ValueError("choose a check: " + ", ".join(CHECKS))
    mode = args[0]
    check = CHECKS[mode]
    signature = inspect.signature(check)
    parameters = signature.parameters
    fields = {}
    standard = False
    for arg in args[1:]:
        if mode == "fab" and arg == "profile=standard" and not standard:
            standard = True
            continue
        name, sep, raw = arg.partition("=")
        if not sep or name not in parameters or name in fields:
            raise ValueError(f"expected a unique named input from: {', '.join(parameters)}")
        if name == "external":
            if raw not in ("true", "false"):
                raise ValueError("external must be true or false")
            fields[name] = raw == "true"
        else:
            number = float(raw)
            if not math.isfinite(number) or Decimal(raw) != Decimal(str(number)):
                raise ValueError(f"{name} needs a finite value representable without rounding")
            fields[name] = number
    if standard and any(name.startswith("min_") for name in fields):
        raise ValueError("choose profile=standard or supply all five shop limits separately")
    missing = [name for name in parameters if name not in fields and
               not (standard and name.startswith("min_"))]
    if mode == "fab" and not standard and not any(name.startswith("min_") for name in fields):
        raise ValueError("supply profile=standard only if requested, or supply " + ", ".join(missing))
    if missing:
        raise ValueError("supply " + ", ".join(missing))
    bound = signature.bind(**fields)
    bound.apply_defaults()
    result = check(**bound.arguments)
    if mode == "rc":
        result = {"fc_hz": result}
    verdict = "CALCULATED"
    if "ok" in result:
        verdict = "PASS" if result["ok"] else "FAIL"
    return {"check": mode, "inputs": bound.arguments, "verdict": verdict, **result}


def main() -> int:
    try:
        result = evaluate(sys.argv[1:])
        print(json.dumps(result, allow_nan=False))
        return 1 if result["verdict"] == "FAIL" else 0
    except (ValueError, ArithmeticError) as exc:
        print(json.dumps({"verdict": "INCOMPLETE", "errors": [str(exc)]}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
