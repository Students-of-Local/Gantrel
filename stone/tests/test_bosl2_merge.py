"""A chain of nearby vertices cannot extend the merge radius."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("case", [
    """
    points=[[0,0,0],[.75,0,0],[1.5,0,0],[0,2,0]];
    v=vnf_merge_points([points,[[0,2,3]]],eps=1);
    assert(v==[[points[0],points[2],points[3]],[[0,1,2]]],v);
    assert(approx(vnf_area(v),1.5));
    """,
    """
    // The final pair must merge into the retained second representative.
    points=[[0,0,0],[.75,0,0],[1.5,0,0],[2.25,0,0],[0,3,0],[0,0,3]];
    v=vnf_merge_points([points,[[1,4,5],[3,4,5],[2,3,5]]],eps=1);
    assert(v==[[points[0],points[2],points[4],points[5]],[[0,2,3],[1,2,3]]],v);
    """,
    """
    row=[for(i=[0:40]) [.75*i,0,0]];
    points=concat(row,[[0,4,0],[0,0,4]]);
    faces=[for(i=idx(row)) [i,41,42]];
    v=vnf_merge_points([points,faces],eps=1);
    assert(len(v[1])==len(row));
    for(i=idx(row)) assert(norm(v[0][v[1][i][0]]-row[i])<=1);
    assert(vnf_merge_points(v,eps=1)==v);
    """,
    """
    points=[[0,0,0],[1,0,0],[0,1,0],[0,0,0],[3,3,3]];
    v=vnf_merge_points([points,[[0,3,1,2],[0,3,2]]],eps=0);
    assert(v==[[points[0],points[1],points[2],points[4]],[[0,1,2]]],v);
    """,
])
def test_merge_radius(tmp_path, openscad, case):
    result, _ = render(tmp_path, openscad, case)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
