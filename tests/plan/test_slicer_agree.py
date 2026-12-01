"""Slice 2: does the risk report agree with PrusaSlicer about where supports go? Cases 1 to 9 of the spec run
everywhere; the corpus test (10 to 12) runs PrusaSlicer, which CI's slicer job installs, and compares the score
with slicer_agreement.json. Without a slicer it skips, unless GANTREL_REQUIRE_SLICER=1."""

import functools
import json
import os
import time
from pathlib import Path

import pytest

import corpus
import shapes
from gantrel_printer import materials, slicing
from gantrel_printer.errors import ConfigError
from gantrel_printer.plan import agree, mesh as pmesh, risk

GENERIC = slicing.PRINTERS["generic-marlin-220"]
FLOOR = Path(__file__).with_name("slicer_agreement.json")


def _args(**kw):
    s = slicing.settings(GENERIC, slicing.material("PLA")) | kw
    return slicing.prusa_args(s, GENERIC)


def test_01_default_support_args_are_unchanged():
    a = _args()
    i = a.index("--support-material")
    assert a[i:i + 4] == ["--support-material", "--support-material-auto", "--support-material-threshold", "50"]
    assert "--no-support-material" not in a


def test_02_support_off():
    a = _args(support="off")
    assert "--no-support-material" in a
    assert not {"--support-material", "--support-material-auto", "--support-material-threshold"} & set(a)


def test_03_support_threshold():
    a = _args(support_threshold_deg=45.0)
    assert a[a.index("--support-material-threshold") + 1] == "45"
    for bad in ({"support_threshold_deg": 0}, {"support_threshold_deg": 90}, {"support_threshold_deg": "45"},
                {"support": "auto"}):
        with pytest.raises(ConfigError):
            _args(**bad)
    orca = next(p for p in slicing.PRINTERS.values() if p.orca_machine and not p.resin)
    s = slicing.settings(orca, slicing.material("PLA")) | {"support": "off", "support_threshold_deg": 40}
    _, process, _ = slicing.orca_overrides(s, orca)
    assert process["enable_support"] == "0" and process["support_threshold_angle"] == "40"


ABSOLUTE = """M82
G92 E0
;LAYER_CHANGE
;TYPE:Perimeter
G1 X10 Y0 E2.5
G1 X10 Y10 E5 ; a comment E99
G1 E4.2 F2100
G1 X0 Y0
G1 E5
G1 X0 Y10 E6
G1 E5.2
G1 X0 Y20 E6.5
;LAYER_CHANGE
;TYPE:Support material
G92 E0
G1 X5 Y5 E1.5
;TYPE:Support material interface
G1 X6 Y5 E2
"""

RELATIVE = """M83
;LAYER_CHANGE
;TYPE:Perimeter
G1 X10 Y0 E2.5
G1 X10 Y10 E2.5
G1 E-0.8 F2100
G1 X0 Y0
G1 E0.8
G1 X0 Y10 E1
G1 E-0.8
G1 X0 Y20 E1.3
;LAYER_CHANGE
;TYPE:Support material
G1 X5 Y5 E1.5
;TYPE:Support material interface
G1 X6 Y5 E0.5
"""


@pytest.mark.parametrize("text", [ABSOLUTE, RELATIVE], ids=["absolute", "relative"])
def test_04_05_gcode_features(tmp_path, text):
    g = tmp_path / "part.gcode"
    g.write_text(text)
    f = slicing.gcode_features(g)
    assert f["extrusion_mm"] == pytest.approx({"Perimeter": 6.5, "Support material": 1.5,
                                               "Support material interface": 0.5})
    assert f["support_mm"] == pytest.approx(2.0) and f["layers"] == 2


def test_06_binary_gcode_is_refused(tmp_path):
    g = tmp_path / "part.bgcode"
    g.write_bytes(b"GCDE")
    with pytest.raises(ConfigError, match="not a text G-code"):
        slicing.gcode_features(g)


def floating_pair():
    return shapes.boxes((0, 20, 0, 20, 0, 20), (30, 40, 0, 10, 15, 25), name="floating")


def test_07_predict():
    assert agree.predict(shapes.cube(), GENERIC) == []
    assert agree.predict(shapes.mushroom(), GENERIC) == ["overhang"]
    assert "floating_body" in agree.predict(floating_pair(), GENERIC)


def test_08_table():
    rows = [{"model": "a", "predicted": ["overhang"], "support_mm": 40.0},
            {"model": "b", "predicted": ["overhang", "islands"], "support_mm": 0.5},
            {"model": "c", "predicted": [], "support_mm": 0.0},
            {"model": "d", "predicted": [], "support_mm": 12.0}]
    rows.append({"model": "e", "predicted": ["islands"], "support_mm": 9.0})
    assert agree.table(rows) == {"floating_body": {"agree": 0, "total": 0}, "islands": {"agree": 1, "total": 1},
                                 "overhang": {"agree": 1, "total": 1}, "several": {"agree": 0, "total": 1},
                                 "none": {"agree": 1, "total": 2}, "all": {"agree": 3, "total": 5}}


def test_09_ratchet():
    floor = {"overhang": {"agree": 3, "total": 4}, "none": {"agree": 2, "total": 2}}
    assert agree.ratchet(floor, floor) == []
    lower = floor | {"overhang": {"agree": 2, "total": 4}}
    higher = floor | {"overhang": {"agree": 4, "total": 4}}
    grown = floor | {"overhang": {"agree": 3, "total": 5}}
    assert "dropped" in agree.ratchet(lower, floor)[0]
    assert "raise the floor to 4 of 4" in agree.ratchet(higher, floor)[0]
    assert "corpus changed" in agree.ratchet(grown, floor)[0]
    assert "missing from the table" in agree.ratchet({"overhang": floor["overhang"]}, floor)[0]
    assert "missing from the floor" in agree.ratchet(floor | {"several": {"agree": 0, "total": 0}}, floor)[0]


CORPUS = {
    "cube": shapes.cube, "l-bracket": shapes.l_bracket, "mushroom": shapes.mushroom,
    "arch-30": lambda: shapes.arch(30), "arch-60": lambda: shapes.arch(60), "pin": shapes.pin,
    "cylinder": shapes.cylinder, "sphere": shapes.sphere, "chamfer-30": lambda: shapes.chamfer(30),
    "chamfer-52": lambda: shapes.chamfer(52), "chamfer-70": lambda: shapes.chamfer(70),
    "pyramid-arm": shapes.pyramid_arm, "ridge-arm": shapes.ridge_arm, "hollow-cube": shapes.hollow_cube,
    "floating": floating_pair, "terrain": shapes.terrain,
}


def _prusaslicer(floor: dict) -> list[str]:
    """The argv prefix for the PrusaSlicer version the floor was measured with; skip (or fail in CI) without it."""
    found = slicing.find_slicers().get("prusaslicer")
    version = slicing.run_slicer(found + ["--help"], 60)[1].splitlines()[:1] if found else []
    if not version or floor["version"] not in version[0]:
        why = f"PrusaSlicer {floor['version']} is not installed (found {version or 'none'})"
        if os.environ.get("GANTREL_REQUIRE_SLICER") == "1":
            pytest.fail(f"GANTREL_REQUIRE_SLICER=1 but {why}")
        pytest.skip(why)
    return found


@functools.cache
def _built() -> dict:
    """Built once, after the version gate, so a machine without the slicer skips before any slicer config is read."""
    return slicing.settings(GENERIC, slicing.material("PLA")) | {
        "support": "on", "support_threshold_deg": 90 - materials.get("PLA").max_overhang_deg}


def _settings() -> dict:
    """A fresh copy per part, so a change made for one part cannot reach the next."""
    return dict(_built())


EMPTY = "The print is empty"   # PrusaSlicer's refusal when no wall is wide enough to extrude


def _row(found: list[str], tmp_path: Path, name: str, mesh, allow_empty: bool = False, timeout: float = 300) -> dict:
    """Slice one part with supports on at risk's angle and pair the slicer's support with risk's prediction.
    With allow_empty, a part the slicer refuses as empty comes back with refused set instead of failing."""
    stl = pmesh.write_stl(tmp_path / f"{name}.stl", mesh)
    out = tmp_path / f"{name}.gcode"
    argv = found + ["--export-gcode"] + slicing.prusa_args(_settings(), GENERIC) + ["--output", str(out), str(stl)]
    code, stdout, stderr = slicing.run_slicer(argv, timeout)
    warn = [ln for ln in (stdout + stderr).splitlines() if "warn" in ln.lower()]
    said = f"{name}: PrusaSlicer warned; slicer_agreement.json says it does not: {warn[:3]}"
    if code != 0 and allow_empty and EMPTY in stdout + stderr:
        assert not warn, said
        print(json.dumps({"model": name, "refused": EMPTY}))
        return {"model": name, "refused": True}
    assert code == 0, f"{name}: PrusaSlicer exit {code}: {(stderr or stdout)[-600:]}"
    assert not warn, said
    row = {"model": name, "predicted": agree.predict(mesh, GENERIC),
           "support_mm": round(slicing.gcode_features(out)["support_mm"], 1)}
    print(json.dumps(row))
    out.unlink()
    return row


def test_10_12_corpus_agrees_with_prusaslicer(tmp_path):
    floor = json.loads(FLOOR.read_text())
    found = _prusaslicer(floor)
    got = agree.table([_row(found, tmp_path, name, build()) for name, build in CORPUS.items()])
    print(json.dumps(got, indent=2))
    problems = agree.ratchet(got, floor["rows"])
    assert not problems, "\n".join(problems)


GENERATED_PER_FAMILY = 16
PART_TIMEOUT_S, DEADLINE_S = 60, 900   # the whole test took 82 s on the CI runner


def test_13_generated_corpus_agrees_with_prusaslicer(tmp_path):
    """Slice 3b: the generated corpus (corpus.py), 16 parts a family. toobig is left out: it does not fit the
    bed, so the slicer refuses it. Walls risk fails as too thin are scored against the slicer refusing the part
    as an empty print (thin_wall_empty). Each disagreement is printed with its family and name."""
    floor = json.loads(FLOOR.read_text())
    found = _prusaslicer(floor)
    t0 = time.perf_counter()
    done = []
    for c in corpus.generate(0, GENERATED_PER_FAMILY):
        if c.family == "toobig":
            continue
        m = c.build()   # once: the slicer and risk judge the same mesh
        done.append((c, m, _row(found, tmp_path, c.name, m, allow_empty=c.family == "thin", timeout=PART_TIMEOUT_S)))
        assert time.perf_counter() - t0 < DEADLINE_S, f"the generated corpus ran past {DEADLINE_S}s"
    # A wall risk fails as too thin to extrude is one the slicer should refuse as an empty print, and the
    # reverse. Scored on the thin family, the only one whose walls are that thin; a warn (thinner than one line)
    # is a wall risk expects to slice, so only fail counts as a prediction of refusal.
    empty, support = {"agree": 0, "total": 0}, []
    for c, m, r in done:
        if c.family == "thin":
            rules = risk.report(m, GENERIC, "PLA", supports="off", orient_mode="asis")["rules"]
            st = next((x["status"] for x in rules if x["rule"] == "thin_wall"), None)
            assert st is not None, f"{c.name}: risk reported no thin_wall rule"
            ok = (st == "fail") == bool(r.get("refused"))
            empty["total"] += 1
            empty["agree"] += ok
            if not ok:
                print("disagrees:", c.family, c.name, "thin_wall", st, "refused" if r.get("refused") else "sliced")
        if not r.get("refused"):
            support.append(r)
            if not agree.agrees(r):
                print("disagrees:", c.family, c.name, r["predicted"], r["support_mm"])
    got = agree.table(support) | {"thin_wall_empty": empty}
    print(json.dumps(got, indent=2))
    problems = agree.ratchet(got, floor["generated"])
    assert not problems, "\n".join(problems)
