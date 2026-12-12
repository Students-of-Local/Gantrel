"""The parameter list returned by corner interpolation must recover each sample."""
from pathlib import Path

import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("case", [
    """
    for (p=[[[0,0],[1,0],[2,0],[2,1]], [[0,0],[1,0],[2,0],[2,1],[2,2]]]) {
        s=nurbs_interp(p,2,method="foley",corners=[2]);
        assert(approx(nurbs_curve(s,u=s[6]),p),s);
    }
    """,
    """
    p=[[0,0],[1,0],[3,0],[3,8],[3,10]];
    s=nurbs_interp(p,2,method="dynamic",corners=[2]);
    assert(approx(nurbs_curve(s,u=s[6]),p),s);
    """,
    """
    p=[[0,0],[1,0],[2,0],[2,1],[3,2],[5,2],[6,2]];
    s=nurbs_interp(p,3,method="foley",corners=[3],extra_pts=1);
    assert(approx(nurbs_curve(s,u=s[6]),p),s);
    """,
    """
    p=[[0,0],[1,0],[2,0],[2,1],[2,3],[0,2]];
    s=nurbs_interp(p,2,method="fang",closed=true,corners=[1,4]);
    assert(approx(nurbs_curve(s,u=s[6]),p),s);
    """,
])
def test_corner_parameter_round_trip(tmp_path, openscad, case):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2/nurbs.scad"
    result, _ = render(tmp_path, openscad, f"include <{library}>\n" + case)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
