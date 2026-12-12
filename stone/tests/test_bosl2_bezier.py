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


def test_coarse_sheet_has_no_crossing_faces(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        function side(a,b,c,d)=cross(b-a,c-a)*(d-a);
        function crosses(a,b,p,q,r)=
            let(s=[side(a,b,p,q),side(a,b,q,r),side(a,b,r,p)])
            side(p,q,r,a)*side(p,q,r,b)<0 && (min(s)>0 || max(s)<0);
        p=[[[0,0,0],[0,1,0]],[[1,0,0],[1,1,1]]];
        for(style=["default","alt","min_edge","flip1"]) {
            s=bezier_sheet(p,[-.1,0],1,style=style);
            v=s[0];
            for(f=s[1],g=s[1],j=[0:2]) {
                a=g[j]; b=g[(j+1)%3];
                if (!in_list(a,f) && !in_list(b,f))
                    assert(!crosses(v[a],v[b],v[f[0]],v[f[1]],v[f[2]]),[style,f,a,b]);
            }
            assert(s==bezier_sheet(p,[0,-.1],1,style=style));
        }
    """)
    assert result.returncode == 0, result.stderr


def test_folded_curve_closest_point(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        p=[[16,0],[-20,0],[25,0]];
        u=bezier_closest_point(p,[.25,0]);
        assert(abs((9*u-4)^2-.25)<=.01,u);
    """)
    assert result.returncode == 0, result.stderr


def test_exact_curve_endpoints(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        p=[[.9,0],[.1,0]];
        assert(bezier_curve(p,1)==p);
        q=bezier_curve(p,1,endpoint=false);
        assert(len(q)==2 && q[0]==p[0] && approx(q[1],[.5,0]));
    """)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("fn", ["bezier_length", "bezpath_length"])
@pytest.mark.parametrize("tolerance", ["0", "-1", "INF"])
def test_invalid_deflection(tmp_path, openscad, fn, tolerance):
    result, _ = render(tmp_path, openscad,
                       f"echo({fn}([[0,0],[1,0],[2,0],[3,0]],max_deflect={tolerance}));")
    assert result.returncode != 0 and "max_deflect must be" in result.stderr


@pytest.mark.parametrize("path", [False, True])
@pytest.mark.parametrize("cubic,root", [
    ("[[-20,-1],[340,7],[-5060,15],[52900,23]]", "1/24"),
    ("[[1,0],[329,0],[-4655,0],[49049,0]]", "1/8"),
])
def test_unsampled_minimum(tmp_path, openscad, cubic, root, path):
    result, _ = render(tmp_path, openscad, f"p={cubic}; zero={root}; path={str(path).lower()};" + """
        // Evaluate the cubic in Bernstein form independently of the search.
        function at(t)=(1-t)^3*p[0]+3*(1-t)^2*t*p[1]+3*(1-t)*t^2*p[2]+t^3*p[3];
        assert(norm(at(zero))<1e-10);
        a=path ? bezpath_closest_point([p[0],p[0],p[0],each p],[0,0])
               : [1,bezier_closest_point(p,[0,0])];
        assert(a[0]==1 && norm(at(a[1]))<=.01,[a,at(a[1])]);
    """)
    assert result.returncode == 0, result.stderr


def test_restricted_closest_point(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        // x=(9*u-4)^2 intersects x=.25 twice. Only u=.5 is in this section.
        p=[[16,0],[-20,0],[25,0]];
        for(interval=[[.45,.8],[.8,.45]]) {
            u=bezier_closest_point(p,[.25,0],1e-6,interval[0],interval[1]);
            assert(.45<=u && u<=.8 && abs((9*u-4)^2-.25)<=1e-6,u);
        }
        assert(bezier_closest_point(p,[0,0],.01,.6,.6)==.6);
    """)
    assert result.returncode == 0, result.stderr
