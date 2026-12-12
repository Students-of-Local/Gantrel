"""Check positional simplification and terminal cuts in the bundled BOSL2."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("case", [
    """
    for (length=[1,100,10000], h=[0.0005,0.001,0.05]) {
        path = [[0,0],[length/2,h],[length,0]];
        keep = h>0.001 ? [0,1,2] : [0,2];
        assert(path_merge_collinear(path,eps=0.001)==select(path,keep));
        assert(path_merge_collinear_indexed(path,eps=0.001)==keep);
    }
    """,
    """
    path = [[50,0,0.05],[100,0,0],[0,0,0],[1,2,3]];
    assert(path_merge_collinear_indexed(path,[2,0,1],eps=0.001)==[2,0,1]);
    assert(path_merge_collinear([[[0,0],[50,0.05],[100,0],[100,10],[0,10]]],
                                eps=0.001)[1]==[50,0.05]);
    """,
    """
    for (p=[[[0,0],[1,0],[0,0]], [[0,0],[2,0],[1,0]]]) {
        assert(path_merge_collinear(p)==p);
        assert(path_merge_collinear_indexed(p)==[0,1,2]);
    }
    assert(path_merge_collinear([[0,0],[1,1],[2,2]],eps=0)==[[0,0],[2,2]]);
    """,
    """
    p = [[0,0],[3,0],[3,4]];
    assert(path_cut_points(p,[0,3,3,7,7])==
           [[[0,0],1],[[3,0],2],[[3,0],2],[[3,4],3],[[3,4],3]]);
    assert(path_cut_points([p],[7,9.5,12,12])==
           [[[3,4],3],[[1.5,2],3],[[0,0],4],[[0,0],4]]);
    """,
    """
    p = [[0,0],[3,0],[3,4]];
    for (closed=[false,true]) {
        end = closed ? 12 : 7;
        cuts = path_cut_points(p,[end,end],closed=closed,direction=true);
        assert(cuts[0]==cuts[1] && cuts[0][1]==(closed ? 4 : 3));
        assert(approx(norm(cuts[0][2]),1) && approx(norm(cuts[0][3]),1));
        if (closed) assert(select(cuts[0],2,3)==select(path_cut_points(p,0,true,true),2,3));
    }
    space = [[0,0,0],[3,0,0],[6,4,0],[6,4,12]];
    ends = path_cut_points(space,[0,34],true,true);
    assert(select(ends[0],2,3)==select(ends[1],2,3));
    """,
    """
    ring = circle(r=1,$fn=100);
    assert(path_merge_collinear(ring,true,0.003)==ring);
    assert(path_merge_collinear_indexed(ring,closed=true,eps=0.003)==count(ring));
    bow = [[0,0],[1,0.004],[2,0.004],[3,0]];
    assert(path_merge_collinear(bow,eps=0.003)==bow);
    assert(path_merge_collinear([[0,0],[1,0],[2,0],[3,0]])==[[0,0],[3,0]]);
    """
], ids=["distance", "indexed-region", "reversal", "endpoints", "directions", "adjacent"])
def test_segment_geometry(tmp_path, openscad, case):
    result, mesh = render(tmp_path, openscad, case)
    assert "WARNING:" not in result.stderr, result.stderr
    assert result.returncode == 0 and mesh.is_file() and mesh.stat().st_size > 0, result.stderr


@pytest.mark.parametrize("case", [
    "path_cut_points([[0,0],[10,0]],10.00000005)",
    "path_cut_points([[0,0],[10,0]],[10.00000005])",
    "path_cut_points([[0,0],[10,0]],[10,10.00000005])",
    "path_cut_points([[0,0],[10,0]],[10,11])",
    "path_cut_points([[0,0],[10,0]],[10,10,12])",
    "path_cut_points([[0,0],[3,0],[3,4]],[7,9,12,13],closed=true)",
    "path_cut_points([[0,0],[3,0],[3,4]],[5,8])",
])
def test_cut_past_end_fails(tmp_path, openscad, case):
    result, _ = render(tmp_path, openscad, f"echo({case});")
    assert result.returncode != 0 and "Path is too short" in result.stderr, result.stderr
