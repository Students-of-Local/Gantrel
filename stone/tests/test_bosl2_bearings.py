"""Check catalogue dimensions against actual bearing exports."""
import numpy as np
import pytest

from test_bosl2_partitions import solid


@pytest.mark.parametrize("library,body,bore,diameter,length", [
    ("ball_bearings", 'ball_bearing("608ZZ");', 8, 22, 7),
    ("ball_bearings", 'ball_bearing(ball_bearing_info("608ZZ",struct=true));', 8, 22, 7),
    ("linear_bearings", "lmXuu_bearing(4);", 4, 8, 12),
    ("linear_bearings", "lmXuu_bearing(8);", 8, 15, 24),
    ("linear_bearings", "lmXuu_bearing(12);", 12, 21, 30),
])
def test_bearing(tmp_path, openscad, library, body, bore, diameter, length):
    mesh = solid(tmp_path, openscad, library, "$fn=64;" + body)
    assert mesh.euler_number == 0
    assert mesh.extents == pytest.approx([diameter, diameter, length], abs=.001)
    # The limiting width runs between opposite flats of the 64-sided bore.
    z = mesh.vertices[:, 2]
    sides = np.abs(mesh.face_normals[:, 2]) < 1e-6
    spans = 2*np.sum(mesh.face_normals[sides] * mesh.triangles_center[sides], axis=1)
    assert max(spans[spans < 0]) == pytest.approx(-bore*np.cos(np.pi/64), abs=.001)
    assert min(z) == pytest.approx(-length/2)


@pytest.mark.parametrize("slot,slop", [(0, 0), (5, .3)])
def test_motor_mount(tmp_path, openscad, slot, slop):
    # Subtract the five cutters from one plate. The slots add a rectangular
    # strip between the two semicircles of each 64-sided opening.
    mesh = solid(tmp_path, openscad, "nema_steppers", f"""
        difference() {{
            cube([50,50,4],center=true);
            nema_mount_mask(17,depth=6,l={slot},$slop={slop},$fn=64);
        }}
    """)
    assert mesh.euler_number == 2 - 2*5
    def area(d):
        return 8*d*d*np.sin(np.pi/32) + slot*d
    assert mesh.volume == pytest.approx(4*(2500-area(22+slop)-4*area(3+slop)), abs=.02)
    # Locate each bolt opening independently of its diameter.
    x, y, _ = mesh.vertices.T
    for sx in (-1, 1):
        for sy in (-1, 1):
            hole = (abs(x-sx*15.5) < 5) & (abs(y-sy*15.5) < 5)
            for axis, sign in [(x, sx), (y, sy)]:
                assert (min(axis[hole])+max(axis[hole]))/2 == pytest.approx(sign*15.5, abs=.001)


@pytest.mark.parametrize("chamfer,volume", [
    ("none", 19591.20), ("all", 19549.10), ("bot", 19571.04), ("bottom", 19571.04),
])
def test_plate_profile(tmp_path, openscad, chamfer, volume):
    mesh = solid(tmp_path, openscad, "tripod_mounts",
                 f'manfrotto_rc2_plate(chamfer="{chamfer}",anchor=BOTTOM);')
    assert mesh.volume == pytest.approx(volume, abs=.1)
    assert mesh.bounds[:, 2] == pytest.approx([0, 10.5], abs=.001)


def test_drive_clearance(tmp_path, openscad):
    def flats(slop):
        mesh = solid(tmp_path, openscad, "screw_drive",
                     f'hex_drive_mask(4,length=7,$slop={slop});')
        assert mesh.extents[2] == pytest.approx(7)
        sides = np.abs(mesh.face_normals[:, 2]) < 1e-6
        return 2*min(np.sum(mesh.face_normals[sides]*mesh.triangles_center[sides], axis=1))
    assert flats(.15)-flats(0) == pytest.approx(.3, abs=.001)


@pytest.mark.parametrize("size,diameter", [(4, 8), (8, 15), (30, 45), (100, 150)])
def test_housing_tabs(tmp_path, openscad, size, diameter):
    mesh = solid(tmp_path, openscad, "linear_bearings",
                 f'$fn=48; lmXuu_housing(size={size},anchor="axis");')
    # Cut through the shaft land in each tab, inside the head and nut pockets.
    for y in (-3.5, 3.5):
        section = mesh.section([0, 1, 0], [0, y, 0])
        loops = [path for path in section.discrete if np.max(abs(path[:, 0])) < 2]
        assert len(loops) == 1
        z = loops[0][:, 2]
        assert 3 < np.ptp(z) < 4
        assert min(z) > diameter/2
        assert max(z) < mesh.bounds[1, 2]
        assert (max(z)+min(z))/2 == pytest.approx(mesh.bounds[1, 2]-3.5, abs=.01)
    # Both pockets open on the outside, with a shaft land toward the gap.
    for y, width in [(-7, 6.1), (7, 5.5)]:
        section = mesh.section([0, 1, 0], [0, y, 0])
        pocket, = [p for p in section.discrete if np.max(abs(p[:, 0])) < 4]
        assert np.ptp(pocket[:, 2]) == pytest.approx(width, abs=.01)
