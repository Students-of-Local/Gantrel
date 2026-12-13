// panel: faceplate with a row of cutouts, screw holes and an optional label.
use <lib/stone.scad>

w = 60;              // width along X, mm
d = 40;              // height along Y, mm
thickness = 3;       // plate thickness, mm
corner_r = 3;        // outer corner radius, mm
cutouts = 2;         // number of cutouts in a row (0 = none)
cut_shape = "square";// square | rounded | round
cut_w = 16;          // cutout width, mm (diameter for round)
cut_h = 16;          // cutout height, mm
cut_pitch = 0;       // distance between cutout centers, mm; 0 = auto
cut_y = 0;           // cutout row center along Y, mm
holes = "ends";      // ends (left and right) | top_bottom | corners | none
hole_d = 3.4;        // screw hole diameter, mm (3.4 fits M3)
hole_inset = 5;      // hole center distance from the edge, mm
countersink = false; // countersink the screw holes for flat head screws
label = "";          // text on the plate ("" = none)
label_size = 6;      // text height, mm
label_y = -99;       // text center along Y, mm; -99 = auto, under the cutouts
label_style = "raised"; // raised | engraved
edge = 0.8;          // top edge rounding, mm
quality = 96;        // circle smoothness

$fn = quality;
pitch = cut_pitch > 0 ? cut_pitch : cut_w + 8;
row_h = cut_shape == "round" ? cut_w : cut_h;
rim = min(0.5, thickness / 4);
ly = label_y > -99 ? label_y : (cutouts == 0 ? 0 : (cut_y - row_h / 2 - d / 2) / 2);
depth = 0.6;

assert(cutouts == 0 || (cutouts - 1) * pitch + cut_w < w - 2, "the cutouts do not fit across the plate");
assert(cutouts < 2 || pitch >= cut_w + 2 * rim + 1, "cutout pitch must leave 1 mm between top openings");
assert(cutouts == 0 || 2 * abs(cut_y) + row_h < d - 2, "the cutouts do not fit along the plate height");

module cut2d() {
    if (cut_shape == "round") circle(d = cut_w);
    else if (cut_shape == "rounded") rrect(cut_w, cut_h, min(cut_w, cut_h) / 5);
    else square([cut_w, cut_h], center = true);
}

hole_pos = holes == "ends" ? [[-(w / 2 - hole_inset), 0], [w / 2 - hole_inset, 0]]
         : holes == "top_bottom" ? [[0, -(d / 2 - hole_inset)], [0, d / 2 - hole_inset]]
         : holes == "corners" ? [for (sx = [-1, 1], sy = [-1, 1]) [sx * (w / 2 - hole_inset), sy * (d / 2 - hole_inset)]]
         : [];

// Signed distance to a rounded rectangle, negative inside.
function distance_to(p, width, height, r) =
    let(x = abs(p.x) - width/2 + r, y = abs(p.y) - height/2 + r)
    norm([max(x, 0), max(y, 0)]) + min(max(x, y), 0) - r;
mouth = countersink ? hole_d : hole_d/2 + 0.5;
cut_r = cut_shape == "round" ? cut_w/2 : cut_shape == "rounded" ? min(cut_w, cut_h)/5 : 0;
span = holes == "ends" ? w : holes == "top_bottom" ? d : min(w, d);
assert(holes == "none" || span - 2 * hole_inset >= 2 * mouth + 0.4, "mounting holes overlap");
for (p = hole_pos) {
    assert(-distance_to(p, w, d, min(corner_r, min(w,d)/2)) >= mouth + min(edge, thickness/2) + 0.4,
           "mounting hole too close to edge");
    if (cutouts > 0) for (i = [0:cutouts-1])
        assert(distance_to(p - [(i-(cutouts-1)/2)*pitch, cut_y], cut_w, row_h, cut_r) >= mouth + rim + 0.4,
               holes == "top_bottom" ? "the cutouts do not fit along the plate height: mounting hole overlaps cutout"
                                     : "the cutouts do not fit across the plate: mounting hole overlaps cutout");
}

// the letters, for the stroke check: [height, font, the setting that grows them, its value]
if (label != "") echo(stone_text = [label_size, "sans", "label_size", label_size]);

// one chamfer for the outline, the cutouts and the holes alike
bed_chamfer() difference() {
    union() {
        soft_slab(thickness, top = edge, bottom = 0) rrect(w, d, corner_r);
        if (label != "" && label_style == "raised")
            translate([0, ly, thickness - 0.01]) soft_extrude(depth + 0.01, r = 0.3, steps = 2, bottom = 0) label2d(label, label_size);
    }
    for (i = [0:max(cutouts, 1) - 1]) if (cutouts > 0)
        translate([(i - (cutouts - 1) / 2) * pitch, cut_y, 0]) {
            through(thickness) cut2d();
            translate([0, 0, thickness - rim]) linear_extrude(rim + 0.01) offset(delta = rim) cut2d();
        }
    for (p = hole_pos) translate(p)
        if (countersink) csk_hole(hole_d, hole_d * 2, thickness); else hole(hole_d, thickness, 0.5);
    if (label != "" && label_style == "engraved")
        translate([0, ly, thickness - depth]) linear_extrude(depth + 1) label2d(label, label_size);
}
