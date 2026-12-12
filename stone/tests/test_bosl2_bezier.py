"""Check analytic curvature and indexed sheet topology before mesh export."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("dim", [2, 3, 4])
def test_nearly_parallel_derivatives(tmp_path, openscad, dim):
    result, _ = render(tmp_path, openscad, f"n={dim};" + """
        // At t=0 velocity is e0 and acceleration is 1e8*e0 + e(n-1).
        // Normal acceleration and squared speed are both one.
        p=[repeat(0,n), [.5,each repeat(0,n-1)], [50000001,each repeat(0,n-2),.5]];
        assert(approx(bezier_curvature(p,0),1));
        assert(approx(bezier_curvature(p,[0,0]),[1,1]));
        assert(approx(bezier_curvature(p*4,0),.25));
        assert(bezier_curvature([p[0],p[1]],.5)==0);
    """)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("style", ["default", "quincunx"])
def test_saddle_walls(tmp_path, openscad, style):
    result, _ = render(tmp_path, openscad, f'style="{style}";' + """
        saddle=[[[0,0,0],[0,1,0]],[[1,0,0],[1,1,1]]];
        for(d=[[0,-.1],[-.1,0]]) {
            s=bezier_sheet(saddle,d,splinesteps=[2,3],style=style);
            assert(vnf_volume(s)>0);
            assert([for(f=s[1]) if(len(f)!=3) f]==[]);
            edges=[for(f=s[1],i=[0:2]) [f[i],f[(i+1)%3]]];
            assert(len(unique(edges))==len(edges));
            assert(sort(edges)==sort([for(e=edges) reverse(e)]));
            for(f=s[1]) {
                a=s[0][f[0]]; b=s[0][f[1]]; c=s[0][f[2]];
                assert(norm(cross(b-a,c-a))>0);
            }
        }
    """)
    assert result.returncode == 0, result.stderr
