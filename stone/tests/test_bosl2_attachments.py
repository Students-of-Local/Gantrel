"""Check anchor positions and restored transforms in actual OpenSCAD calls."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize(("case", "markers"), [
    ("""
    g = attach_geom(region=[square(2,center=true)],h=10,shift=[0,10],cp=[0,0],extent=false);
    assert(approx(_find_anchor(RIGHT,g)[1],[1,5,0]));
    """, ()),
    ("""
    g = attach_geom(region=[square(2,center=true)],h=10,shift=[10,0],extent=false);
    assert(approx(_find_anchor(BACK,g)[1],[5,1,0]));
    """, ()),
    ("""
    // At half height the clockwise quarter turn takes [3,2] to [2,-3].
    // Scale [2,3] and translation [4,1] then put the center at [8,-8].
    for (cp=[[3,2],[3,2,0],"centroid"]) {
        g = attach_geom(region=[[[2,1],[4,1],[4,3],[2,3]]],h=10,cp=cp,
                        twist=180,scale=[3,5],shift=[8,2],extent=false);
        assert(approx(_find_anchor(RIGHT,g)[1],[10,-8,0]));
        assert(approx(_find_anchor(BACK,g)[1],[8,-5,0]));
    }
    """, ()),
    ("""
    // The caller may choose an off-center ray origin. At the top, [0.5,0.25]
    // rotates to [0.25,-0.5], scales to [0.5,-1.5], then shifts to [4.5,-0.5].
    g = attach_geom(region=[square(2,center=true)],h=10,cp=[0.5,0.25],
                    twist=90,scale=[2,3],shift=[4,1],extent=false);
    assert(approx(_find_anchor(RIGHT+TOP,g)[1],[6,-0.5,5]));
    assert(approx(_find_anchor(BACK+BOT,g)[1],[0.5,1,-5]));
    """, ()),
    ("""
    for (use_extent=[true,false])
        cuboid(10) align(TOP,overlap=0)
            attachable(region=[square(2,center=true)],h=2,extent=use_extent,orient=[1,0,1]) {
                cube(2,center=true);
                assert(approx(apply($transform,[1,0,-1]),[0,0,5]))
                    echo("oblique",use_extent);
            }
    """, ('"oblique", true', '"oblique", false')),
    ("""
    cuboid(10) attach(TOP,BOT) restore() cuboid(2)
        assert(approx($transform,IDENT)) echo("restored");
    """, ("restored",)),
    ("""
    cuboid(10) align(TOP,RIGHT) restore() cuboid(2)
        assert(approx($transform,IDENT)) echo("restored");
    """, ("restored",)),
    ("""
    right(7) cuboid(10) let(saved=parent()) attach(TOP,BOT,align=RIGHT)
        restore(saved) cuboid(2,orient=RIGHT)
            assert(approx($transform,right(7)*yrot(90))) echo("restored");
    """, ("restored",))
], ids=["shift-y", "shift-x", "twist-scale", "off-center", "oblique", "attach", "align", "saved-parent"])
def test_bosl2_attachments(tmp_path, openscad, case, markers):
    result, mesh = render(tmp_path, openscad, case)
    assert result.returncode == 0 and mesh.is_file() and mesh.stat().st_size > 0, result.stderr
    for marker in markers:
        assert result.stderr.count(marker) == 1, result.stderr
