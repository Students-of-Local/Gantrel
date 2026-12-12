"""Check topology and constraints after rotating a closed surface to a crease."""
from pathlib import Path
import subprocess

import pytest


def evaluate(tmp_path, openscad, axis, case):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2"
    src, out = tmp_path / "seam.scad", tmp_path / "seam.csg"
    src.write_text(f"include <{lib}/std.scad>\ninclude <{lib}/nurbs.scad>\naxis={axis};" + """
        tube=[for(z=[0:3]) [for(a=[0:90:270]) [cos(a),sin(a),z]]];
        p=axis==0 ? transpose(tube) : tube;
        rw=axis==0; cw=!rw;
        re=rw?1:undef; ce=cw?1:undef;
    """ + case)
    run = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                         capture_output=True, text=True, timeout=30)
    assert run.returncode == 0 and "ERROR:" not in run.stderr, run.stderr
    return out.read_text()


@pytest.mark.parametrize("axis", [0, 1])
def test_crease_caps(tmp_path, openscad, axis):
    tree = evaluate(tmp_path, openscad, axis, """
        for(d=[1:3]) {
            s=nurbs_interp_surface(p,d,row_wrap=rw,col_wrap=cw,row_edges=re,col_edges=ce);
            assert(s[0][axis]=="closed");
            assert(approx(nurbs_patch_points(s,u=s[6][0],v=s[6][1]),p));
            for(ends=[[true,false],[false,true],[true,true]]) {
                v=nurbs_vnf(s,splinesteps=3,cap1=ends[0],cap2=ends[1]);
                faces=[for(f=v[1]) if(len(f)>3) v[0][f[0]].z];
                assert(approx(sort(faces),[if(ends[0]) 0, if(ends[1]) 3]),faces);
            }
        }
        nurbs_interp_surface(p,2,splinesteps=3,row_wrap=rw,col_wrap=cw,
                             row_edges=re,col_edges=ce,caps=true);
    """)
    assert "polyhedron(" in tree


@pytest.mark.parametrize("axis", [0, 1])
@pytest.mark.parametrize("flat", [False, True])
def test_crease_tangents(tmp_path, openscad, axis, flat):
    evaluate(tmp_path, openscad, axis, f"flat={str(flat).lower()};" + """
        scales=[1,2,3,4];
        dv=[for(i=scales) [0,0,i]];
        s=nurbs_interp_surface(p,2,row_wrap=rw,col_wrap=cw,row_edges=re,col_edges=ce,
              first_row_deriv=!flat && cw?dv:undef, first_col_deriv=!flat && rw?dv:undef,
              last_row_deriv=!flat && cw?dv:undef, last_col_deriv=!flat && rw?dv:undef,
              flat_end1=flat?scales:undef, flat_end2=flat?1:undef);
        for(i=[0:3]) {
            t=s[6][axis][i];
            pt=function(x) nurbs_patch_points(s,u=rw?t:x,v=cw?t:x);
            dx=(pt(1e-6)-pt(0))/1e-6;
            assert(approx(norm(dx),3*scales[i],.001),dx);
            assert(abs(dx.z-(flat?0:3*scales[i]))<.001,dx);
            end=(pt(1)-pt(1-1e-6))/1e-6;
            assert(approx(norm(end),flat?3:3*scales[i],.001),end);
            assert(abs(end.z-(flat?0:3*scales[i]))<.001,end);
        }
        cube(1);
    """)


def test_centerpoint_forwarded(tmp_path, openscad):
    tree = evaluate(tmp_path, openscad, 1, """
        nurbs_interp_surface(tube,2,col_wrap=true,caps=true,cp=[0.2,0.1,1],anchor=CENTER);
    """)
    assert "1, 0, 0, -0.2" in tree and "0, 1, 0, -0.1" in tree
