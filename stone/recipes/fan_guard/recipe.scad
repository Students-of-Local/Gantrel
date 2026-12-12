// fan_guard: grille for a square PC fan, in four styles. Flat on the bed, no supports.
use <lib/stone.scad>

size = 120;          // fan size, mm: 40, 50, 60, 70, 80, 92, 120 or 140
thickness = 3;       // plate thickness, mm
style = "rings";     // rings | honeycomb | spiral | grid
opening = 0;         // round opening diameter, mm; 0 = auto
hole_spacing = 0;    // screw hole spacing, mm; 0 = the standard for this fan size
hole_d = 0;          // screw hole diameter, mm; 0 = auto
corner_r = 5;        // outer corner radius, mm
rings = 4;           // rings style: number of rings (4 keeps a 120 mm guard finger safe)
ring_w = 2;          // rings style: ring width, mm
ring_pitch = 0;      // rings style: distance between rings, mm; 0 = auto
spokes = 4;          // rings style: number of spokes
spoke_w = 3;         // rings style: spoke width, mm
cell = 9;            // honeycomb and grid: cell size, mm
bar_w = 1.6;         // honeycomb and grid: bar width, mm
blades = 16;         // spiral style: number of blades (16 keeps a 120 mm guard finger safe)
blade_w = 2.4;       // spiral style: blade width, mm
blade_sweep = 70;    // spiral style: how far each blade curves, degrees
hub_d = -1;          // center disc diameter, mm; -1 = auto, 0 = none
edge = 0.8;          // rounding on the top edges, mm
quality = 96;        // circle smoothness

$fn = quality;

function std_spacing(s) =
    s >= 140 ? 124.5 : s >= 120 ? 105 : s >= 92 ? 82.5 : s >= 80 ? 71.5 :
    s >= 70 ? 61.5 : s >= 60 ? 50 : s >= 50 ? 40 : s >= 40 ? 32 : s * 0.8;

op_d = opening > 0 ? opening : size - max(5, size / 12);
op_r = op_d / 2;
sp = hole_spacing > 0 ? hole_spacing : std_spacing(size);
hd = hole_d > 0 ? hole_d : (size <= 60 ? 3.4 : 4.3);
hub = hub_d >= 0 ? hub_d : (style == "spiral" ? op_d * 0.22 : style == "rings" ? 0 : op_d * 0.16);
// A grid or hexagon leaves a central cell. Omit the automatic hub if it cannot reach a bar.
hub_connected = (style != "grid" && style != "honeycomb") || hub * cos(180 / quality) > cell;
assert(hub_d <= 0 || hub_connected, "hub_d must span the central cell or be zero");
pitch = ring_pitch > 0 ? ring_pitch : round(op_r / (rings + 0.7));
inner_edge = min(edge, thickness / 3);
hole_chamfer = 0.5;

// Beyond the straight edges the closest point lies on the corner diagonal.
// Allow for faceted corners and leave a 0.4 mm web after both edge treatments.
margin = (size - sp) / 2;
rr = max(min(corner_r, size / 2 - 0.01), 0.01);
clearance = margin - max(rr - margin, 0) * (sqrt(2) - 1) - rr * (1 - cos(180 / quality));
function mounting_web(rounding) = hd / 2 + max(hole_chamfer + rounding, 2 * 0.4) + 0.4;

assert(op_d < size - 2, "opening must be smaller than the fan size");
assert(sp / 2 * sqrt(2) - op_r >= mounting_web(inner_edge), "the screw holes cut into the opening: make opening smaller");
assert(clearance >= mounting_web(min(edge, thickness / 2)), "the screw holes need more room inside the rounded frame");
assert(style != "rings" || spokes >= 1, "rings need at least one connection: increase spokes");

module hexagon(af) { circle(d = af / cos(30), $fn = 6); }

module grille2d(r_out) {
    intersection() {
        circle(r = r_out);
        union() {
            if (style == "rings") {
                for (i = [1:rings]) difference() {
                    circle(r = i * pitch + ring_w / 2);
                    circle(r = i * pitch - ring_w / 2);
                }
                for (i = [0:spokes - 1])
                    rotate(i * 360 / spokes) translate([0, -spoke_w / 2]) square([op_r + 2, spoke_w]);
            }
            if (style == "honeycomb") difference() {
                circle(r = op_r + 2);
                dx = cell + bar_w;
                dy = dx * sqrt(3) / 2;
                n = ceil(op_r / dy) + 1;
                for (j = [-n:n], i = [-n:n])
                    translate([(i + (j % 2) / 2) * dx, j * dy]) rotate(30) hexagon(cell);
            }
            if (style == "grid") difference() {
                circle(r = op_r + 2);
                p = cell + bar_w;
                n = ceil(op_r / p) + 1;
                rotate(45) for (i = [-n:n], j = [-n:n])
                    translate([i * p, j * p]) square(cell, center = true);
            }
            if (style == "spiral") {
                r0 = max(hub / 2 - blade_w, 1);
                for (b = [0:blades - 1]) rotate(b * 360 / blades)
                    for (k = [0:15]) hull() for (t = [k / 16, (k + 1) / 16]) {
                        r = r0 + t * (op_r + 1.5 - r0);
                        a = blade_sweep * pow(t, 0.8);
                        translate([r * cos(a), r * sin(a)]) circle(d = blade_w, $fn = 16);
                    }
                difference() { circle(r = op_r * 0.62 + blade_w * 0.4); circle(r = op_r * 0.62 - blade_w * 0.4); }
            }
            if (hub > 0 && hub_connected) circle(d = hub);
        }
    }
}

// the opening, for the finger check: [x, y, radius, middle z, setting that closes it up, its value,
// whether it goes "up" or "down"]
echo(stone_grille = [0, 0, op_r, thickness / 2,
    style == "rings" ? "rings" : style == "spiral" ? "blades" : "cell",
    style == "rings" ? rings : style == "spiral" ? blades : cell,
    style == "rings" || style == "spiral" ? "up" : "down"]);

// one chamfer for the outline, the opening, the screw holes and every grille bar
bed_chamfer() union() {
    difference() {
        soft_slab(thickness, top = edge, bottom = 0) rrect(size, size, corner_r);
        translate([0, 0, -1]) cylinder(r = op_r, h = thickness + 2);
        translate([0, 0, thickness - inner_edge])
            cylinder(r1 = op_r, r2 = op_r + inner_edge + 0.01, h = inner_edge + 0.01);
        for (sx = [-1, 1], sy = [-1, 1])
            translate([sx * sp / 2, sy * sp / 2, 0]) hole(hd, thickness, hole_chamfer);
    }
    // bars inside the opening get the rounded top; where they reach into the frame they stop
    // below the opening chamfer, so no sliver pokes through it
    soft_extrude(thickness, r = min(edge, 0.6), bottom = 0) grille2d(op_r - 0.01);
    linear_extrude(thickness - inner_edge) difference() { grille2d(op_r + 1); circle(r = op_r - 0.5); }
}
