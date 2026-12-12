"""Check sweep end selection and the cap edges used by solid operations."""
from pathlib import Path
import subprocess

import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("first", [False, True])
def test_path_cap(tmp_path, openscad, reverse, first):
    params = f"rev={str(reverse).lower()}; first={str(first).lower()};"
    result, _ = render(tmp_path, openscad, params + """
        shape=[[1,0],[3,0],[3,2],[1,2]];
        p=rev ? [[10,0],[0,0]] : [[0,0],[10,0]];
        v=path_sweep2d(shape,p,caps=[first,!first]);
        caps=[for(f=v[1]) if(len(f)==4) select(v[0],f)];
        assert(len(caps)==1 && all([for(pt=caps[0]) pt.x==p[first?0:1].x]));
        assert(approx(vnf_volume(path_sweep2d(shape,p)),40));
    """)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("hole", [False, True])
def test_subdivided_base(tmp_path, openscad, hole):
    result, _ = render(tmp_path, openscad, f"hole={str(hole).lower()};" + """
        outer=square([6,4],center=true);
        region=hole ? [outer,square([2,2],center=true)] : [outer];
        v=linear_sweep(region,height=3,maxseg=2);
        assert(approx(vnf_volume(v),hole?60:72));
        for(z=[0,3]) {
            rim=unique([for(pt=v[0]) if(approx(pt.z,z)) pt]);
            assert(len(rim)==(hole?14:10));
        }
        assert(vnf_boundary(v)==[]);
    """)
    assert result.returncode == 0, result.stderr


def test_subdivided_cut(tmp_path, openscad):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad"
    src = tmp_path / "cut.scad"
    out = tmp_path / "cut.stl"
    src.write_text(f"include <{lib}>\n" + """
        difference() {
            vnf_polyhedron(linear_sweep(square([6,4]),height=3,maxseg=2));
            translate([2,1,-1]) cube([1,1,5]);
        }
    """)
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    import trimesh
    mesh = trimesh.load(out)
    assert mesh.is_volume and mesh.volume == pytest.approx(69)
    assert mesh.euler_number == 0


@pytest.mark.parametrize("counts", [[5,5,4,4], [4,4,5,5]])
def test_closed_transition_across_seam(tmp_path, openscad, counts):
    result, _ = render(tmp_path, openscad, f"counts={counts};" + """
        profiles=[for(i=[0:3]) zrot(i*90,right(10,xrot(90,path3d(circle(r=1,$fn=counts[i])))))];
        v=skin(profiles,slices=0,closed=true,method=["distance","distance","distance","direct"]);
        echo(vnf_volume(v));
    """)
    assert result.returncode != 0 and "Profile length mismatch at method transition" in result.stderr


def test_reindex_closing_slice(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        ring=[for(i=[0:3]) zrot(i*90,right(10,xrot(90,path3d(square(2,center=true)))))];
        prof=[for(i=[0:3]) list_rotate(ring[i],i==3?1:0)];
        function mesh(m)=skin(prof,slices=[0,0,0,1],closed=true,
                               method=["direct","direct","direct",m])[0];
        a=mesh("direct"); b=mesh("reindex");
        assert(len(a)==24 && len(b)==24);
        for(i=[0:3]) {
            assert(approx(a[20+i],a[i]));
            assert(approx(b[20+i],b[(i+1)%4]));
            assert(approx(b[16+i],(b[12+i]+b[(i+1)%4])/2));
        }
    """)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("lead,expected", [
    ("lead_in_ang1=90", 3), ("lead_in_ang2=270", 4),
    ("lead_in_ang=180", 4), ("lead_in_ang1=-90", 2),
    ("lead_in1=5*PI", 3),
])
def test_spiral_preview_turns(tmp_path, openscad, lead, expected):
    lib = Path(__file__).resolve().parents[1] / "vendor/BOSL2/std.scad"
    src = tmp_path / "spiral.scad"
    out = tmp_path / "spiral.csg"
    src.write_text(f"include <{lib}>\n"
                   f"spiral_sweep(square(1), h=10, r=10, turns=1, {lead}, $fn=16);")
    result = subprocess.run([openscad, "--hardwarnings", "-o", out, src],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    assert f"convexity = {expected})" in out.read_text()


def test_textured_revolution_closure(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        module check(expected) {
            echo("closure", $sweep_closed);
            assert($sweep_closed==expected, $sweep_closed);
            cube(1);
        }
        profile=[[10,-2],[10,2]];
        img=[[0,0,0],[0,1,0],[0,0,0]];
        rotate_sweep(profile,texture=img,tex_reps=[1,1],caps=true,pixel_aspect=1)
            check(false);
        rotate_sweep(profile,texture=img,tex_reps=[1,1],caps=true,tex_aspect=1)
            check(false);
        rotate_sweep(right(10,square(2))) check(true);
        rotate_sweep(right(10,square(2)),angle=90) check(false);
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr

    assert result.stderr.count('ECHO: "closure", false') == 3
    assert result.stderr.count('ECHO: "closure", true') == 1


def test_rounded_profile_sweep(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        for(rev=[false,true]) {
            rect=square([10,6],center=true);
            path=round_corners(rev?reverse(rect):rect,r=1,$fn=64);
            assert(is_polygon_clockwise(path)!=rev);
            assert(abs(abs(polygon_area(path))-(56+PI))<.01);
            v=linear_sweep(path,height=4);
            assert(vnf_boundary(v)==[]);
            assert(abs(vnf_volume(v)-4*(56+PI))<.04);
        }
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


def test_aspect_closes_unequal_texture_edges(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        profile=[[1,0],[1,1]];
        img=[[0,0,0,0],[0,0,0,.1],[0,0,0,0]];
        v=rotate_sweep(profile,texture=img,tex_reps=[1,1],caps=true,tex_aspect=2*PI);
        assert(vnf_boundary(v)==[],vnf_boundary(v));
        rotate_sweep(profile,texture=img,tex_reps=[1,1],caps=true,tex_aspect=2*PI)
            echo("full", $sweep_closed);
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
    assert 'ECHO: "full", true' in result.stderr


@pytest.mark.parametrize("axis", [False, True])
def test_aspect_uses_wall_perimeter(tmp_path, openscad, axis):
    result, _ = render(tmp_path, openscad, f"axis={str(axis).lower()};" + """
        profile=right(axis?1:10,square(2,center=true));
        img=repeat([0,0,0,0],4);
        v=rotate_sweep(profile,texture=img,tex_reps=[1,1],tex_aspect=1);
        // Four corner samples. Opening the axis edge leaves three sides at mean radius 1.
        expected=360*(axis ? 6 : 8)/(2*PI*(axis ? 1 : 10));
        angles=[for(p=v[0]) if(norm(point2d(p))>0.01) posmod(atan2(p.y,p.x),360)];
        assert(approx(max(angles),expected),[max(angles),expected]);
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


def test_pixel_interval_mismatch(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        v=rotate_sweep([[1,0],[1,1]],texture=repeat([0,0,0,0],3),
                       tex_reps=[1,1],caps=true,pixel_aspect=4*PI/3);
        echo(vnf_volume(v));
    """)
    assert result.returncode != 0 and "pixel_aspect needs a wrap column" in result.stderr


def test_pixel_interval_spacing(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, """
        v=rotate_sweep([[1,0],[1,1]],texture=repeat([0,0,0,0],3),
                       tex_reps=[1,1],caps=true,pixel_aspect=PI,tex_extra=[1,0]);
        a=[for(p=v[0]) if(p.z==0 && norm(point2d(p))>.5) atan2(p.y,p.x)];
        assert(approx(sort(unique([for(t=a) round(posmod(t,360))])),[0,90,180,270]));
        assert(vnf_boundary(v)==[]);
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr


@pytest.mark.parametrize("texture", ['"ribs"', '[[0,0,0,0],[1,1,1,1],[1,1,1,1]]'])
def test_single_tile_end_rings(tmp_path, openscad, texture):
    result, _ = render(tmp_path, openscad, f"img={texture};" + """
        v=rotate_sweep([[10,0],[10,5]], texture=img, tex_reps=[1,1],caps=true,
                       tex_taper=is_string(img)?undef:.5);
        assert(vnf_boundary(v)==[] && vnf_volume(v)>0);
        assert(approx(min(column(v[0],2)),0) && approx(max(column(v[0],2)),5));
        if(!is_string(img)) for(p=v[0]) if(p.z==5 && norm(p)>6)
            assert(approx(norm(point2d(p)),10));
    """)
    assert result.returncode == 0 and "ERROR:" not in result.stderr, result.stderr
