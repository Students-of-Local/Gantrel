"""Measure shoulder screw recesses and clearance-mask openings."""
import numpy as np
import pytest

from test_bosl2_threads import export


@pytest.mark.parametrize("drive,size,depth", [("hex", 5, 4.2), ("torx", 45, 3.115)])
def test_shoulder_recess(tmp_path, openscad, drive, size, depth):
    mesh = export(tmp_path, openscad, f"""
        shoulder_screw("iso",10,length=20,drive="{drive}",thread=0) {{
            assert(struct_val($screw_spec,"drive_size")=={size});
            assert(struct_val($screw_spec,"drive_depth")=={depth});
        }}
    """)
    x, y, z = mesh.vertices.T
    recess = (z > max(z)-7) & (np.hypot(x, y) < 4.1)
    assert max(z)-min(z[recess]) == pytest.approx(depth, abs=.001)


@pytest.mark.parametrize("sides", [8, 17])
def test_counterbore_clearance(tmp_path, openscad, sides):
    mesh = export(tmp_path, openscad, f"""
        let($fn={sides}) screw_hole("M6",head="socket",length=10,tolerance="normal");
    """)
    # Measure the inradius from the planes of the vertical counterbore walls.
    normals = mesh.face_normals
    spans = 2*np.einsum("ij,ij->i", normals, mesh.triangles_center)
    walls = spans[(abs(normals[:, 2]) < 1e-6) & (spans > 8)]
    assert len(walls) == 2*sides
    assert min(walls) == pytest.approx(10.6, abs=.001)


@pytest.mark.parametrize("sides", [8, 17, 96])
@pytest.mark.parametrize("head", ["flat", "flat sharp"])
def test_countersink_profile(tmp_path, openscad, sides, head):
    from trimesh.intersections import mesh_plane

    mesh = export(tmp_path, openscad, f"""
        let($fn={sides}) screw_hole("M6",head="{head}",length=12,
                                     anchor=BOTTOM,tolerance="normal");
    """)
    # A 90 degree cone loses 2 mm of diameter per mm of depth.
    # Its 13.2 mm opening meets the 6.6 mm shaft at 3.3 mm.
    for depth in [0, 1.5, 3.29, 3.31, 5]:
        cut = mesh_plane(mesh, [0, 0, 1], [0, 0, 12-depth])[:, :, :2]
        p = cut[:, 0]
        v = cut[:, 1] - p
        t = np.clip(-np.sum(p*v, axis=1)/np.sum(v*v, axis=1), 0, 1)
        diameter = 2*min(np.linalg.norm(p+t[:, None]*v, axis=1))
        assert diameter == pytest.approx(max(13.2-2*depth, 6.6), abs=.001)


@pytest.mark.parametrize("head", ["flat", "flat sharp"])
def test_external_flat_length(tmp_path, openscad, head):
    mesh = export(tmp_path, openscad, f'screw("M6x0",head="{head}",length=12,anchor=BOTTOM);')
    assert mesh.bounds[:, 2] == pytest.approx([0, 12], abs=.001)
