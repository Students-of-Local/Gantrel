"""Verify strip progress, mesh errors and bounds independently of export."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("case", [
    """
    for (shift=[0,1], scale=[1,1e11], rev=[false,true], swap=[false,true]) {
        rows=[[[0,0,0],[1,0,0]],[[shift,1,0],[2,1,0],[3,1,0]]];
        mesh=vnf_tri_array([for(row=swap?reverse(rows):rows) row*scale],reverse=rev);
        assert(len(mesh[1])==3);
        assert(all([for(f=mesh[1]) len(unique(f))==3]));
        assert(approx(vnf_area(mesh)/scale/scale,(4-shift)/2));
    }
    """,
    """
    a=[0,0,-50]; b=[-50,-50,50]; c=[-50,50,50]; d=[50,50,60]; e=[50,-50,50];
    pyramid=[[a,b,c,d,e],[[0,1,4],[0,2,1],[0,3,2],[0,4,3],[1,2,3,4]]];
    for(w=[false,true]) {
        issues=_vnf_validate(pyramid,show_warns=w);
        assert(in_list("NONPLANAR",[for(issue=issues) issue[0]]));
    }
    assert(_vnf_validate(cube(2),show_warns=false,big_face=true)==[]);
    """,
    """
    box=move([0,-3,0],cube(2,center=true));
    expected=vnf_bend(box,axis="Z");
    for(y=[-50,5]) {
        extra=[concat(box[0],[[100,y,0]]),box[1]];
        actual=vnf_bend(extra,axis="Z");
        assert(approx(vnf_bounds(actual),vnf_bounds(expected)));
        assert(approx(vnf_volume(actual),vnf_volume(expected)));
    }
    """,
])
def test_mesh_invariants(tmp_path, openscad, case):
    result, _ = render(tmp_path, openscad, case)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


@pytest.mark.parametrize("case", [
    """
    points=[[0,0,0],[.75,0,0],[1.5,0,0],[0,2,0]];
    v=vnf_merge_points([points,[[0,2,3]]],eps=1);
    assert(v==[[points[0],points[2],points[3]],[[0,1,2]]],v);
    assert(approx(vnf_area(v),1.5));
    """,
    """
    ring=[[0,0,0],[1,0,0],[0,1,0]];
    tip=[[0,0,1]];
    for(r=[ring,concat(ring,[ring[0]])], swap=[false,true], rev=[false,true]) {
        v=vnf_tri_array(swap?[tip,r]:[r,tip],col_wrap=true,caps=true,reverse=rev);
        assert(len(v[1])==4);
        assert(all([for(f=v[1]) len(f)==3 && len(unique(select(v[0],f)))==3]));
        assert(approx(abs(vnf_volume(v)),1/6));
        assert(vnf_boundary(v)==[]);
    }
    """,
    """
    verts=[[0,0,0],[1,0,0],[0,1,0]];
    for(f=[[0,1,2],[0,2,1]],i=[0:2]) {
        issues=_vnf_validate([verts,[[0,1,2],list_rotate(f,i)]],show_warns=false);
        assert(in_list("DUP_FACE",[for(issue=issues) issue[0]]));
    }
    """,
    """
    fold=[[[0,0,0],[1,0,0],[0,1,0],[0,0,1]],[[0,1,2],[1,0,3]]];
    for(style=["default","alt","quincunx"]) {
        a=vnf_sheet(fold,[0,-.1],style=style);
        b=vnf_sheet(fold,[-.1,0],style=style);
        assert(a==b && vnf_volume(a)>0 && vnf_boundary(a)==[]);
    }
    """,
])
def test_mesh_ends(tmp_path, openscad, case):
    result, _ = render(tmp_path, openscad, case)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
