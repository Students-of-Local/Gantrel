"""Wrapped texture grids sample each seam once."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("cols", [False, True])
@pytest.mark.parametrize("rows", [False, True])
def test_resampled_grid(tmp_path, openscad, cols, rows):
    flags = f"cw={str(cols).lower()}; rw={str(rows).lower()};"
    result, _ = render(tmp_path, openscad, flags + """
        x=[[0,0,0],[2,0,0],[2,2,0],[0,2,0]];
        y=[[0,0,0],[0,0,2],[sqrt(3),0,1]];
        grid=[for(r=y) [for(c=x) r+c]];
        assert(approx(_resample_point_array(grid,[4,3],cw,rw),grid));
        size=[cw?8:7,rw?6:5];
        out=_resample_point_array(grid,size,cw,rw);
        assert(is_matrix(out,shape=[size.y,size.x,3]));
        for(row=out) assert(approx(path_segment_lengths(row,closed=cw),repeat(1,cw?8:6)));
        for(i=idx(out[0])) let(col=column(out,i))
            assert(approx(path_segment_lengths(col,closed=rw),repeat(1,rw?6:4)));
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


def test_uniform_wrapped_texture_depth(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        grid=[for(z=[0:2]) [for(a=[0:-90:-270]) [cos(a),sin(a),z]]];
        v=vnf_vertex_array(grid,col_wrap=true,texture=[[1,1],[1,1]],
                           tex_reps=[2,1],tex_depth=.25);
        assert(len(v[0])==12);
        for(p=v[0]) assert(approx(norm(point2d(p)),1.25),p);
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


@pytest.mark.parametrize("cols", [False, True])
@pytest.mark.parametrize("rows", [False, True])
def test_texture_size_counts_intervals(tmp_path, openscad, cols, rows):
    flags = f"cw={str(cols).lower()}; rw={str(rows).lower()};"
    result, _ = render(tmp_path, openscad, flags + """
        x=cw ? [[0,0,0],[1,0,0],[1,1,0],[0,1,0]] : [[0,0,0],[1,0,0],[2,0,0]];
        y=rw ? [[0,0,0],[0,0,1],[sqrt(3)/2,0,.5]] : [[0,0,0],[0,0,1],[0,0,2]];
        grid=[for(r=y) [for(c=x) r+c]];
        function mesh(size,reps) = vnf_vertex_array(grid,col_wrap=cw,row_wrap=rw,
            texture=[[1,0],[0,1]],tex_size=size,tex_reps=reps,tex_depth=.1);
        assert(mesh([1,1],undef)==mesh(undef,[cw?4:2,rw?3:2]));
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
