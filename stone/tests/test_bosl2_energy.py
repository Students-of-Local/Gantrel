"""Check high-degree bending-energy integration and clustered periodic knots."""
from pathlib import Path
import subprocess

import pytest


@pytest.mark.parametrize("case", [
    """
    p=[for(i=[0:7]) [i,sin(40*i)]];
    s=nurbs_interp(p,7,extra_pts=1,smooth=3);
    assert(s[1]==7 && len(s[2])>len(p) && is_matrix(s[2]) && all([for(v=flatten(s[2])) is_finite(v)]));
    assert(approx(nurbs_curve(s,u=s[6]),p,1e-7));
    """,
    """
    for(n=[6,7,10]) {
        gl=_gauss_legendre(n);
        assert(len(gl[0])==n && len(gl[1])==n && min(gl[1])>0);
        for(k=[0:2*n-1]) {
            value=sum([for(i=idx(gl[0])) gl[1][i]*(gl[0][i]^k)]);
            assert(approx(value,k%2==0 ? 2/(k+1) : 0,1e-12),[n,k,value]);
        }
    }
    """,
    """
    for(k=[[0,1e-8,3e-8,1],[0,0,0,1,1,1],[0,1,2,2,2]]) {
        n=len(k)-1;
        b=_fix_tiny_spans(k,n);
        assert(len(b)==len(k) && b[0]==0 && last(b)==last(k));
        assert(min(deltas(b))>=1e-6*last(k),b);
        assert(_fix_tiny_spans(b,n)==b);
    }
    """,
])
def test_spline_energy(tmp_path, openscad, case):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src = tmp_path / "energy.scad"
    src.write_text(f"include <{library}/std.scad>\ninclude <{library}/nurbs.scad>\n" + case + "\ncube(1);\n")
    run = subprocess.run([openscad, "--hardwarnings", "-o", tmp_path / "energy.csg", src],
                         capture_output=True, text=True, timeout=5)
    assert run.returncode == 0 and "ERROR:" not in run.stderr, run.stderr
