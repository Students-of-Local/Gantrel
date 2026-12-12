"""Check the signed mesh before an exporter can repair open or reversed faces."""
from pathlib import Path

import pytest

from test_bosl2_data import render


@pytest.mark.parametrize('shape', ['plane', 'saddle', 'row', 'column'])
def test_sheet_mesh(tmp_path, openscad, shape):
    library = Path(__file__).resolve().parents[1] / "vendor/BOSL2/nurbs.scad"
    result, _ = render(tmp_path, openscad, f'include <{library}>\nshape="{shape}";' + """
        ring=[for(a=[0:45:315]) [for(z=[-1,1]) [cos(a),sin(a),z]]];
        wrapped=shape=="row" || shape=="column";
        t=shape=="row" ? ["closed","clamped"] : shape=="column" ? ["clamped","closed"] : "clamped";
        p=wrapped ? (shape=="row" ? ring : transpose(ring))
          : [[[0,0,0],[0,1,0]],[[1,0,0],[1,1,shape=="saddle" ? 1 : 0]]];
        function sheet(d)=nurbs_sheet(d,p,1,type=t,splinesteps=wrapped?1:3,edge="sharp");
        for(d=[[0,-.1],[-.1,0]]) {
            s=sheet(d);
            assert(vnf_volume(s)>0);
            assert([for(f=s[1]) if(len(f)!=3) 1]==[]);
            edges=[for(f=s[1],j=[0:2]) [f[j],f[(j+1)%3]]];
            assert(len(unique(edges))==len(edges));
            assert(sort(edges)==sort([for(e=edges) reverse(e)]));
            for(f=s[1]) {
                a=s[0][f[0]]; b=s[0][f[1]]; c=s[0][f[2]];
                // OpenSCAD uses clockwise vertex order viewed from outside.
                n=cross(c-a,b-a);
                assert(norm(n)>0);
                if (shape=="plane") assert(n*(a-[.5,.5,.05])>0);
                if (wrapped) {
                    if (abs(n.z)>0.0001) assert(n.z*a.z>0);
                    else {
                        outer=shape=="row" ? norm([a.x,a.y])>1.01 : norm([a.x,a.y])>.99;
                        assert((n*[a.x,a.y,0]>0)==outer);
                    }
                }
            }
        }
    """)
    assert result.returncode == 0, result.stderr
