"""Measure bottle passages on exported meshes, including both adapter ends."""
import numpy as np
import pytest

from test_bosl2_partitions import solid


# SPI 400 bead arc through its endpoints and widest point, before tessellation.
half_height, sag = 2.39*.75, 2.39*.625
radius = (half_height**2 + sag**2)/(2*sag)
crossing = (radius**2 - (radius-2.39/8)**2)**.5


@pytest.mark.parametrize("body,bore,height", [
    ("sp_neck(48,400,2,bead=true);", 47.12-2.39-4, 10.24+half_height+crossing),
    ("mason_neck(70,450,2,bead=true);", 69.85-3.6-4, 22+2.7),
])
def test_bead_passage(tmp_path, openscad, body, bore, height):
    mesh = solid(tmp_path, openscad, "bottlecaps", "$fn=48;" + body)
    assert mesh.bounds[0, 2] == pytest.approx(0, abs=.001)
    assert mesh.bounds[1, 2] == pytest.approx(height, abs=.02)
    # A solid plug spans the axis even if all its vertices lie on the rim.
    a, b, c = mesh.triangles.transpose(1, 0, 2)
    cross = np.array([u[:, 0]*v[:, 1]-u[:, 1]*v[:, 0] for u, v in [(a,b),(b,c),(c,a)]])
    spans = (cross.min(axis=0) >= -1e-8) | (cross.max(axis=0) <= 1e-8)
    assert not np.any(spans & (np.abs(cross.sum(axis=0)) > 1e-8))
    assert mesh.euler_number == 0
    assert 2*min(np.hypot(*mesh.vertices[:, :2].T)) == pytest.approx(bore, abs=.001)


@pytest.mark.parametrize("args,root", [
    ("48,400", 47.12-2.39), ('13,415,style="M"', 12.90-1.3), ("13,415", 12.90-1.14),
])
def test_sp_root(tmp_path, openscad, args, root):
    mesh = solid(tmp_path, openscad, "bottlecaps", f"""
        $fn=48;
        assert(approx(sp_diameter({args}),{root}));
        sp_neck({args},wall=1);
    """)
    x, y, z = mesh.vertices.T
    assert 2*max(np.hypot(x[z<.001], y[z<.001])) == pytest.approx(root, abs=.001)


@pytest.mark.parametrize("options,top,bottom", [
    (",neck_id=14,neck_id2=16",14,16), (",neck_id1=12,neck_id2=16",12,16), ("",23.9,23.9), (",neck_id1=14",14,23.9),
])
def test_adapter_openings(tmp_path, openscad, options, top, bottom):
    mesh = solid(tmp_path, openscad, "bottlecaps", f"$fn=48;bottle_adapter_cap_to_cap(d=10{options});")
    assert mesh.euler_number == 0
    x, y, z = mesh.vertices.T
    for plane, diameter in [(7,top), (-7,bottom)]:
        ring = np.isclose(z,plane,atol=.001)
        assert 2*min(np.hypot(x[ring],y[ring])) == pytest.approx(diameter, abs=.001)


def test_flush_adapter(tmp_path, openscad):
    mesh = solid(tmp_path, openscad, "bottlecaps", "$fn=48;bottle_adapter_neck_to_cap(wall=2,d=0);")
    assert mesh.euler_number == 0


@pytest.mark.parametrize("gap", [0, 5])
@pytest.mark.parametrize("support", [0, 32])
def test_support_ring(tmp_path, openscad, gap, support):
    mesh = solid(tmp_path, openscad, "bottlecaps",
                 f"$fn=48;bottle_adapter_neck_to_cap(neck_support_od={support},d={gap},anchor=BOT);")
    assert mesh.bounds[:, 2] == pytest.approx([0, 13.2+gap+17+bool(support)], abs=.001)
    # Above the cap and connector, only a support ring can exceed the thread diameter.
    x, y, z = mesh.vertices.T
    peak = 2*max(np.hypot(x, y)[z > 13.2+gap+.001])
    assert peak == pytest.approx(support or 27.6, abs=.2)


def test_seated_tamper_ring(tmp_path, openscad):
    import trimesh

    # Align the lip and cavity floor at Z=0, then slice halfway through the
    # 0.30 mm tamper bead, just inside the skirt and below the threads.
    def section(body):
        mesh = solid(tmp_path, openscad, "bottlecaps", "$fn=64;" + body)
        edges = trimesh.intersections.mesh_plane(mesh, [0,0,1], [0,0,-11.05])
        return np.linalg.norm(edges[:, :, :2], axis=2)

    neck = section("pco1881_neck(anchor=TOP);")
    cap = section('pco1881_cap(anchor="inside-top",orient=DOWN);')
    assert cap.min() > neck.max()
    assert 2*neck.max() == pytest.approx(28, abs=.001)
