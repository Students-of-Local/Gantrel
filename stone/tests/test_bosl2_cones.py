"""Check cone topology before export and compare sector solids after rendering."""
import pytest

from test_bosl2_data import render


@pytest.mark.parametrize("top", [0, 5])
def test_cone(tmp_path, openscad, top):
    result, _ = render(tmp_path, openscad, f"r={top};" + """
        for (full=[true,false]) {
            v=full ? cylinder(h=10,r1=5-r,r2=r,$fn=8)
                   : pie_slice(h=10,r1=5-r,r2=r,ang=270,$fn=8);
            assert(len(v[0])==9 && len(v[1])==9 && len(unique(v[0]))==9);
            assert(approx(vnf_volume(v),(full?4:3)*25*sin(45)*10/3));
            for (f=v[1]) assert(polygon_area(select(v[0],f))>0);
            edges=[for(f=v[1],i=idx(f)) [f[i],select(f,i+1)]];
            for (e=edges) assert(len([for(other=edges) if(other==reverse(e)) 1])==1);
        }
    """)
    assert result.returncode == 0, result.stderr


def test_no_base(tmp_path, openscad):
    result, _ = render(tmp_path, openscad, "echo(cylinder(r1=0,r2=0));")
    assert result.returncode != 0 and "positive radius" in result.stderr


@pytest.mark.parametrize("angle", [45, 225, 360])
def test_sector(tmp_path, openscad, angle):
    result, mesh = render(tmp_path, openscad, "")
    assert result.returncode == 0
    cube = mesh.stat().st_size
    result, mesh = render(tmp_path, openscad, f"a={angle};" + """
        $fn=4;
        v=pie_slice(h=10,r=10,ang=a);
        assert(approx(vnf_volume(v),500*ceil(a/90)*sin(a/ceil(a/90))));
        module piece(i) {
            if(i) pie_slice(h=10,r=10,ang=a);
            else polyhedron(v[0],v[1]);
        }
        for(i=[0,1]) translate([30,0,0]) difference() {piece(i); piece(1-i);}
    """)
    assert result.returncode == 0 and mesh.stat().st_size == cube, result.stderr
