// Section: NURBS Surfaces


// Function: is_nurbs_patch()
// Synopsis: Returns true if the given item looks like a NURBS patch.
// Topics: NURBS Patches, Type Checking
// Usage:
//   bool = is_nurbs_patch(x);
// Description:
//   Returns true if the given item looks like a NURBS patch. (a 2D array of 3D points.)
// Arguments:
//   x = The value to check the type of.
function is_nurbs_patch(x) =
    is_list(x) && is_list(x[0]) && is_vector(x[0][0])
      && [for (row = x) if (!is_list(row) || len(row) != len(x[0])) 1] == [];



// Function: nurbs_patch_points()
// Synopsis: Computes specified point(s) on a NURBS surface patch
// Topics: NURBS Patches
// See Also: nurbs_vnf(), nurbs_normals(), nurbs_curve()
// Usage:
//   pointgrid = nurbs_patch_points(patch, degree, [splinesteps], [u=], [v=], [weights=], [type=], [mult=], [knots=]);
// Description:
//   Sample a NURBS patch on a point set.  If you give splinesteps then it will sampled uniformly in the spline
//   parameter between the knots, ensuring that a sample appears at every knot.  If you instead give u and v then
//   the values at those points in parameter space will be returned.  The various NURBS parameters can all be
//   single values, if the NURBS has the same parameters in both directions, or pairs listing the value for the
//   two directions.  If you want uniform knots in one direction and specified knots in the other you can
//   give `undef` as the knot vector, e.g., `[undef,vknots]` to have uniform knots in the first dimension and
//   specified knots in the second one.  You can do the same thing with the `mult` parameter.   
// Arguments:
//   patch = rectangular list of control points in any dimension, or a NURBS parameter list
//   degree = a scalar or 2-vector giving the degree of the NURBS in the two directions
//   splinesteps = a scalar or 2-vector giving the number of segments between each knot in the two directions
//   ---
//   u = evaluation points in the u direction of the patch
//   v = evaluation points in the v direction of the patch
//   mult = a single list or pair of lists giving the knot multiplicity in the two directions. Default: all 1
//   knots = a single list or pair of lists giving the knot vector in each of the two directions.  Default: uniform
//   weights = a matrix whose size corresponds to `patch` giving the weight at each control point in the patch.  Default: all 1
//   type = a single string or pair of strings giving the NURBS type, where each entry is one of "clamped", "open" or "closed".  Default: "clamped"
// Example(3D,NoScale): Computing points on a patch using ranges
//   patch = [
//       [[-50, 50,  0], [-16, 50,  20], [ 16, 50,  20], [50, 50,  0]],
//       [[-50, 16, 20], [-16, 16,  40], [ 16, 16,  40], [50, 16, 20]],
//       [[-50,-16, 20], [-16,-16,  40], [ 16,-16,  40], [50,-16, 20]],
//       [[-50,-50,  0], [-16,-50,  20], [ 16,-50,  20], [50,-50,  0]],
//   ];
//   pts = nurbs_patch_points(patch, 3, u=[0:.1:1], v=[0:.3:1]);
//   move_copies(flatten(pts)) sphere(r=2,$fn=16);
// Example(3D,NoScale): Computing points using splinesteps
//   patch = [
//       [[-50, 50,  0], [-16, 50,  20], [ 16, 50,  20], [50, 50,  0]],
//       [[-50, 16, 20], [-16, 16,  40], [ 16, 16,  40], [50, 16, 20]],
//       [[-50,-16, 20], [-16,-16,  40], [ 16,-16,  40], [50,-16, 20]],
//       [[-50,-50,  0], [-16,-50,  20], [ 16,-50,  20], [50,-50,  0]],
//   ];
//   pts = nurbs_patch_points(patch, 3, splinesteps=5);
//   move_copies(flatten(pts)) sphere(r=2,$fn=16);

function nurbs_patch_points(patch, degree, splinesteps, u, v, weights, type=["clamped","clamped"], mult=[undef,undef], knots=[undef,undef]) =
    is_list(patch) && _valid_surface_type(patch[0]) ?
       assert(len(patch)>=6, "NURBS parameter list is invalid")
       assert(num_defined([degree,weights])==0 && mult==[undef,undef] && knots==[undef,undef],
              "Cannot give degree, mult, weights or knots when you provide a NURBS parameter list")
       nurbs_patch_points(patch[2], patch[1], splinesteps, u, v, patch[5], patch[0], knots=patch[3],mult=patch[4])
  : assert(is_undef(splinesteps) || !any_defined([u,v]), "Cannot combine splinesteps with u and v")
    is_def(weights) ?
       assert(is_matrix(weights,len(patch),len(patch[0])), "The weights parameter must be a matrix that matches the size of the patch array")
       assert(all_positive(flatten(weights)), "The weights must all be positive: a zero weight makes the surface undefined at that point, and negative weights are not supported")
       let(
            patch = [for(i=idx(patch)) [for (j=idx(patch[0])) [each patch[i][j]*weights[i][j], weights[i][j]]]],
            pts = nurbs_patch_points(patch=patch, degree=degree, splinesteps=splinesteps, u=u, v=v, type=type, mult=mult, knots=knots)
       )
       // The homogeneous recursion returns a single point when u and v are both
       // scalars, a list of points when exactly one is scalar, and a grid
       // otherwise; dehomogenize whichever shape came back.
       is_num(u) && is_num(v) ? select(pts,0,-2)/last(pts)
     : is_num(u) || is_num(v) ? [for (pt=pts) select(pt,0,-2)/last(pt)]
     : [for(row=pts) [for (pt=row) select(pt,0,-2)/last(pt)]]
   :
    assert(is_undef(u) || is_range(u) || is_vector(u) || is_finite(u), "Input u is invalid")
    assert(is_undef(v) || is_range(v) || is_vector(v) || is_finite(v), "Input v is invalid")
    assert(num_defined([u,v])!=1, "Must define both u and v (when using)")
    let(
        u=is_range(u) ? list(u) : u,
        v=is_range(v) ? list(v) : v,
        degree = force_list(degree,2),
        type = force_list(type,2),
        splinesteps = is_undef(splinesteps) ? [undef,undef] : force_list(splinesteps,2),
        mult = is_vector(mult) || is_undef(mult) ? [mult,mult]
             : assert((is_undef(mult[0]) || is_vector(mult[0])) && (is_undef(mult[1]) || is_vector(mult[1])), "mult must be a vector or list of two vectors")
               mult,
        knots = is_vector(knots) || is_undef(knots) ? [knots,knots]
              : assert((is_undef(knots[0]) || is_vector(knots[0])) && (is_undef(knots[1]) || is_vector(knots[1])), "knots must be a vector or list of two vectors")
                knots
    )
    is_num(u) && is_num(v)? nurbs_curve([for (control=patch) nurbs_curve(control, degree[1], u=v, type=type[1], mult=mult[1], knots=knots[1])],
                                        degree[0], u=u, type=type[0], mult=mult[0], knots=knots[0])
  : is_num(u) ? nurbs_patch_points(patch, degree, u=[u], v=v, knots=knots, mult=mult, type=type)[0]
  : is_num(v) ? column(nurbs_patch_points(patch, degree, u=u, v=[v], knots=knots, mult=mult, type=type),0)
  :                                      
    let(
        vsplines = [for (i = idx(patch[0])) nurbs_curve(column(patch,i), degree[0], splinesteps=splinesteps[0],u=u, type=type[0],mult=mult[0],knots=knots[0])]
    )
    [for (i = idx(vsplines[0])) nurbs_curve(column(vsplines,i), degree[1], splinesteps=splinesteps[1], u=v, mult=mult[1], knots=knots[1], type=type[1])];


// Function: nurbs_normals()
// Synopsis: Computes unit normal(s) of a NURBS surface patch, tracking per-sector normals at creases.
// Topics: NURBS Patches
// See Also: nurbs_patch_points(), nurbs_vnf(), nurbs_curve()
// Usage:
//   normalgrid = nurbs_normals(patch, degree, [splinesteps], [u=], [v=], [weights=], [type=], [mult=], [knots=], [two_sided=]);
// Description:
//   Computes unit surface normals of a 3D NURBS patch at the same sample points that
//   {{nurbs_patch_points()}} would produce: uniformly in the spline parameter with `splinesteps`, or at the
//   given `u` and `v` parameter values.  The output is a grid of normal entries indexed `[u_index][v_index]`
//   (a single entry when both `u` and `v` are scalars).  The normal is computed as the unit vector in the
//   direction of the cross product $\partial S/\partial u \times \partial S/\partial v$, so its orientation
//   follows the right-hand rule from the u direction to the v direction; negate the result if you need the
//   opposite orientation.
//   .
//   A NURBS surface need not be smooth everywhere.  A knot with multiplicity equal to the degree creates a
//   crease running across the surface, and `splinesteps` sampling places sample points exactly on every
//   knot, so crease points are hit routinely.  Crossing a crease in the u direction, the partial
//   $\partial S/\partial u$ jumps while $\partial S/\partial v$ stays continuous, and vice versa, so a
//   sample point can carry one normal (smooth), two normals (on one crease), or four normals (at the
//   crossing point of creases in both directions).  The `two_sided` parameter selects how these are
//   reported:
//   - `two_sided=false` (default) — every entry is a single unit vector.  Where the normal is not unique,
//     or where the surface is degenerate (a zero tangent, e.g. on an edge collapsed to a point, or parallel
//     tangents), the entry is `NAN`.  You can detect these entries with `is_nan()`.
//   - `two_sided=true` — every entry is a list.  At points with a unique normal it is a singleton `[n]`.
//     Where the one-sided normals differ it is a 2×2 matrix of sector normals indexed
//     `[u_side][v_side]` with side 0 the minus (lower parameter) side and side 1 the plus side:
//     `[[n(u-,v-), n(u-,v+)], [n(u+,v-), n(u+,v+)]]`.
//     On a crease in u only, the two rows differ and the entries within each row are equal, so the pair of
//     normals `[n(u-), n(u+)]` is column 0 of the matrix; on a crease in v only, the columns differ and
//     `[n(v-), n(v+)]` is row 0.  At a crossing all four sectors can differ.  Degenerate sectors are `NAN`
//     inside the matrix.  Test `len(entry)==1` to detect unique normals.
//   .
//   Uniqueness is decided by comparing the sector normals themselves, not from knot multiplicity, so a
//   surface that is geometrically smooth across a parametric crease (for example, a surface built from
//   rational circle arcs, where the tangent speed jumps but its direction does not) reports a unique
//   normal there.  At clamped or open patch boundaries only one side of the surface exists and the
//   one-sided normal is reported as the normal; surfaces are periodic in the closed direction, so both sides
//   exist everywhere including the seam, and a clamped surface whose first and last control points
//   coincide row-by-row is likewise treated as periodic at its boundary (see {{nurbs_curve()}}).
// Arguments:
//   patch = rectangular list of 3D control points, or a NURBS parameter list
//   degree = a scalar or 2-vector giving the degree of the NURBS in the two directions
//   splinesteps = a scalar or 2-vector giving the number of segments between each knot in the two directions.  Default: 16 if `u` and `v` are not given
//   ---
//   u = evaluation points in the u direction of the patch
//   v = evaluation points in the v direction of the patch
//   mult = a single list or pair of lists giving the knot multiplicity in the two directions.  Default: all 1
//   knots = a single list or pair of lists giving the knot vector in each of the two directions.  Default: uniform
//   weights = a matrix whose size corresponds to `patch` giving the weight at each control point in the patch.  Default: all 1
//   type = a single string or pair of strings giving the NURBS type, where each entry is one of "clamped", "open" or "closed".  Default: "clamped"
//   two_sided = If true, return each entry as a singleton `[n]` where the normal is unique and as a 2×2 matrix of sector normals where it is not.  If false, return plain unit vectors, with NAN where the normal is not unique.  Default: false
// Example(3D,NoScale): Normals drawn along a smooth patch
//   patch = [
//       [[-50, 50,  0], [-16, 50,  20], [ 16, 50,  20], [50, 50,  0]],
//       [[-50, 16, 20], [-16, 16,  40], [ 16, 16,  40], [50, 16, 20]],
//       [[-50,-16, 20], [-16,-16,  40], [ 16,-16,  40], [50,-16, 20]],
//       [[-50,-50,  0], [-16,-50,  20], [ 16,-50,  20], [50,-50,  0]],
//   ];
//   pts = nurbs_patch_points(patch, 3, splinesteps=5);
//   nrm = nurbs_normals(patch, 3, splinesteps=5);
//   vnf_polyhedron(vnf_vertex_array(pts));
//   for (a=idx(pts), b=idx(pts[0]))
//       stroke([pts[a][b], pts[a][b]+12*nrm[a][b]], width=1, endcap2="arrow2");
// Example(3D,NoScale): This patch has a crease (multiplicity-2 knot in a quadratic direction).  On the crease the normal is not unique: `two_sided=true` returns the sector normals, drawn here in red and blue for the two sides of the crease.
//   patch = [for (i=[0:4]) [for (j=[0:3]) [i*25, j*25, i==2 ? 40 : 0]]];
//   pts = nurbs_patch_points(patch, [2,3], mult=[[1,2,1],undef], splinesteps=4);
//   nrm = nurbs_normals(patch, [2,3], mult=[[1,2,1],undef], splinesteps=4, two_sided=true);
//   vnf_polyhedron(vnf_vertex_array(pts));
//   for (a=idx(pts), b=idx(pts[0]))
//       if (len(nrm[a][b])==1)
//           stroke([pts[a][b], pts[a][b]+12*nrm[a][b][0]], width=1, endcap2="arrow2");
//       else {
//           color("red")  stroke([pts[a][b], pts[a][b]+14*nrm[a][b][0][0]], width=1, endcap2="arrow2");
//           color("blue") stroke([pts[a][b], pts[a][b]+14*nrm[a][b][1][0]], width=1, endcap2="arrow2");
//       }
// Example(3D,Med,VPT=[0,0,20],VPR=[60,0,25],VPD=320): An interpolated surface with creases in both directions ({{nurbs_interp_surface()}} with `row_edges=` and `col_edges=`).  The loop below draws every distinct sector normal, colored by its position in the sector matrix: red = (u-,v-), blue = (u-,v+), orange = (u+,v-), purple = (u+,v+).  A row crease shows red+orange pairs, a column crease shows red+blue pairs, and their crossing on the peak shows four distinct sector normals.  Note that whether two normals appear is decided by the geometry, not by the crease knots alone: the boundary data here folds along with the interior, so the pairs persist to the patch edge — if a boundary row is a straight line the crease flattens out there and the sector normals merge into a single normal.
//   surface = [
//     [[-50, 50, 0], [-30, 50,  0], [ 0, 50, 0], [30, 50,  0], [50, 50, 0]],
//     [[-50, 25, 0], [-30, 25, 10], [ 0, 25, 30], [30, 25, 10], [50, 25, 0]],
//     [[-50,  0, 0], [-30,  0, 30], [ 0,  0, 50], [30,  0, 30], [50,  0, 0]],
//     [[-50,-25, 0], [-30,-25, 10], [ 0,-25, 30], [30,-25, 10], [50,-25, 0]],
//     [[-50,-50, 0], [-30,-50,  0], [ 0,-50, 0], [30,-50,  0], [50,-50, 0]],
//   ];
//   nurbs_interp_surface(surface, 3, row_edges=2, col_edges=2);
//   S = nurbs_interp_surface(surface, 3, row_edges=2, col_edges=2);
//   pts = nurbs_patch_points(S, splinesteps=5);
//   nrm = nurbs_normals(S, splinesteps=5, two_sided=true);
//   sector_color = [["red","blue"],["orange","purple"]];
//   for (a=idx(pts), b=idx(pts[0])) {
//       p = pts[a][b];
//       n = nrm[a][b];
//       if (len(n)==1)
//           color("green") stroke([p, p+10*n[0]], width=0.6, endcap2="arrow2");
//       else
//           for (i=[0,1], j=[0,1]) {
//               dup = [for (pi=[0,1], pj=[0,1])
//                         if ((pi<i || (pi==i && pj<j)) && approx(n[pi][pj], n[i][j], 1e-6)) 1] != [];
//               if (!dup)
//                   color(sector_color[i][j])
//                       stroke([p, p+12*n[i][j]], width=0.6, endcap2="arrow2");
//           }
//   }

function nurbs_normals(patch, degree, splinesteps, u, v, weights, type=["clamped","clamped"], mult=[undef,undef], knots=[undef,undef], two_sided=false) =
    is_list(patch) && _valid_surface_type(patch[0]) ?
       assert(len(patch)>=6, "NURBS parameter list is invalid")
       assert(num_defined([degree,weights])==0 && mult==[undef,undef] && knots==[undef,undef],
              "Cannot give degree, mult, weights or knots when you provide a NURBS parameter list")
       nurbs_normals(patch[2], patch[1], splinesteps, u, v, patch[5], patch[0], knots=patch[3], mult=patch[4], two_sided=two_sided)
  : assert(is_undef(splinesteps) || !any_defined([u,v]), "Cannot combine splinesteps with u and v")
    assert(is_bool(two_sided), "two_sided must be a boolean")
    assert(is_nurbs_patch(patch), "Input patch is not a rectangular array of points")
    assert(len(patch[0][0])==3, "nurbs_normals: control points must be 3D (normals are only defined for surfaces in 3-space)")
    assert(is_undef(u) || is_range(u) || is_vector(u) || is_finite(u), "Input u is invalid")
    assert(is_undef(v) || is_range(v) || is_vector(v) || is_finite(v), "Input v is invalid")
    assert(num_defined([u,v])!=1, "Must define both u and v (when using)")
    let(
        rational = is_def(weights),
        dummy = !rational ? 0
              : assert(is_matrix(weights,len(patch),len(patch[0])), "The weights parameter must be a matrix that matches the size of the patch array")
                assert(all_positive(flatten(weights)), "The weights must all be positive: a zero weight makes the surface undefined at that point, and negative weights are not supported")
                0,
        hpatch = !rational ? patch
               : [for(i=idx(patch)) [for (j=idx(patch[0])) [each patch[i][j]*weights[i][j], weights[i][j]]]],
        u = is_range(u) ? list(u) : u,
        v = is_range(v) ? list(v) : v,
        degree = force_list(degree,2),
        type = force_list(type,2),
        splinesteps = is_undef(splinesteps) ? [undef,undef] : force_list(splinesteps,2),
        mult = is_vector(mult) || is_undef(mult) ? [mult,mult]
             : assert((is_undef(mult[0]) || is_vector(mult[0])) && (is_undef(mult[1]) || is_vector(mult[1])), "mult must be a vector or list of two vectors")
               mult,
        knots = is_vector(knots) || is_undef(knots) ? [knots,knots]
              : assert((is_undef(knots[0]) || is_vector(knots[0])) && (is_undef(knots[1]) || is_vector(knots[1])), "knots must be a vector or list of two vectors")
                knots
    )
    is_num(u) && is_num(v) ?
        _nurbs_normals_grid(hpatch, degree, splinesteps, [u], [v], type, mult, knots, rational, two_sided)[0][0]
  : is_num(u) ? _nurbs_normals_grid(hpatch, degree, splinesteps, [u], v, type, mult, knots, rational, two_sided)[0]
  : is_num(v) ? column(_nurbs_normals_grid(hpatch, degree, splinesteps, u, [v], type, mult, knots, rational, two_sided),0)
  : _nurbs_normals_grid(hpatch, degree, splinesteps, u, v, type, mult, knots, rational, two_sided);


// Tensor-product partial derivatives via the curve machinery: collapsing one
// direction by plain evaluation leaves a curve in the other direction whose
// derivative is the surface partial.  dS/du jumps only across u-creases
// (its v dependence enters through the C0-continuous v basis) and dS/dv only
// across v-creases, so the two-sided curve derivative in each direction
// supplies exactly the sector tangents needed at creases.  For rational
// patches collapse in homogeneous space, then pass geometric control points
// and weights to the curve evaluator. This lets it recognize coincident
// endpoints and use each side's own weight when differentiating at a seam.

function _nurbs_partial(ctrl, degree, steps, samples, type, mult, knots, rational) =
    nurbs_curve(rational ? [for (h=ctrl) select(h,0,-2)/last(h)] : ctrl,
                degree, splinesteps=steps, u=samples, type=type, mult=mult, knots=knots,
                weights=rational ? [for (h=ctrl) last(h)] : undef, deriv=1, two_sided=true);

function _nurbs_normals_grid(hpatch, degree, splinesteps, u, v, type, mult, knots, rational, two_sided) =
    let(
        // collapse v, then differentiate in u
        rowcurves = [for (r = idx(hpatch))
            nurbs_curve(hpatch[r], degree[1], splinesteps=splinesteps[1], u=v, type=type[1], mult=mult[1], knots=knots[1])],
        ures = [for (b = idx(rowcurves[0]))
            _nurbs_partial(column(rowcurves,b), degree[0], splinesteps[0], u,
                           type[0], mult[0], knots[0], rational)],
        // collapse u, then differentiate in v
        colcurves = [for (c = idx(hpatch[0]))
            nurbs_curve(column(hpatch,c), degree[0], splinesteps=splinesteps[0], u=u, type=type[0], mult=mult[0], knots=knots[0])],
        vres = [for (a = idx(colcurves[0]))
            _nurbs_partial(column(colcurves,a), degree[1], splinesteps[1], v,
                           type[1], mult[1], knots[1], rational)]
    )
    [for (a = idx(colcurves[0]))
        [for (b = idx(rowcurves[0]))
            _nurbs_normal_at(ures[b][a], vres[a][b], two_sided)]];


// Assemble the normal entry at one sample point from the (possibly two-sided)
// geometric partials.  su and sv are singletons [t] or pairs [t_minus,t_plus]
// as returned by nurbs_curve(two_sided=true).

function _nurbs_normal_at(su, sv, two_sided) =
    let(
        m  = [for (i = [0,1])
                 [for (j = [0,1])
                     let(
                         a = su[min(i, len(su)-1)],
                         b = sv[min(j, len(sv)-1)],
                         c = cross(a, b)
                     )
                     norm(c) <= EPSILON * (1 + norm(a)*norm(b)) ? NAN : c/norm(c)]],
        flat = [m[0][0], m[0][1], m[1][0], m[1][1]],
        ndef = [for (x = flat) if (is_vector(x)) x],
        unique = len(ndef) == 0 ? true
               : len(ndef) == 4 && [for (x = ndef) if (!approx(x, ndef[0], 1e-6)) 1] == []
    )
    unique ? (len(ndef) == 0 ? (two_sided ? [NAN] : NAN)
                             : (two_sided ? [ndef[0]] : ndef[0]))
  : two_sided ? m : NAN;


// Function&Module: nurbs_vnf()
// Synopsis: Generates a (possibly non-manifold) VNF for a single NURBS surface patch.
// SynTags: VNF
// Topics: NURBS Patches
// See Also: nurbs_patch_points(), nurbs_normals()
// Usage: (as a function)
//   vnf = nurbs_vnf(patch, degree, [splinesteps], [mult=], [knots=], [weights=], [type=], [style=], [reverse=], [triangulate=], [caps=], [cap1=], [cap2=]);
// Usage: (as a module)
//   nurbs_vnf(patch, degree, [splinesteps], [mult=], [knots=], [weights=], [type=], [style=], [reverse=], [triangulate=], [caps=], [cap1=], [cap2=], [convexity=], [cp=], [anchor=], [spin=], [orient=], [atype=], ...) CHILDREN;
// Description:
//   Compute a (possibly non-manifold) VNF for a NURBS.  The input patch must be an array of control points or a NURBS parameter list.  If weights is given it
//   must be an array of weights that matches the size of the control points.  The style parameter
//   gives the {{vnf_vertex_array()}} style to use.  The other parameters may specify the NURBS parameters in the two directions
//   by giving a single value, which applies to both directions, or a list of two values to specify different values in each direction.
//   You can specify undef for for a direction to keep the default, such as `mult=[undef,v_multiplicity]`.
//   .
//   Instead of providing separate parameters you can give a first parameter as a NURBS parameter list: `[type, degree, control, knots, mult, weights]`.  
// Arguments:
//   patch = rectangular list of control points in any dimension, or a NURBS parameter list
//   degree = a scalar or 2-vector giving the degree of the NURBS in the two directions
//   splinesteps = a scalar or 2-vector giving the number of segments between each knot in the two directions.  Default: 16
//   ---
//   mult = a single list or pair of lists giving the knot multiplicity in the two directions.  Default: all 1
//   knots = a single list of pair of lists giving the knot vector in each of the two directions.  Default: uniform
//   weights = a matrix, matching the dimensions of the patch array, giving the weight at each control point.  Default: all 1
//   type = a single string or pair of strings giving the NURBS type, where each entry is one of "clamped", "open" or "closed".  Default: "clamped"
//   caps = If true, add endcap faces to both ends.  The type must be ["clamped","closed"] or ["closed","clamped"] to enable caps.  
//   cap1 = If true, add an endcap face to the first end.
//   cap2 = If true, add an endcap face to the second end.
//   reverse = If true, reverse all face normals.
//   style = {{vnf_vertex_array ()}} style to use for triangulating the surface.  Default: "default"
//   triangulate = If true, triangulates endcaps to resolve possible CGAL issues.  This can be an expensive operation if the endcaps are complex.  Default: false
//   cp = (module) Centerpoint for determining intersection anchors or centering the shape.  Determines the base of the anchor vector.  Can be "centroid", "mean", "box" or a 3D point.  Default: "centroid"
//   anchor = (module) Translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: `"origin"`
//   spin = (module) Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
//   orient = (module) Vector to rotate top toward, after spin. See [orient](attachments.scad#subsection-orient).  Default: `UP`
//   atype = (module) Select "hull" or "intersect" anchor type.  Default: "hull"
// Example(3D): Quadratic B-spline surface
//   patch = [
//       [[-50, 50,  0], [-16, 50,  20], [ 16, 50,  20], [50, 50,  0]],
//       [[-50, 16, 20], [-16, 16,  40], [ 16, 16,  40], [50, 16, 20]],
//       [[-50,-16, 20], [-16,-16,  40], [ 16,-16,  40], [50,-16, 20]],
//       [[-50,-50,  0], [-16,-50,  20], [ 16,-50,  20], [50,-50,  0]],
//   ];
//   vnf = nurbs_vnf(patch, 2);
//   vnf_polyhedron(vnf);
// Example(3D): Cubic B-spline surface
//   patch = [
//       [[-50, 50,  0], [-16, 50,  20], [ 16, 50,  20], [50, 50,  0]],
//       [[-50, 16, 20], [-16, 16,  40], [ 16, 16,  40], [50, 16, 20]],
//       [[-50,-16, 20], [-16,-16,  40], [ 16,-16,  40], [50,-16, 20]],
//       [[-50,-50,  0], [-16,-50,  20], [ 16,-50,  20], [50,-50,  0]],
//   ];
//   vnf = nurbs_vnf(patch, 3);
//   vnf_polyhedron(vnf); 
// Example(3D): Cubic B-spline surface, closed in one direction
//   patch = [
//       [[-50, 50,  0], [-16, 50,  20], [ 16, 50,  20], [50, 50,  0]],
//       [[-50, 16, 20], [-16, 16,  40], [ 16, 16,  40], [50, 16, 20]],
//       [[-50,-16, 20], [-16,-16,  40], [ 16,-16,  40], [50,-16, 20]],
//       [[-50,-50,  0], [-16,-50,  20], [ 16,-50,  20], [50,-50,  0]],
//   ];
//   vnf = nurbs_vnf(patch, 3, type=["closed","clamped"]);
//   vnf_polyhedron(vnf); 
// Example(3D): B-spline surface cubic in one direction, quadratic in the other
//   patch = [
//       [[-50, 50,  0], [-16, 50,  20], [ 16, 50,  20], [50, 50,  0]],
//       [[-50, 16, 20], [-16, 16,  40], [ 16, 16,  40], [50, 16, 20]],
//       [[-50,-16, 20], [-16,-16,  40], [ 16,-16,  40], [50,-16, 20]],
//       [[-50,-50,  0], [-16,-50,  20], [ 16,-50,  20], [50,-50,  0]],
//   ];
//   vnf = nurbs_vnf(patch, [3,2],type=["closed","clamped"]);
//   vnf_polyhedron(vnf); 
// Example(3D): The sphere can be represented using NURBS
//   patch = [
//             [[0,0,1], [0,0,1], [0,0,1],  [0,0,1],  [0,0,1],    [0,0,1],  [0,0,1]],
//             [[2,0,1], [2,4,1], [-2,4,1], [-2,0,1], [-2,-4,1],  [2,-4,1], [2,0,1]],
//             [[2,0,-1],[2,4,-1],[-2,4,-1],[-2,0,-1],[-2,-4,-1], [2,-4,-1],[2,0,-1]],
//             [[0,0,-1],[0,0,-1],[0,0,-1], [0,0,-1], [0,0,-1],   [0,0,-1], [0,0,-1]]
//           ];
//   weights = [
//              [9,3,3,9,3,3,9],
//              [3,1,1,3,1,1,3],
//              [3,1,1,3,1,1,3],
//              [9,3,3,9,3,3,9],
//             ]/9;
//   vknots = [0, 1/2, 1/2, 1/2, 1];               
//   vnf = nurbs_vnf(patch, 3,weights=weights, knots=[undef,vknots]);
//   vnf_polyhedron(vnf);    
function nurbs_vnf(patch, degree, splinesteps=16, weights, type="clamped", mult, knots, style="default", reverse=false, triangulate=false, caps,cap1,cap2) =
   is_list(patch) && _valid_surface_type(patch[0]) ?
      assert(len(patch)>=6, "NURBS parameter list is invalid")
      assert(num_defined([degree,mult,weights,knots])==0,
              "Cannot give degree, mult, weights or knots when you provide a NURBS parameter list")
      nurbs_vnf(patch[2], patch[1], splinesteps, patch[5], patch[0], knots=patch[3], mult=patch[4], style=style,caps=caps,cap1=cap1,cap2=cap2,
                                                               reverse=reverse, triangulate=triangulate)
 : assert(is_nurbs_patch(patch),"Input patch is not a rectangular array of points")
   assert(_valid_surface_type(type), "type must be one of or a list of two of: \"closed\", \"clamped\" and \"open\"")
   let(havecaps = num_true([caps,cap1,cap2])>0)
   assert(!havecaps || type==["clamped","closed"] || type==["closed","clamped"],
                    "Surface must be [\"closed\",\"clamped\"] or [\"clamped\",\"closed\"] for caps to be created")
   let(
        type = force_list(type,2),
        havecaps = num_true([caps,cap1,cap2])>0,
        flip = havecaps && type[0]=="closed",
        pts = nurbs_patch_points(patch=patch, degree=degree, splinesteps=splinesteps, type=type, mult=mult, knots=knots, weights=weights),
        tpts = flip ? (transpose(pts)) : pts
   )
   vnf_vertex_array(tpts, style=style, row_wrap=type[flip?1:0]=="closed", col_wrap=type[flip?0:1]=="closed",reverse=flip ? !reverse : reverse,triangulate=triangulate,
                    caps=caps,cap1=cap1,cap2=cap2);


function _valid_surface_type(type) =
    in_list(type,["closed","clamped","open"]) ? true
  : !is_list(type) || len(type)!=2 ? false
  : _valid_surface_type(type[0]) && _valid_surface_type(type[1]);
  


module nurbs_vnf(patch, degree, splinesteps=16, weights, type="clamped", mult, knots, style="default", reverse=false, triangulate=false,
                 convexity=2, cp="centroid", anchor="origin", spin=0, orient=UP, atype="hull", caps, cap1, cap2) 
{
   if (is_list(patch) && _valid_surface_type(patch[0])){
       assert(len(patch)>=6, "NURBS parameter list is invalid");
       assert(num_defined([degree,mult,weights,knots])==0,
              "Cannot give degree, mult, weights or knots when you provide a NURBS parameter list");
       nurbs_vnf(patch[2], patch[1], splinesteps, patch[5], patch[0], mult=patch[4], knots=patch[3], style=style, reverse=reverse, triangulate=triangulate,
                 convexity=convexity, cp=cp, anchor=anchor, spin=spin, orient=orient, atype=atype, caps=caps, cap1=cap1, cap2=cap2) children();
   }
   else {
       type = force_list(type,2);
       havecaps = num_true([caps,cap1,cap2])>0;
       dummy = 
               assert(is_nurbs_patch(patch),"Input patch is not a rectangular array of points")
               assert(_valid_surface_type(type), "type must be one of or a list of two of: \"closed\", \"clamped\" and \"open\"")
               assert(!havecaps || type==["clamped","closed"] || type==["closed","clamped"],
                      "Surface must be [\"closed\",\"clamped\"] or [\"clamped\",\"closed\"] for caps to be created");
       flip = havecaps && type[0]=="closed";
       pts = nurbs_patch_points(patch=patch, degree=degree, splinesteps=splinesteps, type=type, mult=mult, knots=knots, weights=weights);
       tpts = flip ? (transpose(pts)) : pts;
       vnf_vertex_array(tpts, style=style, row_wrap=type[flip?1:0]=="closed", col_wrap=type[flip?0:1]=="closed", reverse=flip ? !reverse : reverse, triangulate=triangulate, cp=cp,
                        convexity=convexity, anchor=anchor, spin=spin, orient=orient, atype=atype, caps=caps, cap1=cap1, cap2=cap2) children();
   }
}


// Function: nurbs_sheet()
// Synopsis: Creates a thin sheet from a NURBS patch by offsetting along the patch normals.
// SynTags: VNF
// Topics: NURBS Patches
// See Also: nurbs_normals(), nurbs_patch_points(), nurbs_vnf(), vnf_sheet()
// Usage:
//   vnf = nurbs_sheet(delta, patch, degree, [splinesteps=], [edge=], [style=], [weights=], [type=], [mult=], [knots=]);
// Description:
//   Constructs a thin sheet from a NURBS patch by offsetting the patch along its normal vectors, similar
//   to bezier_sheet() for bezier patches.  The `delta` parameter is a 2-vector specifying the two offset
//   distances for the surfaces that form the final sheet.  Positive values offset the patch from its
//   "exterior" side, negative values from its "interior" side, so `delta=[0,-thickness]` leaves the
//   original surface unchanged on the outside of the result.  The offsets must be small enough that no
//   points cross each other when the offset is computed, because crossings result in invalid geometry
//   and rendering errors that may not appear until you add other objects to your model.
//   **It is your responsibility to avoid invalid geometry!**
//   .
//   Unlike bezier patches, NURBS surfaces can contain creases (knots with multiplicity equal to the
//   degree, including those produced by `row_edges=`/`col_edges=` in {{nurbs_interp_surface()}}), where
//   the surface normal is not unique and a plain normal offset would leave a gap (or an overlap) along
//   the crease.  The `edge` parameter selects how the offset surface is joined across creases:
//   - `edge="chamfer"` (default) — the two one-sided offset surfaces along a crease are connected with a flat
//     strip, beveling the offset edge.  This is the simplest and most robust treatment.  Where two
//     creases cross, the corner is closed with a single flat facet.
//   - `edge="sharp"` — the offset preserves the sharp crease, like `delta=` with sharp corners
//     in {{offset()}}: each point on a crease is offset along the miter direction that keeps it at the
//     correct offset distance from the surface on every side of the crease.  Where two creases cross,
//     the corner point is placed at the best-fit (least-squares) miter of all sector normals.  Note that
//     just as with sharp corners in offset(), the miter distance grows without bound as a crease
//     approaches a fold-back, so very sharp creases produce long spikes.
//   - `edge="round"` — the gap along a crease is filled with a circular arc of radius equal to the
//     offset distance, centered on the crease; the number of segments is determined by $fn (if set)
//     or calculated from $fa (similar to how OpenSCAD generates circle segments); crease crossings are closed
//     with a spherically blended corner patch.
//   .
//   Creases are detected from the computed sector normals of {{nurbs_normals()}}, not from the knot
//   vector alone, so a surface that is geometrically smooth across a repeated knot is treated as smooth,
//   and points where a crease flattens out (for example where it runs into a straight patch boundary)
//   join without extra geometry.  Chamfer and round treatments apply to the concave side of a crease as
//   well, where they produce a small inverted bevel; keep offsets small relative to the crease geometry
//   to avoid self-intersection there.
//   .
//   The patch may be given as a control-point grid with the usual NURBS parameters, or as a NURBS
//   parameter list such as the output of {{nurbs_interp_surface()}}.  Closed surfaces are
//   supported: the sheet wraps around closed directions and flat edges are created only along
//   clamped or open edges.  Surfaces with degenerate points (zero tangents, e.g. an edge collapsed to a
//   point) cannot be offset and produce an error.
//   .
//   **Capping open ends:** {{nurbs_sheet()}} cannot offset surfaces with degenerate rows, which {{nurbs_interp_surface()}} uses
//   with its `caps` parameter to create automatic caps. To cap the open ends of a sheet, create the sheet without degenerate rows,
//   then manually add boundary caps by extracting the boundary points with {{nurbs_patch_points()}} at `u=[0]` or `u=[1]`, forming
//   them into faces with {{vnf_vertex_array()}}, and joining them using {{vnf_join()}}. See the "Creating a capped sheet" example below.
//   .
// Arguments:
//   delta = a 2-vector specifying two different offsets from the patch, in any order.  Positive values offset toward the patch "exterior" side, negative values toward the "interior" side.
//   patch = rectangular list of 3D control points, or a NURBS parameter list
//   degree = a scalar or 2-vector giving the degree of the NURBS in the two directions
//   ---
//   splinesteps = a scalar or 2-vector giving the number of segments between each knot in the two directions.  Default: 16
//   edge = crease treatment, one of "sharp", "chamfer" or "round".  Default: "chamfer"
//   style = {{vnf_vertex_array()}} style to use.  Default: "default"
//   weights = a matrix whose size corresponds to `patch` giving the weight at each control point.  Default: all 1
//   type = a single string or pair of strings giving the NURBS type, where each entry is one of "clamped", "open" or "closed".  Default: "clamped"
//   mult = a single list or pair of lists giving the knot multiplicity in the two directions.  Default: all 1
//   knots = a single list or pair of lists giving the knot vector in each of the two directions.  Default: uniform
// Example(3D): A sheet from a smooth patch.  With `delta=[0,-10]` the original surface is unchanged on top.
//   patch = [
//       [[-50, 50,  0], [-16, 50,  20], [ 16, 50,  20], [50, 50,  0]],
//       [[-50, 16, 20], [-16, 16,  40], [ 16, 16,  40], [50, 16, 20]],
//       [[-50,-16, 20], [-16,-16,  40], [ 16,-16,  40], [50,-16, 20]],
//       [[-50,-50,  0], [-16,-50,  20], [ 16,-50,  20], [50,-50,  0]],
//   ];
//   color("lime") nurbs_vnf(patch, 3);
//   vnf_polyhedron(nurbs_sheet([0,-10], patch, 3));
// Example(3D): A sheet with chamfer crease treatment (the default).  The two one-sided offset surfaces along creases are connected with a flat strip, beveling the offset edge.
//   surface = [
//     [[-50, 50, 0], [-30, 50,  0], [ 0, 50, 25], [30, 50,  0], [50, 50, 0]],
//     [[-50, 25, 0], [-30, 25, 10], [ 0, 25, 30], [30, 25, 10], [50, 25, 0]],
//     [[-50,  0,25], [-30,  0, 30], [ 0,  0, 50], [30,  0, 30], [50,  0,25]],
//     [[-50,-25, 0], [-30,-25, 10], [ 0,-25, 30], [30,-25, 10], [50,-25, 0]],
//     [[-50,-50, 0], [-30,-50,  0], [ 0,-50, 25], [30,-50,  0], [50,-50, 0]],
//   ];
//   S = nurbs_interp_surface(surface, 3, row_edges=2, col_edges=2);
//   vnf_polyhedron(nurbs_sheet([-8,0], S, splinesteps=8, edge="chamfer"));
// Example(3D): A sheet with sharp crease treatment.  The surface has creases in both directions and the sheet is offset upward, toward the convex side of the ridges, so the sharp crease treatment is visible along the offset ridge lines.
//   surface = [
//     [[-50, 50, 0], [-30, 50,  0], [ 0, 50, 25], [30, 50,  0], [50, 50, 0]],
//     [[-50, 25, 0], [-30, 25, 10], [ 0, 25, 30], [30, 25, 10], [50, 25, 0]],
//     [[-50,  0,25], [-30,  0, 30], [ 0,  0, 50], [30,  0, 30], [50,  0,25]],
//     [[-50,-25, 0], [-30,-25, 10], [ 0,-25, 30], [30,-25, 10], [50,-25, 0]],
//     [[-50,-50, 0], [-30,-50,  0], [ 0,-50, 25], [30,-50,  0], [50,-50, 0]],
//   ];
//   S = nurbs_interp_surface(surface, 3, row_edges=2, col_edges=2);
//   vnf_polyhedron(nurbs_sheet([-8,0], S, splinesteps=8, edge="sharp"));
// Example(3D): A sheet with round crease treatment.  The gap along a crease is filled with a circular arc, creating smooth rounded ridges.
//   surface = [
//     [[-50, 50, 0], [-30, 50,  0], [ 0, 50, 25], [30, 50,  0], [50, 50, 0]],
//     [[-50, 25, 0], [-30, 25, 10], [ 0, 25, 30], [30, 25, 10], [50, 25, 0]],
//     [[-50,  0,25], [-30,  0, 30], [ 0,  0, 50], [30,  0, 30], [50,  0,25]],
//     [[-50,-25, 0], [-30,-25, 10], [ 0,-25, 30], [30,-25, 10], [50,-25, 0]],
//     [[-50,-50, 0], [-30,-50,  0], [ 0,-50, 25], [30,-50,  0], [50,-50, 0]],
//   ];
//   S = nurbs_interp_surface(surface, 3, row_edges=2, col_edges=2);
//   vnf_polyhedron(nurbs_sheet([-8,0], S, splinesteps=8, edge="round"));
// Example(3D): A cylindrical sheet closed in one direction (the u-direction).  The v-direction is clamped, so flat edges appear at the v ends.
//   patch = [
//       [[30, 0, -25], [21, 21, -25], [0, 30, -25], [-21, 21, -25], [-30, 0, -25], [30, 0, -25]],
//       [[30, 0, 0], [21, 21, 0], [0, 30, 0], [-21, 21, 0], [-30, 0, 0], [30, 0, 0]],
//       [[30, 0, 25], [21, 21, 25], [0, 30, 25], [-21, 21, 25], [-30, 0, 25], [30, 0, 25]],
//   ];
//   vnf_polyhedron(nurbs_sheet([0, -3], patch, 2, type=["closed", "clamped"]));
// Example(3D,Med,VPR=[60,0,12],VPT=[0,10,3],VPD=175): A nurbs_sheet created from a rotated star cross-section surface closed in one direction, with the bottom capped. The cap is created by duplicating the {{nurbs_curve()}} used by {{nurbs_interp_surface()}} and sweeping it to the sheet thickness using {{linear_sweep()}}. Note: {{nurbs_sheet()}} uses the function form of {{nurbs_interp_surface()}} and therefore cannot offset surfaces with degenerate rows (where all control points are identical).
//   thickness = 3;
//   star_pts = star(or=25, ir=21, n=7);
//   surface = [ for(i=[0:4]) zrot(i*10,path3d(star_pts,i*5)), ];
//   S = nurbs_interp_surface(surface, 3, col_wrap=true);
//   sheet = nurbs_sheet([0, -thickness], S);
//   star_region = [nurbs_curve(nurbs_interp(star_pts, 3, closed=true))];
//   cap = linear_sweep(star_region, thickness, anchor=BOT);
//   vnf_polyhedron(vnf_join([sheet, cap]));

// Function&Module: nurbs_interp_surface()
// Synopsis: Returns a NURBS surface that passes through a grid of 3D data points.
// SynTags: Geom
// Topics: NURBS Surfaces, Interpolation
// See Also: nurbs_vnf(), nurbs_interp()
//
// Usage: As a function, returns a NURBS parameter list:
//   nurbs_param = nurbs_interp_surface(points, degree, [method=], [row_wrap=], [col_wrap=], [normal1=], [normal2=], [flat_edges=], [flat_end1=], [flat_end2=], [row_edges=], [col_edges=], [extra_pts=], [smooth=], [first_row_deriv=], [last_row_deriv=], [first_col_deriv=], [last_col_deriv=]);
// Usage: As a module, renders the surface directly:
//   nurbs_interp_surface(points, degree, [splinesteps=], [row_wrap=], [col_wrap=], [method=], [extra_pts=], [smooth=], ...) CHILDREN;
// Description:
//   Finds the control points and knot vectors for a NURBS surface of the specified degree that passes
//   exactly through every data point in a grid of 3D points.  The result has
//   uniform weights but non-uniform knots so it is actually a non-uniform B-spline.
//   When called as a function, the return value is a NURBS parameter list
//   `[type, degree, ctrl_grid, knots, undef, undef, uv]` that can be passed
//   directly to `{{nurbs_vnf()}}`.  The extra return value `uv`,
//   described in detail below, enables you to locate your input points in the computed spline
//   When called as a module, renders the NURBS surface as geometry.
//   .
//   Several of the parameters that correspond to parameters for {{nurbs_interp()}} 
//   can be given as either a scalar or 2-vector.  When you give a 2-vector the
//   first value applies along the first index of your point data, i.e. from row
//   to row, or along columns.  The second value applies along the second index,
//   i.e. within rows.  
//   .
//   Setting `row_wrap=true` smoothly connects the first and last rows in a loop,  
//   and `col_wrap=true` smoothly joins the first and last columns.  Both false (the default) gives a
//   surface with four edges.  One true gives a tube; both true gives a torus.
//   A tube by itself is not a valid closed manifold in OpenSCAD; you can make it valid by adding caps or
//   you can close it into a ball by specifying degenerate edges where the entire edge collapses to
//   one identical point. 
//   .
//   **Boundary constraints**
//   .
//   Flat boundary (`row_wrap=false, col_wrap=false`) — `flat_edges=`.  Applies when
//   all four surface edges are coplanar.  Set `flat_edges` to a 4-element list
//   `[first_row, last_row, first_col, last_col]`; each entry is a scalar or per-point list
//   giving the derivative scale for that edge (`undef` leaves the edge unconstrained).
//   `flat_edges=s` expands to `[s,s,s,s]`.  A positive value flares the surface
//   outward from the edge; negative turns it inward.
//   .
//   End normals (one of `row_wrap`/`col_wrap` true, the other false) — `normal1=` and
//   `normal2=`.  Apply when the specified boundary edge is degenerate (all points
//   identical, e.g. a cone tip).  The surface is constrained to be normal to the given
//   vector at that edge.  The vector magnitude controls how broadly the surface spreads.
//   .
//   Flat ends (one of `row_wrap`/`col_wrap` true, the other false) — `flat_end1=` and
//   `flat_end2=`.  Apply when the specified boundary edge is coplanar and non-degenerate.
//   Constrains the derivative to lie in the plane of the edge.  Positive points inward
//   (smooth cap attachment); negative flares outward.  Scalar or per-point list.
//   .
//   **Advanced boundary derivatives** — `first_row_deriv=`, `last_row_deriv=`,
//   `first_col_deriv=`, and `last_col_deriv=` enforce specific first partial derivatives
//   along the four boundary edges.  Each accepts a single vector (applied to every
//   point on the edge) or a list of vectors (one per point).  Vectors are scaled by
//   total chord length, so a unit vector matches the parameterization speed.  These
//   require `row_wrap=false` (for row derivs) or `col_wrap=false` (for col derivs).
//   .
//   Use with care: the solver enforces derivatives exactly at data points but the
//   surface may wander between them.  The basic constraints above apply in special cases where the geometry guarantees
//   well-defined behavior along an entire edge, including the points in between data points.
//   When both row and column boundary derivatives are
//   active, the cross-derivative $\partial^2 S/\partial u \partial v$ is assumed to be zero at corners.
//   .
//   **Edges** — `row_edges=` and `col_edges=` insert edges or creases across the surface.
//   Use `row_edges=` to specify the indices of rows that will be edges or creases,
//   and `col_edges=` to specify the indices of columns that will be edges or creases. 
//   For a non-wrapped direction, indices must be interior (not first or last).
//   If you place edges close together, the effective degree of a narrow patch between
//   edges may be reduced.  These patches are assembled into a single NURBS so this
//   process is transparent to the user.  
//   .
//   **Extra control points** (`extra_pts=`, `smooth=`) — By default the solver uses
//   exactly the number of control points needed to satisfy the constraints, which
//   gives a unique solution that may be badly behaved.  Specifying `extra points=`
//   and optionally `smooth=`, works the same way as in 
//   for {{nurbs_interp()}}.  Both parameters can be scalars or 2-vectors to
//   provide different values along the two directions.  
//   .
//   **Locating points in the spline** — In order to locate your original data
//   points in the spline you need the `u` and `v` nurbs parameter values that you
//   can pass to {{nurbs_patch_points()}}.  The last return value `uv` gives these:
//   `uv[0][j]` is the u parameter for row `j` and `uv[1][k]` is the v parameter
//   for column `k`, so the point `points[j][k]` lies at `(uv[0][j], uv[1][k])`
//   in NURBS parameter space.
//   .
//   **Smoothness** — The smoothness of B-splines is determined by the
//   degree.  If you request a degree p spline then it will be $C^{p-1}$ at
//   knot points and $C^\infty$ everywhere else.  If you request edges then
//   these are points where the surface is not differentiable; edges may
//   also divide the surface into smaller regions that lack sufficient points
//   to support an interpolation of your requested degree: a degree p interpolation
//   requires p+1 points.  In this case, the interpolation is performed at a lower
//   degree and elevated, which means it will be less smooth at knots.
// Arguments:
//   points = Rectangular grid of 3D data points
//   degree = scalar or 2-vector giving the degree of the B-spline in the two directions.
//   splinesteps  = (module) Scalar or 2-vector giving the number of segments between each knot in the two directions.  Default: 16
//   ---
//   method    = Parameterization method: `"length"`, `"centripetal"`, `"dynamic"`, `"foley"`, or `"fang"`.  Default: `"centripetal"`
//   row_wrap  = If true, smoothly connect the first row to the last row.  Default: false
//   col_wrap  = If true, smoothly connect the first column to the last column.  Default: false
//   extra_pts = Scalar or 2-vector giving the number of extra points in the two directions.  Default: `0`
//   smooth    = Scalar or 2-vector giving the smoothness metric for extra points in the two directions: `1` (min polygon length), `2` (min bending), `3` (min bending energy).   Default: `3`
//   flat_edges = Nonzero scalar `s` (expands to `[s,s,s,s]`) or 4-element list `[first_row, last_row, first_col, last_col]` of derivative scales at the four coplanar boundary edges.  Each entry is a nonzero scalar, a per-point list of nonzero scalars, or `undef` (leaves that edge unconstrained).  Zero is not permitted.  Requires `row_wrap=false, col_wrap=false`.
//   normal1   = Surface normal at the first degenerate boundary edge (mixed wrap surface only). 
//   normal2   = Surface normal at the second degenerate boundary edge (mixed wrap surface only).
//   flat_end1 = Inward derivative scale at the first coplanar non-degenerate boundary edge (mixed wrap surface).  Scalar or per-point list. 
//   flat_end2 = Inward derivative scale at the second coplanar non-degenerate boundary edge (mixed wrap surface).  Scalar or per-point list.
//   row_edges   = Row indices (or index) of rows that are treated as edges or creases.  
//   col_edges   = Column indices (or index) of columns that are treated as edges or creases
//   first_row_deriv = $\partial S/\partial u$ constraint along u=0 (first row).  Single vector or list of vectors (one per column).  Requires `row_wrap=false`.  
//   last_row_deriv  = $\partial S/\partial u$ constraint along u=1 (last row).  Single vector or list of vectors (one per column).  Requires `row_wrap=false`.  
//   first_col_deriv = $\partial S/\partial v$ constraint along v=0 (first column).  Single vector or list of vectors (one per row).  Requires `col_wrap=false`. 
//   last_col_deriv  = $\partial S/\partial v$ constraint along v=1 (last column).  Single vector or list of vectors (one per row).  Requires `col_wrap=false`.  
//   data_size    = (module) Radius of data-point markers; 0 suppresses markers.  Default: 0
//   data_color   = (module) Color for data-point markers.  Default: `"red"`
//   style        = (module) Triangulation style passed to `vnf_vertex_array()`.  Default: `"default"`
//   reverse      = (module) If true, reverses face normals.  Default: false
//   triangulate  = (module) If true, triangulates all quads.  Default: false
//   caps         = (module) Cap both open boundary edges (mixed wrap only).  Default: false
//   cap1         = (module) Cap the first open boundary edge.  
//   cap2         = (module) Cap the second open boundary edge. 
//   cp = (module) Centerpoint for determining intersection anchors or centering the shape.  Determines the base of the anchor vector.  Can be "centroid", "mean", "box" or a 3D point.  Default: "centroid"
//   anchor = (module) Translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: `"origin"`
//   spin = (module) Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
//   orient = (module) Vector to rotate top toward, after spin. See [orient](attachments.scad#subsection-orient).  Default: `UP`
//   atype = (module) Select "hull" or "intersect" anchor type.  Default: "hull"
//
// Example(3D): Basic surface interpolation
//   // A 4x5 grid of 3D data points produces a smooth interpolating surface.
//   data = [
//       [[-50, 50,  0], [-16, 50,  20], [ 16, 50,  10], [50, 50,  0], [80, 50,  5]],
//       [[-50, 16, 20], [-16, 16,  40], [ 16, 16,  30], [50, 16, 20], [80, 16, 10]],
//       [[-50,-16, 20], [-16,-16,  35], [ 16,-16,  40], [50,-16, 15], [80,-16, 25]],
//       [[-50,-50,  0], [-16,-50,  10], [ 16,-50,  20], [50,-50,  0], [80,-50,  5]],
//   ];
//   nurbs_interp_surface(data, 3, splinesteps=8);
//
// Example(3D): Different degrees per direction
//   // Quadratic in u (rows), cubic in v (columns).
//   data = [
//       for (u = [-40:20:40])
//           [for (v = [-40:20:40])
//               [v, u, 15*sin(u*3)*cos(v*3)]]
//   ];
//   nurbs_interp_surface(data, [2,3], splinesteps=8);
//
// Example(3D): Low-level surface access - nurbs_interp_surface() returns a BOSL2 NURBS parameter list compatible with nurbs_vnf(), debug_nurbs(), etc.
//   data = [
//       [[-30,30,0], [0,30,20], [30,30,0]],
//       [[-30, 0,10],[0, 0,30], [30, 0,10]],
//       [[-30,-30,0],[0,-30,15],[30,-30,0]],
//   ];
//   result = nurbs_interp_surface(data, 2);
//   vnf = nurbs_vnf(result, splinesteps=12);
//   vnf_polyhedron(vnf);
//   color("red")
//       for (row = data) for (pt = row)
//           translate(pt) sphere(r=1, $fn=16);
//
// Example(3D,VPD=320,VPT=[8,10,13]): Basic surface interpolation with flat edges.  flat_edges creates derivatives in the plane defined by the four edges, which must be coplanar, and that this would make the shape mate to a plane.
//   surface = [
//   [[-50, 50, 0], [-16, 50,  0], [ 16, 50,  0], [50, 50,  0], [80, 50, 0]],
//   [[-50, 25, 0], [-16, 25, 40], [ 16, 25, 30], [50, 25, 20], [80, 25, 0]],
//   [[-50,  0, 0], [-16,  0, 40], [ 16,  0, 30], [50,  0, 30], [80,  0, 0]],
//   [[-50,-25, 0], [-16,-25, 35], [ 16,-25, 40], [50,-25, 15], [80,-25, 0]],
//   [[-50,-50, 0], [-16,-50,  0], [ 16,-50,  0], [50,-50,  0], [80,-50, 0]],
//   ];
//   nurbs_interp_surface(surface,3, flat_edges = 1);
//
// Example(3D,VPD=400,VPT=[8,10,13]): Flat edges enables the NURBS surface to mate smoothly with the top surface of a cuboid.
//   surface = [
//   [[-50, 50, 0], [-16, 50,  0], [ 16, 50,  0], [50, 50,  0], [80, 50, 0]],
//   [[-50, 25, 0], [-16, 25, 40], [ 16, 25, 30], [50, 25, 20], [80, 25, 0]],
//   [[-50,  0, 0], [-16,  0, 40], [ 16,  0, 30], [50,  0, 30], [80,  0, 0]],
//   [[-50,-25, 0], [-16,-25, 35], [ 16,-25, 40], [50,-25, 15], [80,-25, 0]],
//   [[-50,-50, 0], [-16,-50,  0], [ 16,-50,  0], [50,-50,  0], [80,-50, 0]],
//   ];
//   color_this("skyblue")cuboid([160,130,20])
//      align(TOP) nurbs_interp_surface(surface,3, flat_edges = 1);   
//
// Example(3D,VPD=320,VPT=[8,10,13]): Different derivatives for each edge.
//   // Edge specification is [first row, last row, first col, last col] 
//   surface = [
//   [[-50, 50, 0], [-16, 50,  0], [ 16, 50,  0], [50, 50,  0], [80, 50, 0]],
//   [[-50, 25, 0], [-16, 25, 40], [ 16, 25, 30], [50, 25, 20], [80, 25, 0]],
//   [[-50,  0, 0], [-16,  0, 40], [ 16,  0, 30], [50,  0, 30], [80,  0, 0]],
//   [[-50,-25, 0], [-16,-25, 35], [ 16,-25, 40], [50,-25, 15], [80,-25, 0]],
//   [[-50,-50, 0], [-16,-50,  0], [ 16,-50,  0], [50,-50,  0], [80,-50, 0]],
//   ];
//   nurbs_interp_surface(surface,3, flat_edges = [1,0.5,2,1]);
//
// Example(3D,VPD=320,VPT=[8,10,13]): Setting a different derivative for each point along an edge.
//   // Edge specification is [first row, last row, first col, last col] 
//   surface = [
//   [[-50, 50, 0], [-16, 50,  0], [ 16, 50,  0], [50, 50,  0], [80, 50, 0]],
//   [[-50, 25, 0], [-16, 25, 40], [ 16, 25, 30], [50, 25, 20], [80, 25, 0]],
//   [[-50,  0, 0], [-16,  0, 40], [ 16,  0, 30], [50,  0, 30], [80,  0, 0]],
//   [[-50,-25, 0], [-16,-25, 35], [ 16,-25, 40], [50,-25, 15], [80,-25, 0]],
//   [[-50,-50, 0], [-16,-50,  0], [ 16,-50,  0], [50,-50,  0], [80,-50, 0]],
//   ];
//   nurbs_interp_surface(surface,3, flat_edges = [1,[0.5,1,4,1,0.5],1,1]);
//
// Example(3D,VPD=320,VPT=[8,10,13]): Setting an edge to undef leaves it unconstrained.
//   surface = [
//   [[-50, 50, 0], [-16, 50,  0], [ 16, 50,  0], [50, 50,  0], [80, 50, 0]],
//   [[-50, 25, 0], [-16, 25, 40], [ 16, 25, 30], [50, 25, 20], [80, 25, 0]],
//   [[-50,  0, 0], [-16,  0, 40], [ 16,  0, 30], [50,  0, 30], [80,  0, 0]],
//   [[-50,-25, 0], [-16,-25, 35], [ 16,-25, 40], [50,-25, 15], [80,-25, 0]],
//   [[-50,-50, 0], [-16,-50,  0], [ 16,-50,  0], [50,-50,  0], [80,-50, 0]],
//   ];
//   nurbs_interp_surface(surface,3, flat_edges = [undef,undef,1,1]);
//
// Example(3D,VPD=320,VPT=[8,10,13]):Constraining only row edges.
//   surface = [
//   [[-50, 50, 0], [-16, 50,  0], [ 16, 50,  0], [50, 50,  0], [80, 50, 0]],
//   [[-50, 25, 0], [-16, 25, 40], [ 16, 25, 30], [50, 25, 20], [80, 25, 0]],
//   [[-50,  0, 0], [-16,  0, 40], [ 16,  0, 30], [50,  0, 30], [80,  0, 0]],
//   [[-50,-25, 0], [-16,-25, 35], [ 16,-25, 40], [50,-25, 15], [80,-25, 0]],
//   [[-50,-50, 0], [-16,-50,  0], [ 16,-50,  0], [50,-50,  0], [80,-50, 0]],
//   ];
//   nurbs_interp_surface(surface,3, flat_edges = [1,1,undef,undef]);
//
// Example(3D,VPD=320,VPT=[8,10,13]): Individual constraints for each point on last row
//   surface = [
//   [[-50, 50, 0], [-16, 50,  0], [ 16, 50,  0], [50, 50,  0], [80, 50, 0]],
//   [[-50, 25, 0], [-16, 25, 40], [ 16, 25, 30], [50, 25, 20], [80, 25, 0]],
//   [[-50,  0, 0], [-16,  0, 40], [ 16,  0, 30], [50,  0, 30], [80,  0, 0]],
//   [[-50,-25, 0], [-16,-25, 35], [ 16,-25, 40], [50,-25, 15], [80,-25, 0]],
//   [[-50,-50, 0], [-16,-50,  0], [ 16,-50,  0], [50,-50,  0], [80,-50, 0]],
//   ];
//   nurbs_interp_surface(surface,3, flat_edges = [undef,[3,2,4,2,3],undef,undef]);
//
// Example(3D,VPD=320,VPT=[8,10,13],VPR=[70,1,10]): Corner seam in column 2
//   surface = [
//   [[-50, 50, 0], [-16, 50,  0], [ 16, 50,  0], [50, 50,  0], [80, 50, 0]],
//   [[-50, 25, 0], [-16, 25, 40], [ 16, 25, 30], [50, 25, 20], [80, 25, 0]],
//   [[-50,  0, 0], [-16,  0, 40], [ 16,  0, 30], [50,  0, 30], [80,  0, 0]],
//   [[-50,-25, 0], [-16,-25, 35], [ 16,-25, 40], [50,-25, 15], [80,-25, 0]],
//   [[-50,-50, 0], [-16,-50,  0], [ 16,-50,  0], [50,-50,  0], [80,-50, 0]],
//   ];
//   nurbs_interp_surface(surface,3, col_edges = 2);
//
// Example(3D,VPD=320,VPT=[8,10,13],VPR=[72,1,62]): Corner seam in row 2
//   surface = [
//   [[-50, 50, 0], [-16, 50,  0], [ 16, 50,  0], [50, 50,  0], [80, 50, 0]],
//   [[-50, 25, 0], [-16, 25, 40], [ 16, 25, 30], [50, 25, 20], [80, 25, 0]],
//   [[-50,  0, 0], [-16,  0, 40], [ 16,  0, 30], [50,  0, 30], [80,  0, 0]],
//   [[-50,-25, 0], [-16,-25, 35], [ 16,-25, 40], [50,-25, 15], [80,-25, 0]],
//   [[-50,-50, 0], [-16,-50,  0], [ 16,-50,  0], [50,-50,  0], [80,-50, 0]],
//   ];
//   nurbs_interp_surface(surface,3, row_edges = 2);
//
//
// Example(3D,Med,VPR=[80,0,45],VPT=[0,0,30],VPD = 220): Rotated star cross section surface closed in one direction.
//   surface = [ for(i=[0:4]) zrot(i*15,path3d(star(or=15,ir=13, n=7),i*15)), ];
//   nurbs_interp_surface(surface, 3, col_wrap = true);
// 
// Example(3D,Med,VPR=[80,0,45],VPT=[0,0,30],VPD = 220): We can close the ends of mixed surfaces using caps.  
//   surface = [ for(i=[0:4]) zrot(i*15,path3d(star(or=15,ir=13, n=7),i*15)), ];
//   nurbs_interp_surface(surface, 3, col_wrap = true, caps = true);
//
// Example(3D,Med,VPR=[80,0,45],VPT=[0,0,30],VPD = 250): Instead of caps we can use degenerate end rows to close the shape.
//   surface = [ repeat([0,0,-15],14),
//      for(i=[0:4]) zrot(i*15,path3d(star(or=15,ir=13, n=7),i*15)),
//      repeat([0,0,5*15],14)
//   ];
//   nurbs_interp_surface(surface, 3, col_wrap = true);
//   
// Example(3D,Med,VPR=[80,0,45],VPT=[0,0,30],VPD = 250): Controlling the end shape with normals.
//   surface = [ repeat([0,0,-15],14),
//      for(i=[0:4]) zrot(i*15,path3d(star(or=15,ir=13, n=7),i*15)),
//      repeat([0,0,5*15],14)
//   ];
//   nurbs_interp_surface(surface, 3, col_wrap = true, normal1 = DOWN*4, normal2 = UP*2);
//   
// Example(3D,Med,VPR=[80,0,45],VPT=[0,0,30],VPD = 250): A more extreme example of controlling end shape with normals.
//   surface = [ repeat([0,0,-15],14),
//      for(i=[0:4]) zrot(i*15,path3d(star(or=15,ir=13, n=7),i*15)),
//      repeat([0,0,5*15],14)
//   ];
//   nurbs_interp_surface(surface, 3, col_wrap = true, normal1 = DOWN*4, normal2 = 5*UP+2*RIGHT);
//
// Example(3D,Med,VPR=[60,0,45],VPT=[0,0,10],VPD = 140): Setting both col_wrap and row_wrap to true, yields a torus.
//   surface = [
//     for(i=[0:8]) zrot(i*15,path3d(star(or=25,ir=22, n=11),i*2)),
//   ];
//   nurbs_interp_surface(surface, degree=3, col_wrap=true, row_wrap=true);
// 
// Example(3D,VPT=[10,-25,60],VPR=[100,0,30],VPD=425): A Mushroom
//    shape = [ repeat([0,0,-1],8),
//          for(i=[0:5]) path3d(regular_ngon(n = 8, side = 15),i*15),
//            path3d(regular_ngon(n = 8, side = 50), 5 * 15),
//            path3d(regular_ngon(n = 8, side = 55), 6.5 * 15),
//            repeat([0,0,9*15],8)
//            ];
//    nurbs_interp_surface(shape, 3, normal1 = DOWN, normal2 = UP*0.8, col_wrap = true, row_edges = 7);
// 
// Example(3D,Med,NoAxes,VPT=[0,0,75],VPR=[90,0,0],VPD=900): Controlling mushroom crown shape with normal2.
//   shape = [ repeat([0,0,-1],8),
//      for(i=[0:5]) path3d(regular_ngon(n = 8, side = 15),i*15),
//        path3d(regular_ngon(n = 8, side = 50), 5 * 15),
//        path3d(regular_ngon(n = 8, side = 55), 6.5 * 15),
//        repeat([0,0,9*15],8)
//        ];
//   for (i = [0.4:0.2:0.8]) {
//      right( i * 800 -480){
//          nurbs_interp_surface(shape, 3, normal1 = DOWN, normal2 = UP*i, col_wrap = true, row_edges = 7);
//          up(150) xrot(90) color("blue") text(str("UP * ",i), size = 14, anchor = CENTER);
//      }
//   }
//
// Example(3D,VPR=[80,0,40]): A 3d Heart Shape - Based on the 2d Shape from nurbs_interp() example 14.
//  data = [[0,10], [25,20], [30,0], [20,-15], [0,-30], [-20,-15], [-30,0], [-25,20]];
//  depth = function(x) 0.5 + sin(180 * x / 31) * 6;
//  heart_shape_2d = nurbs_curve(nurbs_interp(data, 3, closed = true,  
//    deriv = [NAN,polar_to_xy(1.1,-40),undef,undef,NAN,undef,undef,polar_to_xy(1.1,40)],
//    curvature = [undef,-0.06,undef,undef,undef,undef,undef,-0.06]));
//  points = [
//    for (i = [-31:2:31]) 
//       flatten(polygon_line_intersection(heart_shape_2d,[[i,25],[i,-30]])), 
//  ];
//  span = [
//    for (i = [0:len(points)-1]) 
//      abs(points[i][1].y-points[i][0].y),
//  ];
//  samples = 11; 
//  surface = [
//    repeat([-31.1,7,0], samples),
//    for (i = [0:len(points)-1]) 
//       move(points[i][0]-[0,span[i]/2], yrot(90, path3d(resample_path(ellipse([depth(i),span[i]/2]),samples),0))),
//    repeat([31.1,7,0], samples),
//  ];
//  xrot(90)
//  nurbs_interp_surface(surface,3, method = "foley", col_wrap = true, splinesteps = 3, extra_pts = 5, smooth = 1, normal1 = RIGHT/2, normal2 = LEFT/2);
//



// A clamped solve repeats both seam controls. Keep one and restore a periodic
// knot vector with degree-fold multiplicity at the crease. The preceding knot
// sets the period so the first active knot remains at zero.
function _crease_knots(k, degree) =
    [k[len(k)-2]-last(k), each repeat(k[0],degree), each slice(k,1,-2)];

// Derive flat tangents on the original ring, before the seam point is repeated.
function _crease_derivs(grid, rot, deriv, flat, end) =
    let(edge=end ? last(grid) : grid[0], ring=end ? select(grid,-2) : grid[1],
        values=is_undef(flat) ? deriv :
            assert(is_undef(deriv) || !any_defined(deriv), "flat end conflicts with boundary derivative")
            assert(is_num(flat) || len(flat)==len(edge), "wrong number of flat end scales")
            assert(_is_coplanar_pts(edge) && is_def(_pts_plane_normal(edge)),
                   "flat end requires a coplanar non-collinear boundary")
            (end ? 1 : -1)*_coplanar_inward_tangents(flat,edge,ring,periodic=true))
    is_undef(values) || is_vector(values) ? values :
    assert(len(values)==len(edge), "wrong number of boundary derivatives")
    [each list_rotate(values,rot),values[rot]];

function nurbs_interp_surface(points, degree, method="centripetal",
                              row_wrap=false, col_wrap=false,
                              first_row_deriv=undef, last_row_deriv=undef,
                              first_col_deriv=undef, last_col_deriv=undef,
                              normal1=undef, normal2=undef,
                              flat_end1=undef, flat_end2=undef,
                              flat_edges=undef,
                              row_edges=undef, col_edges=undef,
                              extra_pts=0, smooth=3) =
    // Preamble: extract shape/edge info needed for closed-direction dispatch.
    let(
        n_rows      = len(points),
        n_cols      = len(points[0]),
        ue_norm_pre = is_undef(row_edges) ? undef : force_list(row_edges),
        ve_norm_pre = is_undef(col_edges) ? undef : force_list(col_edges),
        has_ue_pre  = !is_undef(ue_norm_pre) && len(ue_norm_pre) > 0,
        has_ve_pre  = !is_undef(ve_norm_pre) && len(ve_norm_pre) > 0
    )
    // col_edges on a closed v-direction: rotate columns so the first crease column
    // becomes the v=0/v=1 boundary, append a copy at the end for the C0 seam,
    // then recurse with col_wrap=false.  Remaining crease indices are shifted
    // into the rotated coordinate system.
    assert(!row_wrap || !col_wrap || !any_defined([flat_end1,flat_end2]),
           "flat ends require exactly one wrapped direction")
    assert(!col_wrap || !has_ve_pre || !any_defined(concat(default(first_col_deriv,[]),default(last_col_deriv,[]))),
           "column derivatives require col_wrap=false")
    assert(!row_wrap || !has_ue_pre || !any_defined(concat(default(first_row_deriv,[]),default(last_row_deriv,[]))),
           "row derivatives require row_wrap=false")
    has_ve_pre && col_wrap ?
        let(
            ve_sorted  = sort(ve_norm_pre),
            rot        = ve_sorted[0],
            new_pts    = [for (row = points)
                              concat([for (l = [rot:1:n_cols-1]) row[l]],
                                     [for (l = [0:1:rot-1])      row[l]],
                                     [row[rot]])],
            adj_ve_raw = [for (i = [1:1:len(ve_sorted)-1])
                              let(j = (ve_sorted[i] - rot + n_cols) % n_cols)
                              if (j > 0) j],
            adj_ve     = len(adj_ve_raw) == 0 ? undef : adj_ve_raw
        )
        let(inner = nurbs_interp_surface(new_pts, degree, method=method,
                row_wrap=row_wrap, col_wrap=false,
                first_row_deriv=_crease_derivs(points,rot,first_row_deriv,flat_end1,false),
                last_row_deriv=_crease_derivs(points,rot,last_row_deriv,flat_end2,true),
                first_col_deriv=first_col_deriv, last_col_deriv=last_col_deriv,
                normal1=normal1, normal2=normal2,
                flat_edges=flat_edges,
                row_edges=row_edges, col_edges=adj_ve,
                extra_pts=extra_pts, smooth=smooth))
        [[inner[0][0],"closed"], inner[1], [for(row=inner[2]) list_head(row)],
         [inner[3][0],_crease_knots(inner[3][1],inner[1][1])], inner[4], inner[5],
         [inner[6][0],
          list_rotate(select(inner[6][1], 0, n_cols-1), -rot)]]
    // row_edges on a closed u-direction: rotate rows so the first crease row
    // becomes the u=0/u=1 boundary, append a copy at the end, recurse clamped.
    : has_ue_pre && row_wrap ?
        let(
            ue_sorted  = sort(ue_norm_pre),
            rot        = ue_sorted[0],
            new_pts    = concat([for (k = [rot:1:n_rows-1]) points[k]],
                                [for (k = [0:1:rot-1])      points[k]],
                                [points[rot]]),
            adj_ue_raw = [for (i = [1:1:len(ue_sorted)-1])
                              let(j = (ue_sorted[i] - rot + n_rows) % n_rows)
                              if (j > 0) j],
            adj_ue     = len(adj_ue_raw) == 0 ? undef : adj_ue_raw
        )
        let(inner = nurbs_interp_surface(new_pts, degree, method=method,
                row_wrap=false, col_wrap=col_wrap,
                first_row_deriv=first_row_deriv, last_row_deriv=last_row_deriv,
                first_col_deriv=_crease_derivs(transpose(points),rot,first_col_deriv,flat_end1,false),
                last_col_deriv=_crease_derivs(transpose(points),rot,last_col_deriv,flat_end2,true),
                normal1=normal1, normal2=normal2,
                flat_edges=flat_edges,
                row_edges=adj_ue, col_edges=col_edges,
                extra_pts=extra_pts, smooth=smooth))
        [["closed",inner[0][1]], inner[1], list_head(inner[2]),
         [_crease_knots(inner[3][0],inner[1][0]),inner[3][1]], inner[4], inner[5],
         [list_rotate(select(inner[6][0], 0, n_rows-1), -rot),
          inner[6][1]]]
    // Normal path: both directions already clamped, or no conflicting edge constraints.
    : let(
        p_u    = is_list(degree) ? degree[0] : degree,
        p_v    = is_list(degree) ? degree[1] : degree,
        ep_u     = is_list(extra_pts) ? extra_pts[0] : extra_pts,
        ep_v     = is_list(extra_pts) ? extra_pts[1] : extra_pts,
        smooth_u = is_list(smooth) ? smooth[0] : smooth,
        smooth_v = is_list(smooth) ? smooth[1] : smooth,
        n_rows = len(points),
        n_cols = len(points[0]),
        dim    = len(points[0][0]),
        // Scalar-vector promotion: if the caller passes a single vector instead of
        // a list of vectors, repeat() it to the required length.  A single vector
        // is detected as a list whose first element is a number, not a list.
        first_row_deriv = is_undef(first_row_deriv) || is_list(first_row_deriv[0]) ? first_row_deriv
                      : repeat(first_row_deriv, n_cols),
        last_row_deriv = is_undef(last_row_deriv) || is_list(last_row_deriv[0]) ? last_row_deriv
                      : repeat(last_row_deriv, n_cols),
        first_col_deriv = is_undef(first_col_deriv) || is_list(first_col_deriv[0]) ? first_col_deriv
                      : repeat(first_col_deriv, n_rows),
        last_col_deriv = is_undef(last_col_deriv) || is_list(last_col_deriv[0]) ? last_col_deriv
                      : repeat(last_col_deriv, n_rows),
        // Treat an all-undef derivative list the same as undef.
        has_sud = !is_undef(first_row_deriv) && num_defined(first_row_deriv) > 0,
        has_eud = !is_undef(last_row_deriv) && num_defined(last_row_deriv) > 0,
        has_svd = !is_undef(first_col_deriv) && num_defined(first_col_deriv) > 0,
        has_evd = !is_undef(last_col_deriv) && num_defined(last_col_deriv) > 0,
        has_sn  = !is_undef(normal1),
        has_en  = !is_undef(normal2),
        // normal1/normal2: apex edges only (all boundary points identical, e.g. cone tip).
        // Auto-detect u=0/v=0 direction; u=0 (first row) takes priority.
        start_u_apex = has_sn && max([for (pt = points[0])       norm(pt - points[0][0])]) < 1e-10,
        start_v_apex = has_sn && max([for (k = [0:1:n_rows-1])   norm(points[k][0] - points[0][0])]) < 1e-10,
        end_u_apex   = has_en && max([for (pt = points[n_rows-1]) norm(pt - points[n_rows-1][0])]) < 1e-10,
        end_v_apex   = has_en && max([for (k = [0:1:n_rows-1])   norm(points[k][n_cols-1] - points[0][n_cols-1])]) < 1e-10,
        has_sun = has_sn && start_u_apex,
        has_eun = has_en && end_u_apex,
        has_svn = has_sn && !start_u_apex && start_v_apex,
        has_evn = has_en && !end_u_apex   && end_v_apex,
        start_u_degen = start_u_apex,
        start_v_degen = start_v_apex,
        end_u_degen   = end_u_apex,
        end_v_degen   = end_v_apex,
        // flat_end1/flat_end2: coplanar non-collinear edges (points span a plane).
        // Scalar or per-point list.  positive = closes inward, negative = flares outward.
        // Direction is determined by the clamped direction of the surface:
        //   row_wrap=false → flat_end applies to row boundaries (u-direction, first/last row).
        //   col_wrap=false → flat_end applies to column boundaries (v-direction, first/last col).
        // Exactly one direction must be clamped (enforced by assertion below).
        has_fe1    = !is_undef(flat_end1),
        has_fe2    = !is_undef(flat_end2),
        has_fe1_u  = has_fe1 && !row_wrap,
        has_fe1_v  = has_fe1 && !col_wrap,
        has_fe2_u  = has_fe2 && !row_wrap,
        has_fe2_v  = has_fe2 && !col_wrap,
        // Boundary edges for coplanar validation.
        fe1_edge   = has_fe1_u ? points[0]
                   : has_fe1_v ? [for (k = [0:1:n_rows-1]) points[k][0]]
                   : [],
        fe2_edge   = has_fe2_u ? points[n_rows-1]
                   : has_fe2_v ? [for (k = [0:1:n_rows-1]) points[k][n_cols-1]]
                   : [],
        fe1_ok     = !has_fe1 || (_is_coplanar_pts(fe1_edge) && !is_undef(_pts_plane_normal(fe1_edge))),
        fe2_ok     = !has_fe2 || (_is_coplanar_pts(fe2_edge) && !is_undef(_pts_plane_normal(fe2_edge))),
        // flat_edges= parsing: 4-element list [first_row, last_row, first_col, last_col].
        // Scalar shorthand: flat_edges=s expands to [s, s, s, s].
        fe_norm  = !is_undef(flat_edges) && !is_list(flat_edges)
                 ? [flat_edges, flat_edges, flat_edges, flat_edges]
                 : flat_edges,
        has_fe   = !is_undef(fe_norm),
        fe_su    = has_fe ? fe_norm[0] : undef,
        fe_eu    = has_fe ? fe_norm[1] : undef,
        fe_sv    = has_fe ? fe_norm[2] : undef,
        fe_ev    = has_fe ? fe_norm[3] : undef,
        has_fesu = has_fe && !is_undef(fe_su),
        has_feeu = has_fe && !is_undef(fe_eu),
        has_fesv = has_fe && !is_undef(fe_sv),
        has_feev = has_fe && !is_undef(fe_ev),
        // Edge (C0 discontinuity) support.  Singleton promotion: scalar → list.
        ue_norm = is_undef(row_edges) ? undef : force_list(row_edges),
        ve_norm = is_undef(col_edges) ? undef : force_list(col_edges),
        has_ue = !is_undef(ue_norm) && len(ue_norm) > 0,
        has_ve = !is_undef(ve_norm) && len(ve_norm) > 0
    )
    assert(is_list(points) && n_rows >= 2,
           "nurbs_interp_surface: need at least 2 rows")
    assert(n_cols >= 2,
           "nurbs_interp_surface: need at least 2 columns")
    assert(min([for (row = points) len(row)]) == max([for (row = points) len(row)]),
           "nurbs_interp_surface: all rows must have the same number of columns")
    assert(is_num(p_u) && p_u >= 1 && is_num(p_v) && p_v >= 1,
           "nurbs_interp_surface: degree must be >= 1")
    assert(method == "length" || method == "centripetal" || method == "dynamic"
               || method == "foley" || method == "fang",
           str("nurbs_interp_surface: method must be \"length\", \"centripetal\", \"dynamic\", \"foley\", or \"fang\", got \"", method, "\""))
    assert(is_num(ep_u) && ep_u >= 0 && ep_u == floor(ep_u),
           str("nurbs_interp_surface: extra_pts (u) must be a non-negative integer, got ", ep_u))
    assert(is_num(ep_v) && ep_v >= 0 && ep_v == floor(ep_v),
           str("nurbs_interp_surface: extra_pts (v) must be a non-negative integer, got ", ep_v))
    assert(ep_u == 0 || p_u >= 2,
           "nurbs_interp_surface: extra_pts in u-direction requires u-degree >= 2")
    assert(ep_v == 0 || p_v >= 2,
           "nurbs_interp_surface: extra_pts in v-direction requires v-degree >= 2")
    assert(n_rows >= p_u + 1,
           str("nurbs_interp_surface: need at least ", p_u+1,
               " rows for u-degree ", p_u, ", got ", n_rows))
    assert(n_cols >= p_v + 1,
           str("nurbs_interp_surface: need at least ", p_v+1,
               " columns for v-degree ", p_v, ", got ", n_cols))
    assert(!(has_sud || has_eud || has_sun || has_eun || has_fesu || has_feeu || has_fe1_u || has_fe2_u) || !row_wrap,
           "nurbs_interp_surface: u-direction derivative/normal/flat_end/flat_edges params require row_wrap=false")
    assert(!(has_svd || has_evd || has_svn || has_evn || has_fesv || has_feev || has_fe1_v || has_fe2_v) || !col_wrap,
           "nurbs_interp_surface: v-direction derivative/normal/flat_end/flat_edges params require col_wrap=false")
    assert(!has_sud || len(first_row_deriv) == n_cols,
           str("nurbs_interp_surface: first_row_deriv must have ", n_cols,
               " entries (one per column), got ", is_undef(first_row_deriv) ? 0 : len(first_row_deriv)))
    assert(!has_eud || len(last_row_deriv) == n_cols,
           str("nurbs_interp_surface: last_row_deriv must have ", n_cols,
               " entries (one per column), got ", is_undef(last_row_deriv) ? 0 : len(last_row_deriv)))
    assert(!has_svd || len(first_col_deriv) == n_rows,
           str("nurbs_interp_surface: first_col_deriv must have ", n_rows,
               " entries (one per row), got ", is_undef(first_col_deriv) ? 0 : len(first_col_deriv)))
    assert(!has_evd || len(last_col_deriv) == n_rows,
           str("nurbs_interp_surface: last_col_deriv must have ", n_rows,
               " entries (one per row), got ", is_undef(last_col_deriv) ? 0 : len(last_col_deriv)))
    // normal1/normal2 assertions: apex edges only.
    assert(!has_sn || (start_u_degen || start_v_degen),
           "nurbs_interp_surface: normal1 requires a degenerate start edge (first row or first column must be all the same point)")
    assert(!has_en || (end_u_degen || end_v_degen),
           "nurbs_interp_surface: normal2 requires a degenerate end edge (last row or last column must be all the same point)")
    assert(!has_sn || !(start_u_degen && start_v_degen),
           "nurbs_interp_surface: normal1 is ambiguous — both u=0 and v=0 edges are degenerate; use first_row_deriv or first_col_deriv explicitly")
    assert(!has_en || !(end_u_degen && end_v_degen),
           "nurbs_interp_surface: normal2 is ambiguous — both u=1 and v=1 edges are degenerate; use last_row_deriv or last_col_deriv explicitly")
    assert(!(has_sun && has_sud),
           "nurbs_interp_surface: normal1 resolves to u-direction but first_row_deriv was also given")
    assert(!(has_eun && has_eud),
           "nurbs_interp_surface: normal2 resolves to u-direction but last_row_deriv was also given")
    assert(!(has_svn && has_svd),
           "nurbs_interp_surface: normal1 resolves to v-direction but first_col_deriv was also given")
    assert(!(has_evn && has_evd),
           "nurbs_interp_surface: normal2 resolves to v-direction but last_col_deriv was also given")
    // flat_end1/flat_end2 assertions.
    // Direction is determined by the clamped type; surface must be mixed clamped/closed.
    assert(!has_fe1 || (row_wrap != col_wrap),
           "nurbs_interp_surface: flat_end1 requires the surface to be clamped in one direction and closed in the other")
    assert(!has_fe2 || (row_wrap != col_wrap),
           "nurbs_interp_surface: flat_end2 requires the surface to be clamped in one direction and closed in the other")
    assert(fe1_ok,
           has_fe1_u
           ? "nurbs_interp_surface: flat_end1 requires the first row (u=0 boundary) to be coplanar and non-collinear"
           : "nurbs_interp_surface: flat_end1 requires the first column (v=0 boundary) to be coplanar and non-collinear. If your first row is coplanar, try row_wrap=true, col_wrap=false.")
    assert(fe2_ok,
           has_fe2_u
           ? "nurbs_interp_surface: flat_end2 requires the last row (u=1 boundary) to be coplanar and non-collinear"
           : "nurbs_interp_surface: flat_end2 requires the last column (v=1 boundary) to be coplanar and non-collinear. If your last row is coplanar, try row_wrap=true, col_wrap=false.")
    assert(!(has_fe1_u && has_sud),
           "nurbs_interp_surface: flat_end1 conflicts with first_row_deriv")
    assert(!(has_fe2_u && has_eud),
           "nurbs_interp_surface: flat_end2 conflicts with last_row_deriv")
    assert(!(has_fe1_v && has_svd),
           "nurbs_interp_surface: flat_end1 conflicts with first_col_deriv")
    assert(!(has_fe2_v && has_evd),
           "nurbs_interp_surface: flat_end2 conflicts with last_col_deriv")
    assert(!(has_fe1_u && has_fesu),
           "nurbs_interp_surface: flat_end1 conflicts with flat_edges[0] on same edge")
    assert(!(has_fe2_u && has_feeu),
           "nurbs_interp_surface: flat_end2 conflicts with flat_edges[1] on same edge")
    assert(!(has_fe1_v && has_fesv),
           "nurbs_interp_surface: flat_end1 conflicts with flat_edges[2] on same edge")
    assert(!(has_fe2_v && has_feev),
           "nurbs_interp_surface: flat_end2 conflicts with flat_edges[3] on same edge")
    assert(!has_fe1 || is_num(flat_end1) || len(flat_end1) == (has_fe1_u ? n_cols : n_rows),
           str("nurbs_interp_surface: flat_end1 list must have ", has_fe1_u ? n_cols : n_rows, " entries"))
    assert(!has_fe2 || is_num(flat_end2) || len(flat_end2) == (has_fe2_u ? n_cols : n_rows),
           str("nurbs_interp_surface: flat_end2 list must have ", has_fe2_u ? n_cols : n_rows, " entries"))
    // flat_edges assertions.
    assert(!has_fe || (is_list(fe_norm) && len(fe_norm) == 4),
           "nurbs_interp_surface: flat_edges must be a scalar or 4-element list [first_row, last_row, first_col, last_col]")
    assert(!(has_fesu && has_sud),
           "nurbs_interp_surface: flat_edges[0] (first_row) conflicts with first_row_deriv")
    assert(!(has_feeu && has_eud),
           "nurbs_interp_surface: flat_edges[1] (last_row) conflicts with last_row_deriv")
    assert(!(has_fesv && has_svd),
           "nurbs_interp_surface: flat_edges[2] (first_col) conflicts with first_col_deriv")
    assert(!(has_feev && has_evd),
           "nurbs_interp_surface: flat_edges[3] (last_col) conflicts with last_col_deriv")
    assert(!(has_fesu && has_sun),
           "nurbs_interp_surface: flat_edges[0] (first_row) conflicts with normal1 on same edge")
    assert(!(has_feeu && has_eun),
           "nurbs_interp_surface: flat_edges[1] (last_row) conflicts with normal2 on same edge")
    assert(!(has_fesv && has_svn),
           "nurbs_interp_surface: flat_edges[2] (first_col) conflicts with normal1 on same edge")
    assert(!(has_feev && has_evn),
           "nurbs_interp_surface: flat_edges[3] (last_col) conflicts with normal2 on same edge")
    assert(!has_fesu || !is_list(fe_su) || len(fe_su) == n_cols,
           str("nurbs_interp_surface: flat_edges[0] scale list must have ", n_cols, " entries (one per column)"))
    assert(!has_feeu || !is_list(fe_eu) || len(fe_eu) == n_cols,
           str("nurbs_interp_surface: flat_edges[1] scale list must have ", n_cols, " entries (one per column)"))
    assert(!has_fesv || !is_list(fe_sv) || len(fe_sv) == n_rows,
           str("nurbs_interp_surface: flat_edges[2] scale list must have ", n_rows, " entries (one per row)"))
    assert(!has_feev || !is_list(fe_ev) || len(fe_ev) == n_rows,
           str("nurbs_interp_surface: flat_edges[3] scale list must have ", n_rows, " entries (one per row)"))
    assert(!has_fe ||
           !in_list(0, [for(e=fe_norm) if(!is_undef(e)) each (is_list(e) ? e : [e])]),
           "nurbs_interp_surface: flat_edges scale values must be non-zero (use undef to leave an edge unconstrained)")
    // Edge (C0) validation.
    assert(!has_ue || !row_wrap,
           "nurbs_interp_surface: row_edges requires row_wrap=false")
    assert(!has_ve || !col_wrap,
           "nurbs_interp_surface: col_edges requires col_wrap=false")
    assert(!has_ue || (min(ue_norm) >= 1 && max(ue_norm) <= n_rows-2),
           str("nurbs_interp_surface: row_edges indices must be interior (1..", n_rows-2, ")"))
    assert(!has_ve || (min(ve_norm) >= 1 && max(ve_norm) <= n_cols-2),
           str("nurbs_interp_surface: col_edges indices must be interior (1..", n_cols-2, ")"))
    // row_edges / col_edges are compatible with same-direction boundary derivatives,
    // normals, and flat_edges: the first/last segment of the edge-aware system
    // carries the boundary derivative constraint.
    let(
        // Boundary plane for flat_edges=: cross product of two perimeter vectors.
        // Guarded so degenerate geometry can't produce NaN when flat_edges is unused.
        fe_e1    = has_fe ? (points[0][n_cols-1] - points[0][0])    : [1,0,0],
        fe_e2    = has_fe ? (points[n_rows-1][0] - points[0][0])    : [0,1,0],
        fe_N_raw = has_fe ? cross(fe_e1, fe_e2)                     : [0,0,1],
        fe_N_hat = fe_N_raw / max(norm(fe_N_raw), 1e-15),
        // Per-edge flat-outward derivative lists; undef when edge not active.
        // Direction at each point: from adjacent interior point toward edge,
        // projected into the boundary plane, then normalized and scaled.
        flat_su_der = !has_fesu ? undef :
            [for (j = [0:1:n_cols-1])
                let(
                    d      = points[1][j]       - points[0][j],
                    d_flat = d - (d * fe_N_hat) * fe_N_hat,
                    d_hat  = d_flat / max(norm(d_flat), 1e-15),
                    s      = is_list(fe_su) ? fe_su[j] : fe_su
                ) d_hat * s],
        flat_eu_der = !has_feeu ? undef :
            [for (j = [0:1:n_cols-1])
                let(
                    d      = points[n_rows-1][j] - points[n_rows-2][j],
                    d_flat = d - (d * fe_N_hat) * fe_N_hat,
                    d_hat  = d_flat / max(norm(d_flat), 1e-15),
                    s      = is_list(fe_eu) ? fe_eu[j] : fe_eu
                ) d_hat * s],
        flat_sv_der = !has_fesv ? undef :
            [for (k = [0:1:n_rows-1])
                let(
                    d      = points[k][1]       - points[k][0],
                    d_flat = d - (d * fe_N_hat) * fe_N_hat,
                    d_hat  = d_flat / max(norm(d_flat), 1e-15),
                    s      = is_list(fe_sv) ? fe_sv[k] : fe_sv
                ) d_hat * s],
        flat_ev_der = !has_feev ? undef :
            [for (k = [0:1:n_rows-1])
                let(
                    d      = points[k][n_cols-1] - points[k][n_cols-2],
                    d_flat = d - (d * fe_N_hat) * fe_N_hat,
                    d_hat  = d_flat / max(norm(d_flat), 1e-15),
                    s      = is_list(fe_ev) ? fe_ev[k] : fe_ev
                ) d_hat * s]
    )
    assert(!has_fesu || min([for (j = [0:1:n_cols-1]) let(d = points[1][j] - points[0][j], d_flat = d - (d * fe_N_hat) * fe_N_hat) norm(d_flat)]) > 1e-10,
           "nurbs_interp_surface: flat_edges[0] (first_row) direction is perpendicular to the boundary plane at one or more points")
    assert(!has_feeu || min([for (j = [0:1:n_cols-1]) let(d = points[n_rows-1][j] - points[n_rows-2][j], d_flat = d - (d * fe_N_hat) * fe_N_hat) norm(d_flat)]) > 1e-10,
           "nurbs_interp_surface: flat_edges[1] (last_row) direction is perpendicular to the boundary plane at one or more points")
    assert(!has_fesv || min([for (k = [0:1:n_rows-1]) let(d = points[k][1] - points[k][0], d_flat = d - (d * fe_N_hat) * fe_N_hat) norm(d_flat)]) > 1e-10,
           "nurbs_interp_surface: flat_edges[2] (first_col) direction is perpendicular to the boundary plane at one or more points")
    assert(!has_feev || min([for (k = [0:1:n_rows-1]) let(d = points[k][n_cols-1] - points[k][n_cols-2], d_flat = d - (d * fe_N_hat) * fe_N_hat) norm(d_flat)]) > 1e-10,
           "nurbs_interp_surface: flat_edges[3] (last_col) direction is perpendicular to the boundary plane at one or more points")
    assert(!has_fe || is_coplanar(concat(
        points[0], points[n_rows-1],
        [for (k = [1:1:n_rows-2]) points[k][0]],
        [for (k = [1:1:n_rows-2]) points[k][n_cols-1]]), eps=1e-6),
        "nurbs_interp_surface: flat_edges= requires all four boundary edges to be coplanar")
    let(
        // Compute effective derivative lists.
        // Priority: normal1/normal2 (apex) > flat_end1/flat_end2 (coplanar) > flat_edges > explicit *_der=.
        // Apex (all boundary points identical): fan outward from apex, user axis vector N.
        //   End-edge apex tangents are negated because _apex_tangents() returns outward
        //   (apex→ring) vectors; negating gives inward (ring→apex), making the surface
        //   converge to the apex tip at the correct parametric direction.
        // Coplanar (flat_end): _coplanar_inward_tangents() returns in-plane vectors
        //   oriented toward the polygon interior using the polygon winding order.
        //   Positive scale closes inward, negative flares outward.
        //   flat_end1 result is negated: _coplanar_inward_tangents returns outward
        //   for the start boundary; negating gives the correct inward direction.
        //   flat_end2 uses the same function without negation (end boundary sign matches).
        //   Periodic tangent differences used when the cross-direction is "closed".
        first_row_deriv_eff = has_sun
            ? _apex_tangents(normal1, points[0][0], points[1])
            : has_fe1_u
            ? [for (v = _coplanar_inward_tangents(flat_end1, points[0], points[1],
                                        periodic=col_wrap)) -v]
            : has_fesu ? flat_su_der
            : first_row_deriv,
        last_row_deriv_eff = has_eun
            ? [for (v = _apex_tangents(normal2, points[n_rows-1][0], points[n_rows-2])) -v]
            : has_fe2_u
            ? _coplanar_inward_tangents(flat_end2, points[n_rows-1], points[n_rows-2],
                                        periodic=col_wrap)
            : has_feeu ? flat_eu_der
            : last_row_deriv,
        first_col_deriv_eff = has_svn
            ? _apex_tangents(normal1, points[0][0],
                             [for (k = [0:1:n_rows-1]) points[k][1]])
            : has_fe1_v
            ? [for (v = _coplanar_inward_tangents(flat_end1,
                                        [for (k = [0:1:n_rows-1]) points[k][0]],
                                        [for (k = [0:1:n_rows-1]) points[k][1]],
                                        periodic=row_wrap)) -v]
            : has_fesv ? flat_sv_der
            : first_col_deriv,
        last_col_deriv_eff = has_evn
            ? [for (v = _apex_tangents(normal2, points[0][n_cols-1],
                                       [for (k = [0:1:n_rows-1]) points[k][n_cols-2]])) -v]
            : has_fe2_v
            ? _coplanar_inward_tangents(flat_end2,
                                        [for (k = [0:1:n_rows-1]) points[k][n_cols-1]],
                                        [for (k = [0:1:n_rows-1]) points[k][n_cols-2]],
                                        periodic=row_wrap)
            : has_feev ? flat_ev_der
            : last_col_deriv,
        has_sud_eff = has_sud || has_sun || has_fesu || has_fe1_u,
        has_eud_eff = has_eud || has_eun || has_feeu || has_fe2_u,
        has_svd_eff = has_svd || has_svn || has_fesv || has_fe1_v,
        has_evd_eff = has_evd || has_evn || has_feev || has_fe2_v
    )
    // row_edges / col_edges boundary-derivative segment-size checks.
    // A derivative-carrying edge segment needs at least 3 rows/columns;
    // with only 2 the degree-reduced knot vector becomes degenerate.
    assert(!(has_ue && has_sud_eff && ue_norm[0] + 1 < 3),
           !has_ue ? "" :
           str("nurbs_interp_surface: row_edges=", ue_norm,
               " creates a ", ue_norm[0]+1, "-row first segment (rows 0-",
               ue_norm[0], ") which is too short to carry the start-u derivative constraint. ",
               "Move the first row_edges index to at least 2"))
    assert(!(has_ue && has_eud_eff && n_rows - last(ue_norm) < 3),
           !has_ue ? "" :
           str("nurbs_interp_surface: row_edges=", ue_norm,
               " creates a ", n_rows - last(ue_norm), "-row last segment (rows ",
               last(ue_norm), "-", n_rows-1, ") which is too short to carry the end-u derivative constraint. ",
               "Move the last row_edges index to at most ", n_rows - 3))
    assert(!(has_ve && has_svd_eff && ve_norm[0] + 1 < 3),
           !has_ve ? "" :
           str("nurbs_interp_surface: col_edges=", ve_norm,
               " creates a ", ve_norm[0]+1, "-column first segment (columns 0-",
               ve_norm[0], ") which is too short to carry the start-v derivative constraint. ",
               "Move the first col_edges index to at least 2"))
    assert(!(has_ve && has_evd_eff && n_cols - last(ve_norm) < 3),
           !has_ve ? "" :
           str("nurbs_interp_surface: col_edges=", ve_norm,
               " creates a ", n_cols - last(ve_norm), "-column last segment (columns ",
               last(ve_norm), "-", n_cols-1, ") which is too short to carry the end-v derivative constraint. ",
               "Move the last col_edges index to at most ", n_cols - 3))
    let(
        // Averaged parameterization in each direction
        u_params = _surface_params_u(points, method, row_wrap),
        v_params = _surface_params_v(points, method, col_wrap),

        // Per-row v-direction path lengths for scaling v-boundary tangents.
        // Follows the curve convention: user passes normalized vectors; code
        // scales by total chord length so a unit vector gives natural speed.
        v_path_lens = [for (k = [0:1:n_rows-1]) path_length(points[k])],

        // Per-column u-direction path lengths for scaling u-boundary tangents.
        u_path_lens = [for (l = [0:1:n_cols-1])
                           path_length([for (k = [0:1:n_rows-1]) points[k][l]])],

        // ----- Build v-direction system -----
        // When col_edges is active, precompute per-segment collocation systems.
        // Otherwise use the standard (or derivative-extended) system.
        v_edge_sys = has_ve
                   ? _build_edge_systems(v_params, p_v, ve_norm,
                                          has_sd=has_svd_eff,
                                          has_ed=has_evd_eff,
                                          extra_pts=ep_v, label="v") : undef,
        v_sys   = has_ve ? undef
                : (has_svd_eff || has_evd_eff)
                ? _build_clamped_system_with_derivs(v_params, p_v, has_svd_eff, has_evd_eff, ep_v)
                : _build_interp_system(v_params, p_v, col_wrap ? "closed" : "clamped", ep_v),
        N_v     = has_ve ? undef : v_sys[0],
        // When underdetermined (extra_pts), build regularization matrix for v.
        M_v      = has_ve ? undef : len(N_v[0]),
        N_rows_v = has_ve ? undef : len(N_v),
        ns_v     = !has_ve && M_v > N_rows_v,
        R_reg_v  = !ns_v ? undef
                 : let(vk = v_sys[1],
                       vint = !col_wrap
                            ? [for (i = [1:1:len(vk)-2]) vk[i]]
                            : undef,
                       vU = !col_wrap
                          ? _full_clamped_knots(vint, p_v)
                          : _full_closed_knots(vk, M_v, p_v))
                   _regularization_matrix(M_v, smooth_v, p_v, vU, periodic=col_wrap),

        // ----- Pass 1: Interpolate rows in v-direction -----
        // With col_edges: solve each row via edge-aware segmented system.
        // Without: same A_v matrix for every row; only the RHS changes per row.
        R_raw = has_ve
            ? [for (k = [0:1:n_rows-1])
                _solve_with_edges(v_edge_sys, points[k],
                                  v_params, ve_norm, p_v,
                    start_deriv = has_svd_eff
                        ? _force_deriv_dim(first_col_deriv_eff[k], dim) * v_path_lens[k]
                        : undef,
                    end_deriv = has_evd_eff
                        ? _force_deriv_dim(last_col_deriv_eff[k], dim) * v_path_lens[k]
                        : undef,
                    smooth = smooth_v)]
            : undef,
        R = has_ve
            ? [for (r = R_raw) r[0]]
            : [for (k = [0:1:n_rows-1])
                let(rhs = concat(
                        points[k],
                        has_svd_eff
                            ? [_force_deriv_dim(first_col_deriv_eff[k], dim) * v_path_lens[k]]
                            : [],
                        has_evd_eff
                            ? [_force_deriv_dim(last_col_deriv_eff[k], dim) * v_path_lens[k]]
                            : []))
                ns_v ? _nullspace_solve(R_reg_v, N_v, rhs)
                     : linear_solve(N_v, rhs)
            ],

        v_knots  = has_ve ? R_raw[0][1] : v_sys[1],
        n_v_ctrl = len(R[0]),

        // ----- Pass 1.5: Project u-boundary tangents into v-control space -----
        // ∂S/∂u along u=0 or u=1 is given at the n_cols data v-positions.
        // To use them as derivative RHS in the u-direction column solves, we
        // must express them in the v B-spline control basis — done by solving
        // the same v-system.  When col_edges is active, project through the
        // edge-aware segmented system instead.
        zero_v = repeat(0, dim),
        _su_der_data = has_sud_eff
            ? [for (l = [0:1:n_cols-1])
                _force_deriv_dim(first_row_deriv_eff[l], dim) * u_path_lens[l]]
            : undef,
        _eu_der_data = has_eud_eff
            ? [for (l = [0:1:n_cols-1])
                _force_deriv_dim(last_row_deriv_eff[l], dim) * u_path_lens[l]]
            : undef,
        T_u_start = has_sud_eff
                  ? has_ve
                    ? _solve_with_edges(v_edge_sys, _su_der_data,
                                        v_params, ve_norm, p_v,
                          start_deriv = has_svd_eff ? zero_v : undef,
                          end_deriv   = has_evd_eff ? zero_v : undef,
                          smooth      = smooth_v)[0]
                    : let(_rhs = concat(_su_der_data,
                              has_svd_eff ? [zero_v] : [],
                              has_evd_eff ? [zero_v] : []))
                      ns_v ? _nullspace_solve(R_reg_v, N_v, _rhs)
                           : linear_solve(N_v, _rhs)
                  : undef,
        T_u_end   = has_eud_eff
                  ? has_ve
                    ? _solve_with_edges(v_edge_sys, _eu_der_data,
                                        v_params, ve_norm, p_v,
                          start_deriv = has_svd_eff ? zero_v : undef,
                          end_deriv   = has_evd_eff ? zero_v : undef,
                          smooth      = smooth_v)[0]
                    : let(_rhs = concat(_eu_der_data,
                              has_svd_eff ? [zero_v] : [],
                              has_evd_eff ? [zero_v] : []))
                      ns_v ? _nullspace_solve(R_reg_v, N_v, _rhs)
                           : linear_solve(N_v, _rhs)
                  : undef,

        // ----- Build u-direction system -----
        // When row_edges is active, precompute per-segment systems.
        u_edge_sys = has_ue
                   ? _build_edge_systems(u_params, p_u, ue_norm,
                                          has_sd=has_sud_eff,
                                          has_ed=has_eud_eff,
                                          extra_pts=ep_u, label="u") : undef,
        u_sys   = has_ue ? undef
                : (has_sud_eff || has_eud_eff)
                ? _build_clamped_system_with_derivs(u_params, p_u, has_sud_eff, has_eud_eff, ep_u)
                : _build_interp_system(u_params, p_u, row_wrap ? "closed" : "clamped", ep_u),
        N_u     = has_ue ? undef : u_sys[0],
        // When underdetermined (extra_pts), build regularization matrix for u.
        M_u      = has_ue ? undef : len(N_u[0]),
        N_rows_u = has_ue ? undef : len(N_u),
        ns_u     = !has_ue && M_u > N_rows_u,
        R_reg_u  = !ns_u ? undef
                 : let(uk = u_sys[1],
                       uint = !row_wrap
                            ? [for (i = [1:1:len(uk)-2]) uk[i]]
                            : undef,
                       uU = !row_wrap
                          ? _full_clamped_knots(uint, p_u)
                          : _full_closed_knots(uk, M_u, p_u))
                   _regularization_matrix(M_u, smooth_u, p_u, uU, periodic=row_wrap),

        // ----- Pass 2: Interpolate columns in u-direction -----
        // Transpose R so each entry is a column of intermediate points.
        R_T  = [for (j = [0:1:n_v_ctrl-1])
                    [for (k = [0:1:n_rows-1]) R[k][j]]],

        // With row_edges: solve each column via edge-aware segmented system.
        // Without: add u-tangent constraint rows to the RHS for each column j.
        P_T_raw = has_ue
            ? [for (j = [0:1:n_v_ctrl-1])
                _solve_with_edges(u_edge_sys, R_T[j],
                                  u_params, ue_norm, p_u,
                    start_deriv = has_sud_eff ? T_u_start[j] : undef,
                    end_deriv   = has_eud_eff ? T_u_end[j]   : undef,
                    smooth      = smooth_u)]
            : undef,
        P_T  = has_ue
            ? [for (r = P_T_raw) r[0]]
            : [for (j = [0:1:n_v_ctrl-1])
                let(rhs = concat(
                        R_T[j],
                        has_sud_eff ? [T_u_start[j]] : [],
                        has_eud_eff ? [T_u_end[j]]   : []))
                ns_u ? _nullspace_solve(R_reg_u, N_u, rhs)
                     : linear_solve(N_u, rhs)
            ],

        u_knots  = has_ue ? P_T_raw[0][1] : u_sys[1],

        // Transpose back to get the final control point grid.
        n_u_ctrl = len(P_T[0]),
        P        = [for (i = [0:1:n_u_ctrl-1])
                        [for (j = [0:1:n_v_ctrl-1]) P_T[j][i]]]
    )
    [[row_wrap ? "closed" : "clamped", col_wrap ? "closed" : "clamped"],
     [p_u, p_v], P, [u_knots, v_knots], undef, undef,
     [row_wrap ? u_sys[2] : u_params, col_wrap ? v_sys[2] : v_params]];


module nurbs_interp_surface(points, degree, splinesteps=16,
                            method="centripetal",
                            row_wrap=false, col_wrap=false,
                            style="default", reverse=false, triangulate=false,
                            caps=undef, cap1=undef, cap2=undef,
                            first_row_deriv=undef, last_row_deriv=undef,
                            first_col_deriv=undef, last_col_deriv=undef,
                            normal1=undef, normal2=undef,
                            flat_end1=undef, flat_end2=undef,
                            flat_edges=undef,
                            row_edges=undef, col_edges=undef,
                            extra_pts=0, smooth=3,
                            data_color="red", data_size=0,
                            atype="hull", convexity=10, cp="centroid", anchor="origin", spin=0, orient=UP
)
   {
    result = nurbs_interp_surface(points, degree,
                 method=method, row_wrap=row_wrap, col_wrap=col_wrap,
                 first_row_deriv=first_row_deriv, last_row_deriv=last_row_deriv,
                 first_col_deriv=first_col_deriv, last_col_deriv=last_col_deriv,
                 normal1=normal1, normal2=normal2,
                 flat_end1=flat_end1, flat_end2=flat_end2,
                 flat_edges=flat_edges,
                 row_edges=row_edges, col_edges=col_edges,
                 extra_pts=extra_pts, smooth=smooth);
    nurbs_vnf(result, splinesteps=splinesteps, style=style,
                             reverse=reverse, triangulate=triangulate,
                             caps=caps, cap1=cap1, cap2=cap2, convexity=convexity, cp=cp, atype=atype, anchor=anchor, spin=spin, orient=orient) children();
    if (data_size > 0)
        color(data_color)
            for (row = points)
                for (pt = row)
                    translate(pt) sphere(r=data_size, $fn=16);
}

function nurbs_sheet(delta, patch, degree, splinesteps=16, edge="chamfer", style="default",
                     weights, type=["clamped","clamped"], mult=[undef,undef], knots=[undef,undef]) =
    is_list(patch) && _valid_surface_type(patch[0]) ?
       assert(len(patch)>=6, "NURBS parameter list is invalid")
       assert(num_defined([degree,weights])==0 && mult==[undef,undef] && knots==[undef,undef],
              "Cannot give degree, mult, weights or knots when you provide a NURBS parameter list")
       nurbs_sheet(delta, patch[2], patch[1], splinesteps=splinesteps, edge=edge,
                   style=style, weights=patch[5], type=patch[0], mult=patch[4], knots=patch[3])
  : assert(is_vector(delta,2) && delta[0]!=delta[1],
           "delta must be a 2-vector designating two different offset distances")
    assert(in_list(edge, ["sharp","chamfer","round"]),
           "edge must be one of \"sharp\", \"chamfer\" or \"round\"")
    let(
        type = force_list(type,2),
        pts = nurbs_patch_points(patch, degree, splinesteps=splinesteps, weights=weights, type=type, mult=mult, knots=knots),
        nrm = nurbs_normals(patch, degree, splinesteps=splinesteps, weights=weights, type=type, mult=mult, knots=knots, two_sided=true),
        dummy = assert([for (row=nrm, e=row)
                           if (len(e)==1 ? !is_vector(e[0])
                                         : [for (i=[0,1], j=[0,1]) if (!is_vector(e[i][j])) 1] != []) 1] == [],
                       "nurbs_sheet: surface has degenerate points where the normal is undefined"),
        // sector-normal matrix at every sample: [[n(u-,v-),n(u-,v+)],[n(u+,v-),n(u+,v+)]]
        M = [for (row=nrm) [for (e=row) len(e)==1 ? [[e[0],e[0]],[e[0],e[0]]] : e]],
        // creases detected from the data: a u (row) split where any sector matrix
        // has differing rows, a v (column) split where any has differing columns
        usplit = [for (a=idx(M))
                     [for (b=idx(M[0])) if (!approx(M[a][b][0][0],M[a][b][1][0],1e-6)
                                         || !approx(M[a][b][0][1],M[a][b][1][1],1e-6)) 1] != []],
        vsplit = [for (b=idx(M[0]))
                     [for (a=idx(M)) if (!approx(M[a][b][0][0],M[a][b][0][1],1e-6)
                                      || !approx(M[a][b][1][0],M[a][b][1][1],1e-6)) 1] != []],
        // expanded sample lists: [original_index, side_parameter]; crease rows/columns
        // are replicated so the join geometry (chamfer strip or rounding arc) appears
        // between the copies.  edge="sharp" needs no replication (pointwise miter).
        // For edge="round", calculate segments from $fn, $fs, $fa (like circle segments)
        K = edge=="round" ? ($fn > 0 ? $fn : max(4, ceil(360 / $fa))) : 1,
        uexp = [for (a=idx(M)) each edge=="sharp" || !usplit[a] ? [[a,0]]
                                  : [for (k=[0:1:K]) [a, k/K]]],
        vexp = [for (b=idx(M[0])) each edge=="sharp" || !vsplit[b] ? [[b,0]]
                                     : [for (k=[0:1:K]) [b, k/K]]],
        // Put the smaller offset first. With P - d*N this gives clockwise
        // exterior faces independently of the order in which offsets were supplied.
        offsurf = [for (d = sort(delta))
            [for (ui = uexp)
                [for (vi = vexp)
                    let(P = pts[ui[0]][vi[0]], sect = M[ui[0]][vi[0]])
                    edge=="sharp" ? P - d*_sheet_miter(sect)
                  : P - d*_nslerp(_nslerp(sect[0][0], sect[0][1], vi[1]),
                                  _nslerp(sect[1][0], sect[1][1], vi[1]), ui[1])
                ]
            ]
        ],
        u_closed = type[0]=="closed",
        v_closed = type[1]=="closed",
        vnf = u_closed && v_closed ?
                 // no boundary at all: two nested closed shells
                 vnf_join([vnf_vertex_array(offsurf[0], row_wrap=true, col_wrap=true, style=style),
                           vnf_reverse_faces(vnf_vertex_array(offsurf[1], row_wrap=true, col_wrap=true, style=style))])
            : v_closed ?
                 // flat edges at the u ends: stack the surfaces into one closed band of rows
                 vnf_vertex_array(concat(offsurf[0], reverse(offsurf[1])), row_wrap=true, col_wrap=true, style=style)
            : _sheet_band(offsurf,u_closed,style)
    )
    vnf;


// The two offset curves at an open end need not lie in a plane. Connect
// corresponding samples with triangles sharing the band's vertex indices.
function _sheet_band(surfaces,wrap,style) =
    let(rows=[for(i=idx(surfaces[0])) concat(surfaces[0][i],reverse(surfaces[1][i]))],
        band=vnf_vertex_array(rows,col_wrap=true,row_wrap=wrap,style=style))
    wrap ? band :
    let(n=len(rows[0])/2,
        indices=concat(count(n),count(n,n,reverse=true)),
        walls=[for(i=[0,len(rows)-1])
            let(strip=vnf_vertex_array([surfaces[0][i],surfaces[1][i]],reverse=i==0))
            for(face=strip[1]) [for(j=face) i*2*n+indices[j]]])
    [band[0],concat(band[1],walls)];


// Spherical interpolation between unit vectors (nlerp fallback when nearly parallel).

function _nslerp(a, b, t) =
    let(th = acos(min(1, max(-1, a*b))))
    th < 1e-4 ? unit((1-t)*a + t*b)
  : (sin((1-t)*th)*a + sin(t*th)*b) / sin(th);


// Miter direction for a sharp offset at a point with the given 2x2 sector-normal
// matrix: the vector m with m . n_i = 1 for every distinct sector normal, so that
// P - d*m lies at distance d from the surface on every side of the crease.  With
// one normal this is the normal itself; with two it reduces to the standard 2D
// offset miter (n1+n2)/(1+n1.n2); with more it is the least-squares corner.

function _sheet_miter(sect) =
    let(
        flat = [sect[0][0], sect[0][1], sect[1][0], sect[1][1]],
        ns = [for (i=idx(flat))
                 if ([for (j=[0:1:i-1]) if (approx(flat[j], flat[i], 1e-6)) 1] == []) flat[i]]
    )
    len(ns)==1 ? ns[0]
  : let(m = linear_solve(ns, repeat(1, len(ns))))
    assert(m != [], "nurbs_sheet: sharp crease is too extreme to miter (fold-back); use edge=\"chamfer\" or edge=\"round\"")
    m;


////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////
////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////
//
//  Code after this point was written by Claude to provide interpolation.
//  Algorithm from Piegl & Tiller, "The NURBS Book", Chapters 2 & 9.
//
////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////
////////////////////////////////////////////////////////////////////////////////////////////////////////////////////////

// Internal B-spline Basis Functions

// Cox-de Boor recursive B-spline basis function N_{i,p}(u).
// Returns 0 for out-of-range indices (safe for periodic evaluation).

function _nip(i, p, u, U) =
    let(maxidx = len(U) - 1)
    (i < 0 || i + p + 1 > maxidx) ? 0
    : p == 0
      ? (u >= U[i] && u < U[i+1]) ? 1
        : (abs(u - U[i+1]) < 1e-12 && abs(U[i+1] - U[maxidx]) < 1e-12) ? 1
        : 0
      : let(
            d1 = U[i+p] - U[i],
            d2 = U[i+p+1] - U[i+1],
            c1 = abs(d1) > 1e-15
                 ? (u - U[i]) / d1 * _nip(i, p-1, u, U) : 0,
            c2 = abs(d2) > 1e-15
                 ? (U[i+p+1] - u) / d2 * _nip(i+1, p-1, u, U) : 0
        )
        c1 + c2;


// Derivative of B-spline basis N_{j,p}'(u).
// Standard recurrence (P&T §2.3 eq. 2.9); zero-length spans are guarded.

function _dnip(j, p, u, U) =
    p == 0 ? 0
    : let(
          d1 = U[j+p]   - U[j],
          d2 = U[j+p+1] - U[j+1]
      )
      (abs(d1) > 1e-15 ? p * _nip(j,   p-1, u, U) / d1 : 0)
    - (abs(d2) > 1e-15 ? p * _nip(j+1, p-1, u, U) / d2 : 0);


// Second derivative of B-spline basis N_{j,p}''(u).
// Same recurrence as _dnip applied once more (P&T §2.3 eq. 2.9);
// zero-length spans are guarded.  Returns 0 for p ≤ 1.

function _d2nip(j, p, u, U) =
    p <= 1 ? 0
    : let(
          d1 = U[j+p]   - U[j],
          d2 = U[j+p+1] - U[j+1]
      )
      (abs(d1) > 1e-15 ? p * _dnip(j,   p-1, u, U) / d1 : 0)
    - (abs(d2) > 1e-15 ? p * _dnip(j+1, p-1, u, U) / d2 : 0);


// Input Helpers

// Validate and coerce a single derivative vector to the required dimension.
//
// dim == 2 (special case):
//   Accepts a 3D BOSL2 direction constant (UP, DOWN, LEFT, RIGHT, BACK, FWD)
//   by projecting it onto the data plane.  The vector must lie in the XZ plane
//   (Y=0, as UP/DOWN/LEFT/RIGHT/FWD/BACK are defined) or the XY plane (Z=0).
//   Underlength inputs (1D) are zero-padded to 2D as in the general case.
//
// All dimensions (dim ≥ 2):
//   Any vector shorter than dim is zero-padded to length dim.
//   Vectors longer than dim (not handled by the dim=2 special case) error.

function _force_deriv_dim(deriv, dim) =
    dim == 2 && is_vector(deriv, 3) ?
        // Special: 3D BOSL2 constant for 2D curve — project onto data plane.
        assert(deriv.y == 0 || deriv.z == 0,
               "\nDerivative for a 2D interpolation cannot be fully 3D.  It must have either Y or Z component equal to zero.")
        deriv.y == 0 ? [deriv.x, deriv.z] : point2d(deriv)
    : // General: validate length ≤ dim, then zero-pad to exactly dim.
      assert(is_vector(deriv) && len(deriv) >= 1 && len(deriv) <= dim,
             str("\nDerivative must be a non-empty vector of dimension ", dim, " or less."))
      list_pad(deriv, dim, 0);


// Convert a curvature specification to a C''(t) constraint vector.
//
// Under natural-speed parameterization (|C'(t)| = v), curvature κ and
// the second derivative relate by: C''(t) = κ_vec_normal × v².
// Tangential acceleration is set to zero (arc-length parameterization at that point).
//
// curv_spec  = signed scalar κ (dim=2), or a vector (any dim including 2D).
//              Scalar (dim=2): positive = CCW (left), negative = CW (right).
//              Vector: magnitude = |κ|; the perpendicular projection onto
//              the plane normal to tang_dir provides the direction only.
//              For dim=2 curves, accepts 3D BOSL2 direction constants
//              (UP, DOWN, LEFT, RIGHT, etc.) — projected to 2D same as deriv=.
// tang_dir   = tangent direction at the point (need not be normalized).
// dim        = spatial dimension (len(points[0])).
// v2         = |C'(t)|² at the constrained point.

function _curv_to_d2(curv_spec, tang_dir, dim, v2) =
    let(t_hat = unit(tang_dir))
    (dim == 2 && is_num(curv_spec))
    ? // 2D signed scalar: rotate tangent 90° CCW to get the normal direction.
      let(n_hat = [-t_hat[1], t_hat[0]])
      curv_spec * n_hat * v2
    : // Vector form (any dim, including 2D): magnitude from the input vector,
      // direction from the perpendicular projection.
      // Accepts 3D BOSL2 direction constants (UP, DOWN, etc.) for 2D curves
      // via _force_deriv_dim projection, same as derivative constraints.
      assert(is_vector(curv_spec) && len(curv_spec) >= 1 &&
             (len(curv_spec) <= dim || (dim == 2 && len(curv_spec) == 3)),
             str("nurbs_interp: curvature constraint must be a signed scalar (2D) or a vector of dimension 1–", dim,
                 " (3D BOSL2 constants like UP/DOWN accepted for 2D curves)"))
      let(
          cv      = _force_deriv_dim(curv_spec, dim),
          mag     = norm(cv),
          cv_perp = cv - (cv * t_hat) * t_hat,
          n_perp  = norm(cv_perp)
      )
      assert(n_perp > 1e-12,
             "nurbs_interp: curvature constraint is parallel to the derivative at the same point — curvature must have a component perpendicular to the tangent direction")
      mag * (cv_perp / n_perp) * v2;


// Merges start_deriv=/end_deriv= into a per-point list of length n+1.
// When dim is provided each non-undef, non-NaN entry is projected via
// _force_deriv_dim(): BOSL2 3D direction constants (UP, LEFT, …) map to the
// correct 2D or 3D vector, and shorter vectors are zero-padded.
// NaN corner-marker entries (0/0) pass through unchanged.
// Returns undef when no constraint is specified.
function _merge_deriv_list(n, deriv, dim=undef, start_deriv=undef, end_deriv=undef) =
    let(
        raw = !is_undef(deriv) ? deriv
            : (!is_undef(start_deriv) || !is_undef(end_deriv))
              ? [for (k = [0:1:n])
                     k == 0 && !is_undef(start_deriv) ? start_deriv
                   : k == n && !is_undef(end_deriv)   ? end_deriv
                   : undef]
            : undef
    )
    is_undef(dim) || is_undef(raw) ? raw
    : [for (v = raw) is_undef(v) || is_nan(v) ? v : _force_deriv_dim(v, dim)];


// Merges start_curvature=/end_curvature= into a per-point list of length n+1.
// When dim is provided, vector entries are projected via _force_deriv_dim()
// (handles BOSL2 3D direction constants for 2D curves).  Signed-scalar entries
// (valid for dim=2) are left as-is; the sign encodes the turn direction.
// Returns undef when no constraint is specified.
function _merge_curv_list(n, curvature, dim=undef, start_curvature=undef, end_curvature=undef) =
    let(
        raw = !is_undef(curvature) ? curvature
            : (!is_undef(start_curvature) || !is_undef(end_curvature))
              ? [for (k = [0:1:n])
                     k == 0 && !is_undef(start_curvature) ? start_curvature
                   : k == n && !is_undef(end_curvature)   ? end_curvature
                   : undef]
            : undef
    )
    is_undef(dim) || is_undef(raw) ? raw
    : [for (v = raw) (is_undef(v) || is_num(v)) ? v : _force_deriv_dim(v, dim)];


// Parameterization


// Dynamic centripetal parameterization (Balta et al., IEEE Access 2020 §III).
// Per-chord exponent inversely proportional to ln(chord_length):
//   e_i = ln(chordmax/chordi) / ln(chordmax/chordmin) * (emax-emin) + emin
// Long chords get exponent emin=0.35 (compressed contribution).
// Short chords get exponent emax=0.65 (expanded contribution).
// Falls back to e=0.5 (standard centripetal) when all chords are equal.

function _dynamic_dists(raw, emin=0.35, emax=0.65) =
    let(
        cmax  = max(raw),
        cmin  = min(raw),
        log_r = ln(cmax / cmin)
    )
    // Divide each chord by cmin so that d/cmin ≥ 1 for every chord.
    // This is required for correctness: pow(x, e) is an increasing function
    // of e only when x > 1, so d > 1 ensures that the longer chords (with
    // smaller exponent emin) are correctly compressed relative to shorter
    // chords (with larger exponent emax).  Normalizing by cmin also makes
    // the result scale-invariant: λd/λcmin = d/cmin for any scale factor λ.
    log_r < 1e-12
      ? [for (d = raw) sqrt(d / cmin)]   // equal chords → uniform spacing
      : [for (d = raw)
            let(e = ln(cmax / d) / log_r * (emax - emin) + emin)
            pow(d / cmin, e)
        ];



// Foley-Neilson parameterization (Foley & Neilson 1987).
// Centripetal base with deflection-angle correction at each vertex.
function _foley_dists(points, closed) =
    let(
        n  = len(points),
        c  = path_segment_lengths(points, closed=closed),
        nc = len(c),
        // Centripetal base: sqrt of each chord length.
        d  = [for (ci = c) sqrt(ci)],
        // θ̂[i] = min(deflection angle at P[i], π/2) in radians.
        // Deflection angle = 180° − interior angle at P[i].
        // Endpoints of an open curve contribute zero correction.
        theta_hat = [for (i = [0:1:n-1])
            !closed && (i == 0 || i == n-1) ? 0
          : let(phi_deg = 180 - vector_angle(select(points, i-1, i+1)))
            min(phi_deg * PI/180, PI/2)
        ]
    )
    [for (i = [0:1:nc-1])
        let(
            di     = d[i],
            d_prev = d[(i - 1 + nc) % nc],
            d_next = d[(i + 1) % nc],
            th_L   = theta_hat[i],
            th_R   = theta_hat[(i + 1) % n],
            left   = 3 * th_L * d_prev / (2 * (d_prev + di)),
            right  = 3 * th_R * d_next / (2 * (di + d_next))
        )
        di * (1 + left + right)
    ];


// Fang improved centripetal parameterization (Fang & Hung, CAD 2013, Eq. 10).
// Centripetal base + osculating-circle dragging tolerance (α = 0.1).
// At each interior point Pᵢ, eᵢ = α·(θᵢ·ℓᵢ/(2·sin(θᵢ/2)) + θᵢ₋₁·ℓᵢ₋₁/(2·sin(θᵢ₋₁/2)))
// where θᵢ is deflection angle at Pᵢ, ℓᵢ is shortest side of triangle Pᵢ₋₁PᵢPᵢ₊₁.
// Each chord increment is Δᵢ = √‖Lᵢ‖ + eᵢ + eᵢ₊₁ (corrections from both endpoints).

function _fang_correction(points, closed) =
    let(n = len(points))
    [for (i = [0:1:n-1])
        !closed && (i == 0 || i == n-1) ? 0
      : let(
            tri      = select(points, i-1, i+1),
            ell      = min(path_segment_lengths(tri, closed=true)),
            theta_deg = 180 - vector_angle(select(points, i-1, i+1))
        )
        // θ·ℓ/(2·sin(θ/2)); limit as θ→0 is ℓ.
        0.1 * (abs(theta_deg) < 1e-6 ? ell
              : theta_deg * PI/180 * ell / (2 * sin(theta_deg / 2)))
    ];

function _fang_dists(points, closed) =
    let(
        c  = path_segment_lengths(points, closed=closed),
        nc = len(c),
        ef = _fang_correction(points, closed)
    )
    [for (i = [0:1:nc-1])
        sqrt(c[i]) + ef[i] + select(ef, i+1)
    ];


// Chord-length, centripetal, dynamic, Foley, or Fang parameterization.
// clamped: n+1 points -> n+1 values in [0, 1] with t_0=0, t_n=1.
// closed:  n   points -> n   values in [0, 1) with t_0=0.
// method: "length"      = chord-length
//        "centripetal" = sqrt exponent (Lee 1989)
//        "dynamic"     = per-chord dynamic exponent (Balta et al. 2020)
//        "foley"       = centripetal + deflection-angle correction (Foley & Neilson 1987)
//        "fang"        = centripetal + osculating-circle correction (Fang & Hung 2013)

function _interp_params(points, method="centripetal", closed=false) =
    let(
        raw       = path_segment_lengths(points, closed=closed),
        n         = len(raw),
        total_raw = sum(raw)
    )
    // Degenerate: all points identical (e.g. a surface pole row/column).
    // Return uniform spacing so surface parameter averages stay valid.
    total_raw < 1e-10
      ? (closed
           ? [for (i = [0:1:n-1]) i / n]
           : [for (i = [0:1:n  ]) i / n])
      : assert(min(raw) > 1e-10,
               "nurbs_interp: consecutive duplicate data points detected")
        let(
            dists = method == "centripetal" ? [for (d = raw) sqrt(d)]
                  : method == "dynamic"     ? _dynamic_dists(raw)
                  : method == "foley"       ? _foley_dists(points, closed)
                  : method == "fang"        ? _fang_dists(points, closed)
                  :                          raw,
            total = sum(dists),
            cs    = cumsum(dists)
        )
        closed ? [0, each [for (x = list_head(cs)) x / total]]
               : [0, each [for (x = list_head(cs)) x / total], 1];


// Knot Vector Construction

// Interior knots by averaging (Piegl & Tiller eq 9.8).

function _avg_knots_interior(params, p) =
    let(
        n = len(params) - 1,
        num_internal = n - p
    )
    num_internal <= 0
      ? []
      : [for (j = [1:1:num_internal])
             sum([for (i = [j :1: j + p - 1]) params[i]]) / p
        ];


// Full clamped knot vector: (p+1) zeros, interior, (p+1) ones.

function _full_clamped_knots(interior_knots, p) =
    concat(repeat(0, p+1), interior_knots, repeat(1, p+1));


// Periodic "bar knots" for closed B-splines.
//
// Returns [bar_knots, shifted_params] where bar_knots is n+1
// monotonically increasing values with bar[0]=0, bar[n]=1, and
// shifted_params are the parameter values shifted to match.
//
// The raw bar knots are computed by averaging p consecutive values
// from the extended periodic parameter sequence t_m = params[m%n] +
// floor(m/n).  This is guaranteed monotonic.  We then shift so
// bar[0]=0, and shift params by the same amount.

function _avg_knots_periodic(params, p) =
    let(
        n = len(params),
        raw = [for (j = [0:1:n])
                   sum([for (k = [0:1:p-1])
                            let(m = j + k)
                            params[m % n] + floor(m / n)
                       ]) / p
              ],
        shift     = raw[0],
        bar_knots = add_scalar(raw, -shift),
        shifted   = [for (t = params)
                         let(s = t - shift)
                         s < 0 ? s + 1 : (s >= 1 ? s - 1 : s)]
    )
    [bar_knots, shifted];


// Blend toward uniform spacing just enough to lift the shortest span to
// the threshold. This preserves both endpoints and terminates even when
// several consecutive knots coincide. Allow for roundoff in differences.
function _fix_tiny_spans(bar_knots, n, eps=1e-6) =
    let(
        T = bar_knots[n],
        shortest = min(deltas(bar_knots)),
        target = eps*T,
        spacing = T/n
    )
    shortest >= target ? bar_knots
  : assert(target <= spacing, "Minimum knot span exceeds average spacing")
    let(blend = min(1,(target + 1e-14*T - shortest)/(spacing - shortest)))
    [bar_knots[0], for(i=[1:1:n-1]) lerp(bar_knots[i],i*spacing,blend), T];


// Insert extra knots into a base bar_knots vector, one per
// constraint parameter.  For each constraint, finds the span
// containing its parameter value and inserts at the span midpoint.
// When multiple constraints compete, the one whose containing span
// is largest is processed first — this avoids splitting a small
// span when a larger one is available.  Each insertion updates the
// knot vector before the next constraint is processed.
//
// bar_knots:       base bar_knots from periodic or interior averaging.
// constraint_ts:   list of parameter values identifying which span
//                  to split.  For closed: raw params in [0,1).
//                  For clamped: params in [0,1].
//
// Returns the augmented bar_knots with len(constraint_ts) extra entries.

function _insert_constraint_knots(bar_knots, constraint_ts) =
    len(constraint_ts) == 0 ? bar_knots
    : let(
        n     = len(bar_knots),
        // For each constraint, find its containing span and that span's width.
        spans = [for (ci = [0:1:len(constraint_ts)-1])
            let(
                t   = constraint_ts[ci],
                pos = [for (i = [0:1:n-2])
                           if (bar_knots[i] <= t && t < bar_knots[i+1]) i],
                idx = len(pos) > 0 ? pos[0] : n - 2,
                w   = bar_knots[idx+1] - bar_knots[idx]
            )
            [ci, idx, w]
        ],
        // Pick the constraint whose span is largest.
        best  = max_index([for (s = spans) s[2]]),
        ci    = spans[best][0],
        idx   = spans[best][1],
        mid   = (bar_knots[idx] + bar_knots[idx+1]) / 2,
        new_knots = [each [for (i = [0:1:idx]) bar_knots[i]], mid,
                     each [for (i = [idx+1:1:n-1]) bar_knots[i]]],
        remaining = [for (i = [0:1:len(constraint_ts)-1])
                         if (i != ci) constraint_ts[i]]
    )
    _insert_constraint_knots(new_knots, remaining);


// Return k parameter values, each at the midpoint of one of the k
// widest spans in bar_knots.  Used to target extra knot insertions
// and smoothness rows at the most under-resolved regions.
//
// When all k picks come from equal-width spans (the common case for
// uniformly-parameterized closed curves), spans are chosen at centred-
// stratified indices floor((2g+1)*n/(2*k_eff)) % n for g=0..k_eff-1.
// This places each pick at the centre of its equal-width quantile
// rather than at the quantile boundary.  For n=18, k=4 the picks
// are spans 2, 6, 11, 15 instead of 0, 4, 9, 13.
//
// Centering is essential for closed curves: _extend_knot_vector wraps
// span widths across the seam (span n-1 into the pre-region, span 0
// into the post-region).  If an extra knot is inserted in span 0, the
// span width at the start of aug_bar differs from the width at the end,
// making the basis functions slightly asymmetric at the seam and
// causing a visible fold in the null-space solution.  Centering keeps
// both boundary spans at their original (uniform) width.
// When the k widest spans are not all equal, the standard widest-first
// selection is used (knot insertion targets the most under-resolved
// regions regardless of position).

function _widest_span_params(bar_knots, k) =
    let(
        n      = len(bar_knots) - 1,
        k_eff  = min(k, n),
        _echo  = k > n ? echo(str("nurbs_interp: extra_pts=", k,
                                  " exceeds the number of available knot spans (", n,
                                  "); reduced to ", n, ".")) : 0,
        spans   = [for (i = [0:1:n-1]) bar_knots[i+1] - bar_knots[i]],
        w_max   = max(spans),
        // Indices of spans at the maximum width (within floating-point tolerance).
        // Stratification picks only from these so that constraint-narrowed spans
        // (e.g. from _insert_constraint_knots) are never accidentally chosen.
        eq_idxs = [for (i = [0:1:n-1]) if (abs(spans[i] - w_max) < 1e-10 * w_max) i],
        n_eq    = len(eq_idxs)
    )
    // If all k_eff picks come from equal-width spans, use centred stratification
    // over eq_idxs so that constraint-narrowed spans are never selected.
    n_eq >= k_eff
    ? [for (g = [0:1:k_eff-1])
           let(i = eq_idxs[floor((2 * g + 1) * n_eq / (2 * k_eff))])
           (bar_knots[i] + bar_knots[i+1]) / 2
      ]
    // Otherwise use widest-first selection (non-uniform spans).
    : let(
        sorted = sort([for (i = [0:1:n-1]) [spans[i], i]]),
        top_k  = [for (i = [n-1:-1:n-k_eff]) sorted[i]]
      )
      [for (s = top_k) (bar_knots[s[1]] + bar_knots[s[1]+1]) / 2];


// Find knot spans containing multiple data parameters and return
// splitting midpoints.  Two data points in the same span cause a
// rank-deficient collocation matrix; inserting a knot between them
// restores full rank.
//
// bar_knots: sorted knot vector with n_spans+1 entries.
// params:    sorted or unsorted data parameter values.
//
// Returns a list of splitting parameter values — one midpoint between
// each consecutive pair of params that share a span.

function _span_split_params(bar_knots, params) =
    let(
        n_spans = len(bar_knots) - 1,
        sorted  = sort(params),
        n_p     = len(sorted),
        // For each sorted param, find its span index.
        span_of = [for (t = sorted)
            let(pos = [for (i = [0:1:n_spans-1])
                           if (t >= bar_knots[i] &&
                               (i < n_spans-1 ? t < bar_knots[i+1]
                                              : t <= bar_knots[i+1])) i])
            len(pos) > 0 ? pos[0] : n_spans - 1
        ]
    )
    // Midpoints between consecutive sorted params sharing a span.
    [for (i = [0:1:n_p-2])
        if (span_of[i] == span_of[i+1])
        (sorted[i] + sorted[i+1]) / 2
    ];


// Build one row of the L^T*L matrix for control-polygon regularization.
// order=1: first-difference penalty (penalizes polygon length/variation).
// order=2: second-difference penalty (penalizes polygon bending).
// periodic=true wraps the differences around for closed curves.
//
// For clamped (non-periodic):
//   order=1 L^T*L: tridiag [1,-1,0..] [-1,2,-1,0..] .. [0..,-1,1]
//   order=2 L^T*L: pentadiag boundary-adapted
// For closed (periodic):
//   order=1 L^T*L: circulant [2,-1,0..0,-1]
//   order=2 L^T*L: circulant [6,-4,1,0..0,1,-4]

function _ltl_row(M, i, order, periodic=false) =
    periodic
    ? (order == 1
       ? [for (j = [0:1:M-1])
              j == i ? 2
            : j == (i+1)%M || j == (i-1+M)%M ? -1
            : 0]
       : // order == 2
         [for (j = [0:1:M-1])
              j == i ? 6
            : j == (i+1)%M || j == (i-1+M)%M ? -4
            : j == (i+2)%M || j == (i-2+M)%M ? 1
            : 0])
    : // clamped (non-periodic)
      (order == 1
       ? [for (j = [0:1:M-1])
              j == i ? (i == 0 || i == M-1 ? 1 : 2)
            : (j == i+1 || j == i-1) ? -1
            : 0]
       : // order == 2, L is (M-2)×M second-difference matrix.
         // (L^T L)[i][j] = sum_{r=0}^{M-3} L[r][i]*L[r][j]
         // where L[r][c] = (c==r ? 1 : c==r+1 ? -2 : c==r+2 ? 1 : 0).
         // Nonzero only when |i-j| <= 2.
         [for (j = [0:1:M-1])
              abs(i-j) > 2 ? 0
            : i == j
              ? (i <= M-3 ? 1 : 0)            // r=i: 1²
              + (i >= 1 && i <= M-2 ? 4 : 0)  // r=i-1: (-2)²
              + (i >= 2 ? 1 : 0)              // r=i-2: 1²
            : abs(i-j) == 1
              ? let(lo = min(i,j))
                (lo <= M-3 ? -2 : 0)            // r=lo: (1)(-2)
              + (lo >= 1 && lo <= M-2 ? -2 : 0) // r=lo-1: (-2)(1)
            : // abs(i-j) == 2
              (min(i,j) <= M-3 ? 1 : 0)         // r=min: (1)(1)
         ]);


// Solve the constrained optimization  min P^T·R·P  s.t. A·P = rhs
// via null-space method.
//
// R   = M×M regularization matrix (positive semidefinite).
// A   = N×M constraint matrix (interpolation + derivative + curvature).
// rhs = N×dim right-hand side (data points + constraint vectors).
//
// Algorithm
//   1. Step A — minimum-norm particular solution x_p satisfying A·x_p = rhs
//      exactly, via BOSL2 linear_solve() (handles underdetermined systems).
//   2. Step B — minimize x^T·R·x in the null space of A (if M > N):
//      Q2 = null_space(A) basis vectors (returned as rows by BOSL2)
//      H  = Q2^T · R_pd · Q2   (n_ns × n_ns, SPD)
//      Solve H · z = -Q2^T · R_pd · x_p  via Cholesky
//      P  = x_p + Q2 · z
//
// Returns list of M control points, or undef on rank-deficient A.

function _nullspace_solve(R, A, rhs, eps=1e-6) =
    let(
        M      = len(R),
        N_rows = len(A),
        // Step A: minimum-norm particular solution via BOSL2.
        // linear_solve handles underdetermined (M > N_rows) systems
        // by returning the minimum-norm solution via QR of A^T.
        x_p    = linear_solve(A, rhs)
    )
    x_p == [] ? undef
    : M == N_rows ? x_p    // Square: unique solution, no null space.
    : let(
        // Step B: minimize x^T·R·x in the null space.
        // null_space() returns null-space vectors as rows.
        ns   = null_space(A),
        n_ns = len(ns)
    )
    n_ns == 0 ? x_p       // Full rank despite M > N; no null space.
    : let(
        Q2   = transpose(ns),   // M × n_ns (columns are basis vectors)
        // Regularize R for strict positive-definiteness.
        R_pd = [for (i = [0:1:M-1])
                    [for (j = [0:1:M-1])
                        R[i][j] + (i == j ? eps : 0)]],
        // H = Q2^T · R_pd · Q2  (n_ns × n_ns, SPD)
        // Symmetrize to counteract floating-point round-off.
        RQ2  = R_pd * Q2,
        H_raw = transpose(Q2) * RQ2,
        H    = (H_raw + transpose(H_raw)) / 2,
        // g = Q2^T · R_pd · x_p   (n_ns × dim)
        g    = transpose(Q2) * (R_pd * x_p),
        // Solve H · z = -g  (H is SPD → Cholesky is fastest)
        z    = linear_solve(H, -g, method="cholesky")
    )
    // If H solve fails (degenerate), x_p alone still satisfies constraints.
    z == [] ? x_p
    : x_p + Q2 * z;


// Gauss-Legendre quadrature nodes and weights on [-1,1].
// Returns [[nodes], [weights]] for the n-point rule.
// Exact for polynomials up to degree 2n-1.

// Evaluate [P_n(x), P_(n-1)(x)] by the Legendre recurrence.
function _nurbs_legendre_pair(n,x,k=1,a=1,b=undef) =
    let(p = is_undef(b) ? x : b)
    k==n ? [p,a] : _nurbs_legendre_pair(n,x,k+1,p,((2*k+1)*x*p-k*a)/(k+1));

// Refine the cosine estimate for each root. The derivative also gives its weight.
function _nurbs_gauss_node(n,x,steps=12) =
    let(
        pair = _nurbs_legendre_pair(n,x),
        slope = n*(pair[1]-x*pair[0])/(1-x*x),
        step = pair[0]/slope
    )
    abs(step)<1e-15 ? [x,2/((1-x*x)*slope*slope)]
  : assert(steps>0,"Gauss-Legendre root did not converge")
    _nurbs_gauss_node(n,x-step,steps-1);

function _gauss_legendre(n) =
    assert(is_int(n) && n>=2,"Expected at least two quadrature points")
    n == 2 ? [[-0.5773502691896258, 0.5773502691896258],
              [1.0, 1.0]]
  : n == 3 ? [[-0.7745966692414834, 0.0, 0.7745966692414834],
              [0.5555555555555556, 0.8888888888888888, 0.5555555555555556]]
  : n == 4 ? [[-0.8611363115940526, -0.3399810435848563,
                0.3399810435848563,  0.8611363115940526],
              [0.3478548451374538, 0.6521451548625461,
               0.6521451548625461, 0.3478548451374538]]
  : n == 5 ?
    [[-0.9061798459386640, -0.5384693101056831, 0.0,
       0.5384693101056831,  0.9061798459386640],
     [0.2369268850561891, 0.4786286704993665, 0.5688888888888889,
      0.4786286704993665, 0.2369268850561891]]
  : transpose([for(i=[1:n]) _nurbs_gauss_node(n,-cos(180*(i-0.25)/(n+0.5)))]);


// Gauss-Legendre quadrature integration over intervals within a knot vector.
// Integrates a function func(t, span_data) over all non-zero knot spans.
// span_data is a closure-captured value passed to func for each span.
// Returns sum of integrated values over all spans.
// n_gauss: number of quadrature points (at least 2); higher n is more accurate.

function _gauss_integrate_spans(func, intervals, n_gauss) =
    let(
        gl = _gauss_legendre(n_gauss),
        gl_nodes = gl[0],
        gl_wts = gl[1],
        quad_sum = sum([for (iv = intervals)
                            let(a = iv[0], b = iv[1])
                            if (b - a > 1e-15)
                            let(hw = (b - a) / 2, mid = (a + b) / 2)
                            sum([for (g = [0:1:n_gauss-1])
                                     let(t = mid + hw * gl_nodes[g],
                                         w = gl_wts[g] * hw)
                                     w * func(t)
                                ])
                       ])
    )
    quad_sum;


// One step of the de Boor recurrence: lifts degree-(k-1) to degree-k basis values
// at parameter t in span s of U.
// b_prev[lj] = N_{s-(k-1)+lj, k-1}(t)  for lj = 0..k-1  (k entries)
// Returns b[lj] = N_{s-k+lj, k}(t)     for lj = 0..k    (k+1 entries)

function _deboor_step(b_prev, k, s, t, U) =
    [for (lj = [0:1:k])
        let(
            j  = s - k + lj,
            e1 = U[s + lj]     - U[j],       // U[j+k]   - U[j]
            e2 = U[s + lj + 1] - U[j + 1]    // U[j+k+1] - U[j+1]
        )
        (lj > 0 && abs(e1) > 1e-15 ? (t - U[j])      / e1 * b_prev[lj - 1] : 0)
      + (lj < k && abs(e2) > 1e-15 ? (U[s+lj+1] - t) / e2 * b_prev[lj]     : 0)
    ];


// Returns the (k+1)-element vector of non-zero degree-k basis values at t in span s:
// b[lj] = N_{s-k+lj, k}(t)  for lj = 0..k.

function _deboor_to_degree(s, k, t, U) =
    k == 0 ? [1]
    : _deboor_step(_deboor_to_degree(s, k - 1, t, U), k, s, t, U);


// Returns the (p+1)-element vector of non-zero degree-p second-derivative values
// at parameter t, which lies in knot span s of U.
// d2[lj] = N''_{s-p+lj, p}(t)  for lj = 0..p.
// Uses the de Boor triangle to degree p-2, then lifts twice via the derivative
// recurrence (P&T §2.3 eq. 2.9): O(p²) work instead of M separate _d2nip() calls.

function _d2nip_span(s, p, t, U) =
    p <= 1
    ? [for (lj = [0:1:p]) 0]
    : let(
          // Degree-(p-2) basis: b2[lj] = N_{s-(p-2)+lj, p-2}(t)  for lj = 0..p-2.
          b2  = _deboor_to_degree(s, p - 2, t, U),

          // First lift: d1[lj] = N'_{s-(p-1)+lj, p-1}(t)  for lj = 0..p-1.
          // N'_{j,p-1} = (p-1)/(U[j+p-1]-U[j])*N_{j,p-2} - (p-1)/(U[j+p]-U[j+1])*N_{j+1,p-2}
          // with N_{j,p-2} = b2[lj-1]  and  N_{j+1,p-2} = b2[lj].
          q1  = p - 1,
          d1  = [for (lj = [0:1:q1])
                    let(
                        j  = s - q1 + lj,
                        e1 = U[s + lj]     - U[j],       // U[j+q1]   - U[j]
                        e2 = U[s + lj + 1] - U[j + 1]    // U[j+q1+1] - U[j+1]
                    )
                    (lj > 0  && abs(e1) > 1e-15 ? q1 * b2[lj - 1] / e1 : 0)
                  - (lj < q1 && abs(e2) > 1e-15 ? q1 * b2[lj]     / e2 : 0)
                ],

          // Second lift: d2[lj] = N''_{s-p+lj, p}(t)  for lj = 0..p.
          // N''_{j,p} = p/(U[j+p]-U[j])*N'_{j,p-1} - p/(U[j+p+1]-U[j+1])*N'_{j+1,p-1}
          // with N'_{j,p-1} = d1[lj-1]  and  N'_{j+1,p-1} = d1[lj].
          d2  = [for (lj = [0:1:p])
                    let(
                        j  = s - p + lj,
                        e1 = U[s + lj]     - U[j],       // U[j+p]   - U[j]
                        e2 = U[s + lj + 1] - U[j + 1]    // U[j+p+1] - U[j+1]
                    )
                    (lj > 0 && abs(e1) > 1e-15 ? p * d1[lj - 1] / e1 : 0)
                  - (lj < p && abs(e2) > 1e-15 ? p * d1[lj]     / e2 : 0)
                ]
      )
      d2;


// Bending-energy regularization matrix R for the null-space solver.
// R[j][k] = ∫ B''_j(t) B''_k(t) dt  (integrated squared second derivative).
// For clamped: B_j = N_{j,p}, integrated over the full domain.
// For closed/periodic: B_j = N_j + (j<p ? N_{j+M} : 0), integrated over
// one period [U[p], U[M+p]].
// Uses Gauss-Legendre quadrature with max(2, p-1) points per knot span (exact
// for products of degree p-2 derivatives).  Assembly is banded (|j-k| > p → 0 for clamped; circular
// distance > p → 0 for periodic) with per-span second derivatives supplied by
// _d2nip_span: O(p²) per quadrature point instead of O(M·p²) with individual
// _d2nip() calls.

function _bending_energy_matrix(M, p, U_full, periodic=false) =
    let(
        n_gauss   = max(2, p - 1),
        gl        = _gauss_legendre(n_gauss),
        gl_nodes  = gl[0],
        gl_wts    = gl[1],
        n_knots   = len(U_full),
        span_lo   = periodic ? p : 0,
        span_hi   = periodic ? M + p - 1 : n_knots - 2,

        // Per-quadrature-point data: [span_index, weight, d2_local].
        // d2_local[lj] = N''_{s-p+lj, p}(t)  for lj = 0..p  (p+1 unaliased values).
        quad_data = [for (i = [span_lo:1:span_hi])
                         if (U_full[i+1] - U_full[i] > 1e-15)
                         let(a = U_full[i], b = U_full[i+1],
                             hw = (b - a) / 2, mid = (a + b) / 2)
                         for (g = [0:1:n_gauss-1])
                         let(t = mid + hw * gl_nodes[g],
                             w = gl_wts[g] * hw)
                         [i, w, _d2nip_span(i, p, t, U_full)]
                    ],
        nq = len(quad_data)
    )
    // Banded assembly: skip entries where j and k have no overlapping support.
    // Clamped: zero when |j-k| > p.
    // Periodic: zero when circular distance min(|j-k|, M-|j-k|) > p.
    [for (j = [0:1:M-1])
        [for (k = [0:1:M-1])
            (periodic ? min(abs(j - k), M - abs(j - k)) > p : abs(j - k) > p)
            ? 0
            : sum([for (q = [0:1:nq-1])
                      let(
                          s    = quad_data[q][0],
                          w    = quad_data[q][1],
                          d2v  = quad_data[q][2],
                          // Local indices of global bases j and k in this span.
                          lj   = j - (s - p),
                          lk   = k - (s - p),
                          // Periodic aliasing: unaliased index j+M (resp. k+M)
                          // may also land in the support [s-p, s] of this span.
                          lj_a = periodic ? j + M - (s - p) : -1,
                          lk_a = periodic ? k + M - (s - p) : -1,
                          // Direct values (unaliased index in support of span s).
                          vj   = (lj  >= 0 && lj  <= p) ? d2v[lj]  : 0,
                          vk   = (lk  >= 0 && lk  <= p) ? d2v[lk]  : 0,
                          // Aliased values (only for j < p with j+M in support).
                          vj_a = (periodic && j < p && lj_a >= 0 && lj_a <= p) ? d2v[lj_a] : 0,
                          vk_a = (periodic && k < p && lk_a >= 0 && lk_a <= p) ? d2v[lk_a] : 0,
                          Bj   = vj + vj_a,
                          Bk   = vk + vk_a
                      )
                      w * Bj * Bk
                  ])
        ]
    ];


// Regularization matrix dispatcher.
// Returns an M×M regularization matrix: L^T L difference matrix when smooth<=2,
// integrated squared second-derivative (bending energy) matrix otherwise.

function _regularization_matrix(M, smooth, p, U_full, periodic=false) =
    smooth <= 2
    ? [for (i = [0:1:M-1]) _ltl_row(M, i, smooth, periodic=periodic)]
    : _bending_energy_matrix(M, p, U_full, periodic=periodic);


// Full periodic knot vector for "closed" type evaluation.
// Uses BOSL2's _extend_knot_vector() to build the n+2p+1 entry knot vector
// that nurbs_curve() constructs internally for closed-type curves.
// Active evaluation domain: [U[p], U[n+p]].

function _full_closed_knots(bar_knots, n, p) =
    _extend_knot_vector(bar_knots, 0, n + 2*p + 1);


// Collocation Matrices

// Find the knot span containing parameter t: the index s with U[s] <= t < U[s+1].
// When t lies at (or within 1e-12 of) the final knot value, returns the last
// non-empty span, so that evaluating the de Boor triangle there yields the
// left-limit basis values -- the same endpoint convention as _nip().
// Returns undef when t is outside the knot range.

function _find_span(t, U) =
    let(
        maxidx = len(U) - 1,
        hits = abs(t - U[maxidx]) < 1e-12
             ? [for (s = [0:1:maxidx-1])
                   if (U[s+1] - U[s] > 1e-15 && U[maxidx] - U[s+1] < 1e-12) s]
             : [for (s = [0:1:maxidx-1]) if (U[s] <= t && t < U[s+1]) s]
    )
    hits == [] ? undef : last(hits);


// One row of a collocation matrix: the degree-p basis functions
// N_{0,p}(t) .. N_{ncols-1,p}(t).  Only the p+1 functions N_{s-p..s} are
// non-zero at t (s = span of t), and _deboor_to_degree() computes all of them
// in one O(p^2) triangle, so a row costs O(ncols + p^2) instead of ncols
// separate exponential-in-p _nip() recursions.  Falls back to _nip() when the
// span sits too close to the ends of the knot vector for the de Boor window
// (only happens for evaluation outside the curve domain, e.g. Greville points
// of an unclamped knot vector).

function _basis_row(t, p, U, ncols) =
    let(s = _find_span(t, U))
    is_undef(s) || s < p || s + p + 1 > len(U) - 1
      ? [for (j = [0:1:ncols-1]) _nip(j, p, t, U)]
      : let(b = _deboor_to_degree(s, p, t, U))
        [for (j = [0:1:ncols-1]) j < s-p || j > s ? 0 : b[j-s+p]];


// Periodic version with n columns: extended basis index e in [s-p, s] aliases
// control point e-n when e >= n, which is equivalent to the wrapped basis
// B_j = N_j + N_{j+n} for j < p (the two supports are disjoint when n > p).

function _basis_row_periodic(t, p, U, n) =
    let(s = _find_span(t, U))
    is_undef(s) || s < p || s + p + 1 > len(U) - 1
      ? [for (j = [0:1:n-1])
            _nip(j, p, t, U) + (j < p ? _nip(j + n, p, t, U) : 0)]
      : let(b = _deboor_to_degree(s, p, t, U))
        [for (j = [0:1:n-1])
            sum([0, for (e = [s-p:1:s]) if (e == j || e - n == j) b[e-s+p]])];


// Standard collocation matrix for clamped type.

function _collocation_matrix(params, n, p, U) =
    [for (k = [0:1:n]) _basis_row(params[k], p, U, n+1)];


// Periodic collocation matrix for closed type (n x n).
//
// BOSL2 wraps the first p control points to the end, creating n+p
// basis functions.  Basis N_{j+n} aliases control point j for j<p.
// So the effective basis for control point j is:
//   B_j(t) = N_j(t) + N_{j+n}(t)   if j < p
//   B_j(t) = N_j(t)                  if j >= p

function _collocation_matrix_periodic(params, n, p, U_periodic) =
    [for (k = [0:1:n-1]) _basis_row_periodic(params[k], p, U_periodic, n)];


// Degree Elevation

// Increment the multiplicity of every distinct value in a knot vector
// by 1.  Walk the vector; at the end of each run of equal values emit
// one extra copy.  Used by _elevate_once.

function _increment_knot_mults(U) =
    [for (i = [0:1:len(U)-1]) each
        [U[i],
         if (i == len(U)-1 || abs(U[i+1] - U[i]) > 1e-14) U[i]]
    ];


// Generalized de Boor: evaluates the degree-p polar form (blossom) of a
// B-spline at the p arguments args[0..p-1], starting from the local control
// points local_ctrl = P_{s-p..s} of an anchor span s.  This is _nurbs_pt()
// with the fixed parameter u replaced by args[r-1] at recursion level r.
// The multi-affine blossom identity makes every level exact for ANY argument
// values: level r combines b(args[0..r-1], U[i]...) and b(args[0..r-1],
// ...U[i+p-r+1]) which differ in a single slot, and the weight
// (args[r-1]-U[i])/(U[i+p-r+1]-U[i]) is the unique affine combination placing
// args[r-1] in that slot.  The anchor span only needs U[s] < U[s+1], which
// guarantees every denominator (they all bracket [U[s], U[s+1]]) is non-zero.

function _blossom(local_ctrl, U, s, p, args, r=1) =
    r > p ? local_ctrl[0]
  : let(
        u = args[r-1],
        ctrl_new = [for(i=[s-p+r:1:s])
                       let(alpha = (u-U[i]) / (U[i+p-r+1]-U[i]))
                       (1-alpha) * local_ctrl[i-1-(s-p)-r+1] + alpha*local_ctrl[i-(s-p)-r+1]
                   ]
    )
    _blossom(ctrl_new, U, s, p, args, r+1);


// Single degree elevation of a clamped or open B-spline, computed locally and
// exactly by blossoming (Prautzsch's method).
//
// The elevated curve lies in the degree-(p+1) B-spline space whose knot
// vector V has each distinct value's multiplicity incremented by 1.  Its
// control points are symmetrized blossoms of the original curve: with
// q = p+1,
//     Q_k = (1/q) * sum_{j=0..p} b( V[k+1..k+q] with the j-th entry omitted )
// where b() is the degree-p polar form of the original spline, evaluated with
// the generalized de Boor triangle (_blossom(), an exact affine identity for
// any anchor span).  Each control point costs O(p^3) local work, so the whole
// elevation is O(n p^3) -- no global collocation solve, no conditioning risk.
//
// Input  ctrl  = control points (any dimension >= 1)
//         p     = current degree (>= 1)
//         U     = full expanded knot vector (all multiplicities present)
// Output [new_ctrl, U_new, p+1]
//         U_new is the full expanded elevated knot vector.

function _elevate_once(ctrl, p, U) =
    let(
        p_new = p + 1,
        U_new = _increment_knot_mults(U),
        n_new = len(U_new) - p_new - 2,
        // Zero-pad with p knots and p zero control points on each side.  Near
        // the ends of an OPEN knot vector the spline is a partial basis sum;
        // basis functions absent from the representation have coefficient
        // zero, and the padding makes those zeros explicit so that every span
        // of the original knot range is a valid blossom anchor with a full
        // window of p+1 control points.  The pad spacing h is arbitrary (the
        // blossom identities are exact for any knots); it is chosen at the
        // scale of the existing spans for numerical conditioning.  For a
        // clamped knot vector the padding never enters any window.
        h      = (last(U) - U[0]) / (len(U) - 1),
        Upad   = [for (i = [p:-1:1]) U[0] - i*h, each U, for (i = [1:1:p]) last(U) + i*h],
        zero   = 0 * ctrl[0],
        cpad   = [each repeat(zero, p), each ctrl, each repeat(zero, p)],
        // Valid anchor range [p, smax] in Upad = exactly the spans of U.
        smax   = len(U) + p - 2,
        Q = [for (k = [0:1:n_new])
                let(
                    // Anchor at the non-empty span nearest the argument
                    // midpoint: the de Boor--Fix identity Q_k = blossom of the
                    // polynomial piece on any non-empty span inside the k-th
                    // elevated basis function's support, which this is.
                    args = [for (i = [k+1:1:k+p_new]) U_new[i]],
                    mid  = (args[0] + args[p]) / 2,
                    s    = _nearest_nonempty_span(Upad, p, smax, _find_span(mid, Upad)),
                    local_ctrl = select(cpad, s-p, s)
                )
                sum([for (j = [0:1:p])
                        _blossom(local_ctrl, Upad, s, p,
                                 [for (i = [0:1:p]) if (i != j) args[i]])
                    ]) / p_new
            ]
    )
    [Q, U_new, p_new];


// Index of the non-empty span (U[i] < U[i+1]) in [lo, hi] closest to s.

function _nearest_nonempty_span(U, lo, hi, s) =
    let(cands = [for (i = [lo:1:hi]) if (U[i+1] - U[i] > 1e-15) i])
    cands[min_index([for (c = cands) abs(c - s)])];






// ---------- CLAMPED interpolation ----------
//
// start_deriv=/end_deriv= and start_curvature=/end_curvature= are convenience shorthands.
// They are merged into eff_der / eff_curv lists here so that all
// constrained cases flow through a single solver
// (_nurbs_interp_clamped_constrained).

function _nurbs_interp_clamped(points, degree, method,
                                deriv, start_deriv, end_deriv,
                                curvature, start_curvature, end_curvature,
                                corners, extra_pts=0, smooth=3, segment_params=undef) =
    let(n = len(points) - 1, p = degree, dim = len(points[0]))
    assert(n >= p,
           str("nurbs_interp (clamped): need at least ", p+1,
               " points for degree ", p, ", got ", n+1))
    let(
        eff_der  = _merge_deriv_list(n, deriv, dim=dim, start_deriv=start_deriv, end_deriv=end_deriv),
        eff_curv = _merge_curv_list(n, curvature, dim=dim, start_curvature=start_curvature, end_curvature=end_curvature),

        // C0 corner joints from NaN entries in eff_der and/or corners= list.
        // Must be interior points; cannot coincide with curvature constraints.
        nan_corners    = is_undef(eff_der) ? []
                       : [for (k = [0:1:n]) if (is_nan(eff_der[k])) k],
        explicit_corners = default(corners, []),
        corner_idxs    = deduplicate(sort(concat(nan_corners, explicit_corners))),
        has_corners    = len(corner_idxs) > 0,
        bad_corner_end = [for (k = corner_idxs) if (k == 0 || k == n) k],
        bad_corner_curv = is_undef(eff_curv) ? []
                        : [for (k = corner_idxs) if (!is_undef(eff_curv[k])) k],
        // Explicit corners= entries must not also carry a derivative constraint.
        // (NaN-in-deriv corners are fine — they ARE the corner syntax.)
        bad_corner_der  = is_undef(eff_der) ? []
                        : [for (k = explicit_corners)
                               if (!is_undef(eff_der[k]) && !is_nan(eff_der[k])) k],

        // Exclude NaN corner markers from the derivative-constraint count.
        has_any_der  = !is_undef(eff_der) &&
                       len([for (k = [0:1:n])
                                if (!is_undef(eff_der[k]) && !is_nan(eff_der[k])) k]) > 0,
        has_any_curv = !is_undef(eff_curv) &&
                       len([for (k = [0:1:n]) if (!is_undef(eff_curv[k])) k]) > 0,

        // Every curvature-constrained point must also have a derivative
        // constraint; the derivative direction defines the curve's tangent
        // and is required to orient the curvature normal.
        bad_curv_pts = is_undef(eff_curv) ? [] :
            [for (k = [0:1:n])
                if (!is_undef(eff_curv[k]) &&
                    (is_undef(eff_der) || is_undef(eff_der[k])))
                k]
    )
    assert(bad_corner_end == [],
           str("nurbs_interp: corner cannot be at the first or last point: ", bad_corner_end))
    assert(bad_corner_curv == [],
           str("nurbs_interp: curvature constraint cannot coincide with a corner at: ", bad_corner_curv))
    assert(bad_corner_der == [],
           str("nurbs_interp: derivative constraint cannot coincide with a corner at: ", bad_corner_der))
    assert(bad_curv_pts == [],
           str("nurbs_interp: curvature constraint requires a derivative constraint ",
               "at the same point(s): ", bad_curv_pts))
    has_corners
      ? _nurbs_interp_clamped_corners(points, p, method, eff_der, eff_curv, corner_idxs,
                                       extra_pts=extra_pts, smooth=smooth)
      : let(params = is_def(segment_params) ? segment_params : _interp_params(points, method))
        (has_any_der || has_any_curv || extra_pts > 0)
        ? _nurbs_interp_clamped_constrained(points, p, params, eff_der, eff_curv, extra_pts, smooth)
        : _nurbs_interp_clamped_basic(points, p, params);


// Basic clamped interpolation (no derivatives).
// n+1 points -> n+1 control points.

function _nurbs_interp_clamped_basic(points, p, params) =
    let(
        n       = len(points) - 1,
        M       = n + 1,
        dim     = len(points[0]),
        int_kn  = _avg_knots_interior(params, p),
        U_full  = _full_clamped_knots(int_kn, p),
        N_mat   = _collocation_matrix(params, n, p, U_full),
        control = linear_solve(N_mat, points),
        knots   = [0, each int_kn, 1]
    )
    assert(control != [],
           "nurbs_interp (clamped): singular collocation matrix")
    [control, knots, 0];


// Assemble independently-solved clamped corner segments into one B-spline.
//
// All segments must be degree p.  Returns [ctrl, xknots, 0] — the standard
// non-segmented result format that callers can pass directly to nurbs_curve /
// debug_nurbs with type="clamped".
//
// BOSL2 clamped knot convention: nurbs_curve() takes xknots of length
//   len(control) - degree + 1
// and internally prepends (degree) zeros and appends (degree) ones to form
// the full clamped knot vector.  For a C0 corner at global parameter s_c,
// s_c must appear exactly p times in xknots (giving multiplicity p in the
// full vector = C^0 continuity for degree p).
//
// Segment local knots seg[1] = [0, int_kn..., 1] are remapped to the
// segment's global parameter interval [s_a, s_b] using
//   k_global = s_a + (s_b - s_a) * k_local
// which is consistent with any chord-proportional parameterization.

function _combine_corner_segs(segments, params, corner_idxs, p) =
    let(
        n_segs  = len(segments),
        // Global parameter at each corner junction.
        cpar    = [for (c = corner_idxs) params[c]],
        // Global interval [s_a, s_b] for each segment.
        seg_sa  = [for (s = [0:1:n_segs-1]) s == 0         ? 0    : cpar[s-1]],
        seg_sb  = [for (s = [0:1:n_segs-1]) s == n_segs-1  ? 1    : cpar[s]  ],
        // Per-segment interior knots (exclude leading 0 and trailing 1),
        // remapped from local [0,1] to the segment's global interval.
        seg_gi  = [for (s = [0:1:n_segs-1])
            let(
                loc = [for (i = [1:1:len(segments[s][1])-2]) segments[s][1][i]],
                sa  = seg_sa[s],
                sb  = seg_sb[s]
            )
            [for (k = loc) sa + (sb - sa) * k]
        ],
        // Build combined xknots:
        //   [0, seg0_int, corner0^p, seg1_int, corner1^p, ..., segN_int, 1]
        interior = [for (s = [0:1:n_segs-1])
            each concat(
                seg_gi[s],
                s < n_segs-1 ? repeat(cpar[s], p) : []
            )
        ],
        xknots  = [0, each interior, 1],
        // Combined control points: all of seg0, then seg[1:1:] for each later seg.
        // The first control point of seg s (s >= 1) equals the last of seg s-1
        // because both are the clamped-endpoint interpolant of the shared corner
        // data point — so we drop the duplicate.
        ctrl = [
            each segments[0][0],
            for (s = [1:1:n_segs-1])
                for (j = [1:1:len(segments[s][0])-1])
                    segments[s][0][j]
        ]
    )
    [ctrl, xknots, 0];


// Clamped interpolation with C0 corner joints.
//
// NaN entries in eff_der mark corners: the curve is split into independent
// clamped segments at each corner index.  Each segment is solved at the
// highest degree possible: min(p, m-1) where m is the segment point count.
// Degree reduction silently handles short segments (e.g. only 2 or 3 data
// points between adjacent corners).
//
// Segments that needed degree reduction are degree-elevated back to p
// via nurbs_elevate_degree() so that all segments can be assembled into
// a single clamped B-spline.  Elevated segments preserve their original
// lower-degree shape but have higher knot multiplicity, so they are
// less smooth at interior knots than natively degree-p segments.

function _nurbs_interp_clamped_corners(points, p, method, eff_der, eff_curv, corner_idxs,
                                       extra_pts=0, smooth=3) =
    let(
        n          = len(points) - 1,
        params     = _interp_params(points, method),
        seg_bounds = [0, each corner_idxs, n],
        n_segs     = len(seg_bounds) - 1,
        // Distribute extra_pts across eligible segments proportionally to
        // their control-point count (= data-point count = seg_sizes[s]+1).
        // Eligible = segments with seg_p >= 3, or seg_p == 2 when smooth == 1.
        // Linear (seg_p==1) and quadratic with smooth!=1 get 0 extra_pts.
        seg_sizes   = [for (s = [0:1:n_segs-1])
                           seg_bounds[s+1] - seg_bounds[s]],
        seg_degrees = [for (sz = seg_sizes) min(p, sz)],
        // Weight = control-point count for eligible segments, 0 for ineligible.
        seg_weights = [for (s = [0:1:n_segs-1])
                           let(sp = seg_degrees[s])
                           (sp >= 3 || (sp == 2 && smooth == 1))
                             ? seg_sizes[s] + 1 : 0],
        total_weight = max(1, sum(seg_weights)),
        // Round up per-segment allocation so total >= extra_pts.
        seg_extra   = extra_pts == 0 ? repeat(0, n_segs)
                    : [for (s = [0:1:n_segs-1])
                           seg_weights[s] == 0 ? 0
                           : ceil(extra_pts * seg_weights[s] / total_weight)],
        raw_segments = [for (s = [0:1:n_segs-1])
            let(
                i0       = seg_bounds[s],
                i1       = seg_bounds[s+1],
                seg_pts  = [for (k = [i0:1:i1]) points[k]],
                // Recomputing distances here would lose turns at the cut and
                // change the chord range used by dynamic parameterization.
                width    = params[i1] - params[i0],
                local_u  = [for (k = [i0:1:i1]) (params[k] - params[i0]) / width],
                // Reduce degree if the segment has fewer than p+1 points.
                seg_p    = seg_degrees[s],
                // Replace NaN corner markers with undef at shared endpoints.
                seg_der  = is_undef(eff_der) ? undef
                         : [for (k = [i0:1:i1])
                                is_nan(eff_der[k]) ? undef : eff_der[k]],
                seg_curv = is_undef(eff_curv) ? undef
                         : [for (k = [i0:1:i1]) eff_curv[k]],
                r        = _nurbs_interp_clamped(seg_pts, seg_p, method,
                                                 seg_der, undef, undef,
                                                 seg_curv, undef, undef,
                                                 extra_pts=seg_extra[s],
                                                 smooth=smooth, segment_params=local_u)
            )
            [r[0], r[1], seg_p]   // [control, knots, degree]
        ],
        // Degree-elevate short segments to the full degree p.
        segments = [for (seg = raw_segments)
            seg[2] == p ? seg
            : let(elev = nurbs_elevate_degree(seg[0], seg[2], seg[1],
                              type="clamped", times=p - seg[2]))
              [elev[2], elev[3], p]
        ]
    )
    _combine_corner_segs(segments, params, corner_idxs, p);


// General clamped interpolation with per-point derivative and/or curvature
// constraints.
//
// eff_der:  list of n+1 first-derivative specs (undef = unconstrained).
// eff_curv: list of n+1 curvature specs (undef = unconstrained).
//           dim=2: signed scalar κ.  dim≥3: curvature vector.
//
// Uses Method A (expanded-parameter knot averaging, P&T §9.2.2): for each
// constraint at index k, duplicate params[k] in an expanded sequence ũ —
// once per constraint type (deriv and curvature each add one duplication per
// constrained point).  This provides one extra DOF per extra constraint.

function _nurbs_interp_clamped_constrained(points, p, params, eff_der, eff_curv,
                                            extra_pts=0, smooth=3) =
    let(
        n         = len(points) - 1,
        dim       = len(points[0]),
        path_len  = path_length(points),
        path_len2 = path_len * path_len,
        // First-derivative specs: [index, C'(t) vector].
        // eff_der entries are already dim-projected by _nurbs_interp_clamped.
        der_specs = is_undef(eff_der) ? []
                  : [for (k = [0:1:n]) if (!is_undef(eff_der[k]))
                        [k, eff_der[k] * path_len]],

        // Curvature specs: [index, C''(t) vector].
        // eff_der and eff_curv are already dim-projected.
        // Tangent from eff_der[k] when available; otherwise estimated from chord.
        // Speed² from |eff_der[k]|² × path_len² when derivative given.
        curv_specs = is_undef(eff_curv) ? []
                   : [for (k = [0:1:n]) if (!is_undef(eff_curv[k]))
                          let(
                              t_from_der = is_undef(eff_der) ? undef : eff_der[k],
                              tang_dir   = !is_undef(t_from_der) ? t_from_der
                                         : k == 0 ? points[1] - points[0]
                                         : k == n ? points[n] - points[n-1]
                                         :          points[k+1] - points[k-1],
                              v2         = !is_undef(t_from_der)
                                         ? path_len2 * (t_from_der * t_from_der)
                                         : path_len2
                          )
                          [k, _curv_to_d2(eff_curv[k], tang_dir, dim, v2)]
                      ],

        n_extra_der  = len(der_specs),
        n_extra_curv = len(curv_specs),
        _chk_curv_deg = assert(n_extra_curv == 0 || p >= 2,
                               "nurbs_interp: curvature constraints require degree >= 2"),
        n_constraint = n_extra_der + n_extra_curv,

        // Build knots: average data params, insert at constraint spans,
        // then insert extra_pts more at widest spans.
        base_int       = _avg_knots_interior(params, p),
        base_bar       = [0, each base_int, 1],
        constraint_ts  = [for (spec = der_specs) params[spec[0]],
                          for (spec = curv_specs) params[spec[0]]],
        after_constr   = _insert_constraint_knots(base_bar, constraint_ts),
        // For extra_pts, insert knots at midpoints of the widest spans.
        // _widest_span_params silently caps the request at the available span count.
        extra_ts       = extra_pts == 0 ? []
                       : _widest_span_params(after_constr, extra_pts),
        aug_bar_raw    = _insert_constraint_knots(after_constr, extra_ts),
        n_spans_pre    = len(aug_bar_raw) - 1,
        aug_bar_pre    = _fix_tiny_spans(aug_bar_raw, n_spans_pre),

        // Split any knot span that contains multiple data parameters.
        // Without this, two data points in the same span produce a
        // rank-deficient collocation matrix (Schoenberg-Whitney condition).
        occ_splits     = _span_split_params(aug_bar_pre, params),
        n_occ          = len(occ_splits),
        M              = n + 1 + n_constraint + len(extra_ts) + n_occ,
        aug_bar        = n_occ == 0 ? aug_bar_pre
                       : _fix_tiny_spans(
                             sort([each aug_bar_pre, each occ_splits]),
                             n_spans_pre + n_occ),
        int_kn         = [for (i = [1:1:len(aug_bar)-2]) aug_bar[i]],
        U_full         = _full_clamped_knots(int_kn, p),

        // Constraint matrix A: interpolation + derivative + curvature rows.
        // Dimensions: N_rows × M  where N_rows = (n+1) + n_constraint.
        N_rows = n + 1 + n_constraint,

        // Interpolation rows: N_{j,p}(t_k)
        interp_rows = [for (k = [0:1:n]) _basis_row(params[k], p, U_full, M)],

        // First-derivative rows: N'_{j,p}(t_k)
        deriv_rows = [for (spec = der_specs)
            let(k = spec[0])
            [for (j = [0:1:M-1]) _dnip(j, p, params[k], U_full)]
        ],

        // Second-derivative rows: N''_{j,p}(t_k)
        curv_rows = [for (spec = curv_specs)
            let(k = spec[0])
            [for (j = [0:1:M-1]) _d2nip(j, p, params[k], U_full)]
        ],

        A_constr = [each interp_rows, each deriv_rows, each curv_rows],
        rhs_constr = [each points,
                      for (spec = der_specs)  spec[1],
                      for (spec = curv_specs) spec[1]],

        knots   = [0, each int_kn, 1]
    )
    // When M == N_rows (square), try direct solve first.
    // When M > N_rows (underdetermined from extra_pts or span splits),
    // use null-space method: exact constraints + minimum-energy smoothing.
    let(
        direct = M == N_rows ? linear_solve(A_constr, rhs_constr) : []
    )
    direct != []
    ? [direct, knots, 0]
    : let(
        R    = _regularization_matrix(M, smooth, p, U_full),
        control = _nullspace_solve(R, A_constr, rhs_constr)
      )
      assert(!is_undef(control),
             "nurbs_interp (clamped+constrained): rank-deficient constraint matrix")
      [control, knots, 0];

// ---------- INTERNAL FUNCTIONS ------------
//
// ---------- CLOSED interpolation ----------

function _nurbs_interp_closed(points, degree, method, deriv, curvature,
                               corners, extra_pts=0, smooth=3) =
    let(n = len(points), p = degree, dim = len(points[0]))
    assert(n >= p + 1,
           str("nurbs_interp (closed): need at least ", p+1,
               " points for degree ", p, ", got ", n))
    let(
        // Detect C0 corners from NaN entries in the RAW deriv list before projection,
        // since _merge_deriv_list would leave NaN entries intact but we detect them here.
        nan_corners      = is_undef(deriv) ? []
                         : [for (k = [0:1:n-1]) if (is_nan(deriv[k])) k],
        explicit_corners = default(corners, []),
        corner_idxs      = deduplicate(sort(concat(nan_corners, explicit_corners))),
        has_corners      = len(corner_idxs) > 0,

        // Project derivative and curvature lists (handles BOSL2 direction constants, etc.)
        eff_der  = _merge_deriv_list(n-1, deriv, dim=dim),
        eff_curv = _merge_curv_list(n-1, curvature, dim=dim),

        has_dl = !is_undef(eff_der) &&
                 len([for (k = [0:1:n-1])
                          if (!is_undef(eff_der[k]) && !is_nan(eff_der[k])) k]) > 0,
        has_cl = !is_undef(eff_curv) &&
                 len([for (k = [0:1:n-1]) if (!is_undef(eff_curv[k])) k]) > 0,

        // Every curvature-constrained point must also have a derivative constraint.
        bad_curv_pts = is_undef(eff_curv) ? [] :
            [for (k = [0:1:n-1])
                if (!is_undef(eff_curv[k]) &&
                    (is_undef(eff_der) || is_undef(eff_der[k])))
                k],
        // Curvature at a corner is not allowed.
        bad_corner_curv = is_undef(eff_curv) ? []
                        : [for (k = corner_idxs) if (!is_undef(eff_curv[k])) k],
        // Derivative at an explicit corner is not allowed.
        bad_corner_der  = is_undef(eff_der) ? []
                        : [for (k = explicit_corners)
                               if (!is_undef(eff_der[k]) && !is_nan(eff_der[k])) k]
    )
    assert(bad_curv_pts == [],
           str("nurbs_interp: curvature constraint requires a derivative constraint ",
               "at the same point(s): ", bad_curv_pts))
    assert(bad_corner_curv == [],
           str("nurbs_interp: curvature constraint cannot coincide with a corner at: ",
               bad_corner_curv))
    assert(bad_corner_der == [],
           str("nurbs_interp: derivative constraint cannot coincide with a corner at: ",
               bad_corner_der))
    // Basic and constrained solvers handle rotation search internally.
    // Corner case uses its own rotation (to the first corner).
    has_corners
      ? _nurbs_interp_closed_corners(points, p, method, eff_der, eff_curv, corner_idxs,
                                      extra_pts=extra_pts, smooth=smooth)
      : (has_dl || has_cl || extra_pts > 0)
        ? let(
              _raw_c = _closed_constrained_solve(points, p, method, eff_der, eff_curv,
                                                  0, extra_pts, smooth),
              _chk   = assert(!is_undef(_raw_c),
                              "nurbs_interp (closed+constrained): rank-deficient constraint matrix")
          ) _raw_c
        : _nurbs_interp_closed_basic(points, p, method, smooth);


// Closed interpolation with C0 corner joints.
//
// Converts the closed-with-corners problem into a clamped-with-corners
// problem: rotate data so the first corner is at the start, duplicate
// that point at the end to close the loop, remap remaining corners to
// the rotated frame, and delegate to _nurbs_interp_clamped_corners.
//
// The result is a clamped B-spline whose first and last control points
// coincide at the corner point.  r[3] = "clamped" tells convenience
// functions to render with type="clamped" instead of "closed".

function _nurbs_interp_closed_corners(points, p, method, deriv, curvature,
                                       corner_idxs, extra_pts=0, smooth=3) =
    let(
        n   = len(points),   // n points (0..n-1), no repeat
        rot = corner_idxs[0],

        // Augmented point list: rotated + closing duplicate of first corner.
        aug_pts = [for (k = [0:1:n-1]) points[(k + rot) % n],
                   points[rot]],

        // Remap remaining corners to rotated frame.
        rot_corners = sort([for (i = [1:1:len(corner_idxs)-1])
                               (corner_idxs[i] - rot + n) % n]),

        // Rotate and augment deriv list.
        // NaN at the rotation point (now start/end) is cleaned to undef
        // since the corner is handled structurally by the clamped endpoints.
        aug_der = is_undef(deriv) ? undef :
            let(rd = [for (k = [0:1:n-1]) deriv[(k + rot) % n]],
                d0 = is_nan(rd[0]) ? undef : rd[0])
            [d0, for (k = [1:1:n-1]) rd[k], d0],

        // Rotate and augment curvature list.
        aug_curv = is_undef(curvature) ? undef :
            let(rc = [for (k = [0:1:n-1]) curvature[(k + rot) % n]])
            [rc[0], for (k = [1:1:n-1]) rc[k], rc[0]],

        // Solve as clamped with corners.
        result = _nurbs_interp_clamped_corners(aug_pts, p, method,
                                                aug_der, aug_curv,
                                                rot_corners,
                                                extra_pts=extra_pts,
                                                smooth=smooth)
    )
    // Return with the original rotation index and type override.
    [result[0], result[1], rot, "clamped"];


// Returns the maximum number of parameters that fall in any single active
// knot span for cyclic rotation r.  A value of 1 is ideal (one parameter
// per span); values > 1 indicate span collisions that may (but do not
// always) cause a singular collocation matrix.

function _periodic_samples(averaged,knots,p) =
    [for (t=averaged[1]) let(v=t-knots[p]) v-floor(v)];

function _closed_rotation_collision_count(points, n, p, method, r) =
    let(
        pts = select(points, r, r + n - 1),
        rp  = _interp_params(pts, method, closed=true),
        avg = _avg_knots_periodic(rp,p),
        bk  = _fix_tiny_spans(avg[0], n),
        U   = _full_closed_knots(bk, n, p),
        ps  = add_scalar(_periodic_samples(avg,bk,p), bk[p])
    )
    max([for (k = [0:1:n-1])
            len([for (t = ps) if (t >= U[p+k] && t < U[p+k+1]) t])
        ]);


// Find the best seam rotation for closed curve interpolation.
// The chord-ratio heuristic (argmax d[i+1]/d[i] + 1) is tried first.
// If it has span collisions, all n rotations are scored by collision
// count and the one with the fewest collisions is chosen.  Mild
// collisions (max 2 params per span) often still produce a non-singular
// system, so the final check is deferred to linear_solve().

function _find_closed_rotation(points, n, p, method) =
    let(
        chords     = path_segment_lengths(points, closed=true),
        ratios     = [for (i = [0:1:n-1]) chords[(i+1)%n] / max(chords[i], 1e-15)],
        rot0       = (max_index(ratios) + 1) % n
    )
    _closed_rotation_collision_count(points, n, p, method, rot0) <= 1
      ? rot0
      : let(
            scores = [for (i = [0:1:n-1])
                         [_closed_rotation_collision_count(points, n, p, method, i), i]],
            best   = min_index([for (s = scores) s[0]])
        )
        scores[best][1];


// Solve a basic closed interpolation for a specific rotation.
// Returns [control, bar_knots, rot] or undef if singular.

function _closed_basic_solve(points, n, p, method, rot, smooth=3) =
    let(
        dim        = len(points[0]),
        pts        = select(points, rot, rot + n - 1),
        raw_params = _interp_params(pts, method, closed=true),
        avg        = _avg_knots_periodic(raw_params,p),
        bar_knots  = _fix_tiny_spans(avg[0], n),
        public_u   = _periodic_samples(avg,bar_knots,p),
        U_full     = _full_closed_knots(bar_knots, n, p),
        params     = add_scalar(public_u, bar_knots[p]),
        N_mat      = _collocation_matrix_periodic(params, n, p, U_full),
        control    = linear_solve(N_mat, pts)
    )
    control != [] ? [control, bar_knots, rot, public_u]
    : // Singular — fall back to constrained optimization.
      let(
        M    = n,
        R    = _regularization_matrix(M, smooth, p, U_full, periodic=true),
        ctrl = _nullspace_solve(R, N_mat, pts)
      )
      is_undef(ctrl) ? undef : [ctrl, bar_knots, rot, public_u];


// Basic closed interpolation — start-point independent.
//
// Implements the cyclic chord-length parameterization and cyclic knot
// averaging of Piegl & Tiller §9.2.4.  In exact arithmetic the resulting
// curve is the same regardless of which data point is listed first; only
// the parametric origin changes (the curve is just reparameterized).
// The chord-ratio heuristic selects the starting rotation.

function _nurbs_interp_closed_basic(points, p, method, smooth=3) =
    let(
        n       = len(points),
        rot0    = _find_closed_rotation(points, n, p, method),
        result0 = _closed_basic_solve(points, n, p, method, rot0, smooth)
    )
    assert(!is_undef(result0),
           "nurbs_interp (closed): singular system — try adding extra_pts= to relax the knot structure")
    result0;


// Solve a constrained closed interpolation for a specific rotation.
// Returns [control, aug_bar, rot] or undef if singular.
//
// eff_der:  list of n first-derivative specs (undef = unconstrained).
// eff_curv: list of n curvature specs (undef = unconstrained).
//           dim=2: signed scalar κ or 2D vector.  dim≥3: curvature vector.
//
// Knot construction: standard periodic averaging of N data params,
// then insert one knot per constraint at the midpoint of the span
// containing its parameter (largest span first).
// M control points use standard BOSL2 periodic aliasing:
// B_j(t) = N_j(t) + (j<p ? N_{j+M}(t) : 0), and likewise for derivatives.

function _closed_constrained_solve(points, p, method, eff_der, eff_curv, rot,
                                    extra_pts=0, smooth=3) =
    let(
        n         = len(points),
        dim       = len(points[0]),
        path_len  = path_length(points, closed=true),
        path_len2 = path_len * path_len,

        // Rotate data, deriv, and curvature lists by the same offset so constraint
        // associations are preserved after rotation.
        pts    = select(points,  rot, rot + n - 1),
        der_r  = is_undef(eff_der)  ? undef : select(eff_der,  rot, rot + n - 1),
        curv_r = is_undef(eff_curv) ? undef : select(eff_curv, rot, rot + n - 1),

        raw_params = _interp_params(pts, method, closed=true),

        // First-derivative specs: [index, C'(t) vector].
        // eff_der entries are already dim-projected by _nurbs_interp_closed.
        der_specs = is_undef(der_r) ? []
                  : [for (k = [0:1:n-1]) if (!is_undef(der_r[k]))
                        [k, der_r[k] * path_len]],

        // Curvature specs: [index, C''(t) vector].
        // eff_curv entries are already dim-projected by _nurbs_interp_closed.
        // Tangent from explicit derivative (required by caller; validated upstream).
        curv_specs = is_undef(curv_r) ? []
                   : [for (k = [0:1:n-1]) if (!is_undef(curv_r[k]))
                          let(
                              tang_dir = der_r[k],
                              v2       = path_len2 * (tang_dir * tang_dir)
                          )
                          [k, _curv_to_d2(curv_r[k], tang_dir, dim, v2)]
                      ],

        n_extra_der  = len(der_specs),
        n_extra_curv = len(curv_specs),
        _chk_curv_deg = assert(n_extra_curv == 0 || p >= 2,
                               "nurbs_interp: curvature constraints require degree >= 2"),
        n_constraint = n_extra_der + n_extra_curv,

        // Build bar_knots: standard periodic averaging of N data
        // params, then insert knots for constraints and extra_pts.
        averaged       = _avg_knots_periodic(raw_params,p),
        base_bar       = averaged[0],
        constraint_idxs = [for (spec = der_specs) spec[0],
                           for (spec = curv_specs) spec[0]],
        constraint_ts  = [for (k = constraint_idxs) averaged[1][k]],
        after_constr   = _insert_constraint_knots(base_bar, constraint_ts),
        // _widest_span_params silently caps the request at the available span count.
        extra_ts       = extra_pts == 0 ? []
                       : _widest_span_params(after_constr, extra_pts),
        aug_bar_raw    = _insert_constraint_knots(after_constr, extra_ts),
        // M_pre = span count of aug_bar_raw.  Use len()-1 rather than
        // n+n_constraint+extra_pts so it reflects the actual knots inserted.
        M_pre          = len(aug_bar_raw) - 1,
        aug_bar_pre    = _fix_tiny_spans(aug_bar_raw, M_pre),

        // Split any knot span that contains multiple data parameters.
        // Without this, two data points in the same span produce a
        // rank-deficient collocation matrix (§9.2.1 Schoenberg-Whitney).
        occ_splits     = _span_split_params(aug_bar_pre, averaged[1]),
        n_occ          = len(occ_splits),
        M              = M_pre + n_occ,
        aug_bar        = n_occ == 0 ? aug_bar_pre
                       : _fix_tiny_spans(
                             sort([each aug_bar_pre, each occ_splits]),
                             M),
        T              = aug_bar[M],
        U_full         = _full_closed_knots(aug_bar, M, p),

        // Solve at the same periodic parameters returned to the caller.
        public_u = _periodic_samples(averaged,aug_bar,p),
        params = add_scalar(public_u,aug_bar[p]),

        // Constraint matrix A: interpolation + derivative + curvature rows.
        N_rows = n + n_constraint,

        // Interpolation rows: aliased basis for M control points
        interp_rows = [for (k = [0:1:n-1]) _basis_row_periodic(params[k], p, U_full, M)],

        // First-derivative rows: aliased derivative basis
        deriv_rows = [for (spec = der_specs)
            let(k = spec[0])
            [for (j = [0:1:M-1])
                _dnip(j, p, params[k], U_full)
              + (j < p ? _dnip(j + M, p, params[k], U_full) : 0)
            ]
        ],

        // Second-derivative rows: aliased second-derivative basis
        curv_rows = [for (spec = curv_specs)
            let(k = spec[0])
            [for (j = [0:1:M-1])
                _d2nip(j, p, params[k], U_full)
              + (j < p ? _d2nip(j + M, p, params[k], U_full) : 0)
            ]
        ],

        A_constr = [each interp_rows, each deriv_rows, each curv_rows],
        rhs_constr = [each pts,
                      for (spec = der_specs)  spec[1],
                      for (spec = curv_specs) spec[1]]
    )
    // When M == N_rows (square), try direct solve first.
    // When M > N_rows (underdetermined from extra_pts or span splits),
    // use null-space method: exact constraints + minimum-energy smoothing.
    let(
        direct = M == N_rows ? linear_solve(A_constr, rhs_constr) : []
    )
    direct != []
    ? [direct, aug_bar, rot, public_u]
    : let(
        R    = _regularization_matrix(M, smooth, p, U_full, periodic=true),
        ctrl = _nullspace_solve(R, A_constr, rhs_constr)
      )
      is_undef(ctrl) ? undef : [ctrl, aug_bar, rot, public_u];



// Interpolation System Builder (shared by curve & surface)

// Builds the collocation matrix and BOSL2-format knots for a single
// parameterized direction.  Returns [N_mat, bosl2_knots].

function _build_interp_system(params, p, type, extra_pts=0) =
    type == "clamped" ? _build_clamped_system(params, p, extra_pts)
  :                     _build_closed_system(params, p, extra_pts);

function _build_clamped_system(params, p, extra_pts=0) =
    let(
        n       = len(params) - 1,
        int_kn  = _avg_knots_interior(params, p),
        base_bar = [0, each int_kn, 1]
    )
    extra_pts == 0
    ? let(
        U_full = _full_clamped_knots(int_kn, p),
        N_mat  = _collocation_matrix(params, n, p, U_full),
        knots  = [0, each int_kn, 1]
      )
      [N_mat, knots]
    : let(
        extra_ts    = _widest_span_params(base_bar, extra_pts),
        aug_bar_raw = _insert_constraint_knots(base_bar, extra_ts),
        occ_splits  = _span_split_params(aug_bar_raw, params),
        n_occ       = len(occ_splits),
        // Use len(extra_ts), not extra_pts: _widest_span_params silently caps
        // the request at the number of available spans.
        M           = n + 1 + len(extra_ts) + n_occ,
        aug_bar_merged = n_occ == 0 ? aug_bar_raw
                       : sort([each aug_bar_raw, each occ_splits]),
        aug_bar     = _fix_tiny_spans(aug_bar_merged, len(aug_bar_merged) - 1),
        aug_int     = [for (i = [1:1:len(aug_bar)-2]) aug_bar[i]],
        U_full      = _full_clamped_knots(aug_int, p),
        // Rectangular (n+1) × M matrix: n+1 data rows, M control columns.
        N_mat       = [for (k = [0:1:n]) _basis_row(params[k], p, U_full, M)],
        knots       = [0, each aug_int, 1]
      )
      [N_mat, knots];

function _build_closed_system(params, p, extra_pts=0) =
    let(
        n = len(params),
        avg = _avg_knots_periodic(params,p),
        base = _fix_tiny_spans(avg[0], n),
        extra = _widest_span_params(base,extra_pts),
        augmented = _insert_constraint_knots(base,extra),
        splits = extra_pts==0 ? [] : _span_split_params(augmented,avg[1]),
        m = n+len(extra)+len(splits),
        knots = _fix_tiny_spans(sort(concat(augmented,splits)),m),
        full = _full_closed_knots(knots,m,p),
        // Map the same periodic samples into the active knot window and the public domain.
        uv = _periodic_samples(avg,knots,p),
        matrix = [for(t=uv) _basis_row_periodic(knots[p]+t,p,full,m)]
    )
    [matrix,knots,uv];


// Build a clamped interpolation system with optional start/end first-derivative rows.
// Extends _build_clamped_system by adding one extra DOF and one extra matrix row
// for each active boundary (start and/or end).  Used for surface boundary tangents.
//
// has_sd / has_ed — whether a start / end derivative constraint is active.
// extra_pts — number of additional control points (widens the system).
// Returns [A_matrix, bosl2_knots].  Square when extra_pts==0, rectangular otherwise.
// Row order: interpolation rows (k=0..n), deriv_start (if any), deriv_end (if any).

function _build_clamped_system_with_derivs(params, p, has_sd, has_ed, extra_pts=0) =
    let(
        n       = len(params) - 1,
        n_extra = (has_sd ? 1 : 0) + (has_ed ? 1 : 0),
        // Average n+1 data params to get base interior knots, then
        // insert extra knots for boundary constraints.  Each insertion
        // bisects the span containing the constraint parameter
        // (largest span first).  Constraint params 0 and 1 land in
        // the first and last spans respectively.
        base_int      = _avg_knots_interior(params, p),
        base_bar      = [0, each base_int, 1],
        constraint_ts = [if (has_sd) params[0], if (has_ed) params[n]],
        after_constr  = _insert_constraint_knots(base_bar, constraint_ts),
        // Insert extra_pts knots at widest spans.
        extra_ts      = extra_pts == 0 ? []
                      : _widest_span_params(after_constr, extra_pts),
        aug_bar_raw   = extra_pts == 0 ? after_constr
                      : _insert_constraint_knots(after_constr, extra_ts),
        occ_splits    = extra_pts == 0 ? []
                      : _span_split_params(aug_bar_raw, params),
        n_occ         = len(occ_splits),
        M             = n + 1 + n_extra + len(extra_ts) + n_occ,
        aug_bar_merged = n_occ == 0 ? aug_bar_raw
                       : sort([each aug_bar_raw, each occ_splits]),
        aug_bar       = _fix_tiny_spans(aug_bar_merged, len(aug_bar_merged) - 1),
        int_kn      = [for (i = [1:1:len(aug_bar)-2]) aug_bar[i]],
        U_full      = _full_clamped_knots(int_kn, p),
        interp_rows = [for (k = [0:1:n]) _basis_row(params[k], p, U_full, M)],
        deriv_start = has_sd
                    ? [[for (j = [0:1:M-1]) _dnip(j, p, params[0], U_full)]]
                    : [],
        deriv_end   = has_ed
                    ? [[for (j = [0:1:M-1]) _dnip(j, p, params[n], U_full)]]
                    : [],
        knots       = [0, each int_kn, 1]
    )
    [[each interp_rows, each deriv_start, each deriv_end], knots];


// Precompute per-segment interpolation systems for edge-aware surface solves.
// All rows (or columns) share the same averaged parameterization, so the
// collocation matrices only need to be built once.
//
// params    = averaged parameter values for this direction
// p         = degree
// edge_idxs = sorted list of interior indices where C0 edges occur
// has_sd    = if true, first segment gets a start-derivative row
// has_ed    = if true, last  segment gets an end-derivative row
//
// Returns a list of [N_mat, xknots, seg_p, i0, i1, seg_sd, seg_ed]
// per segment, where seg_sd/seg_ed indicate whether that segment's
// system includes a derivative row.

function _build_edge_systems(params, p, edge_idxs,
                              has_sd=false, has_ed=false, extra_pts=0, label="") =
    let(
        n          = len(params) - 1,
        seg_bounds = [0, each edge_idxs, n],
        n_segs     = len(seg_bounds) - 1,

        // Pre-compute seg_p and available interior knot spans per segment.
        // For a segment with n_pts data points at degree seg_p, the averaged
        // interior knot vector has (n_pts-1) - seg_p entries = that many spans.
        seg_n_pts   = [for (s = [0:1:n_segs-1]) seg_bounds[s+1] - seg_bounds[s] + 1],
        seg_p_arr   = [for (npts = seg_n_pts) min(p, npts - 1)],
        avail_spans = [for (i = [0:1:n_segs-1])
                           max(0, seg_n_pts[i] - 1 - seg_p_arr[i])],
        total_avail = sum(avail_spans),
        k_use       = min(extra_pts, total_avail),

        // Emit one diagnostic when extra_pts exceeds the combined span budget.
        _echo = extra_pts > 0 && extra_pts > total_avail && label != ""
              ? echo(str("nurbs_interp_surface: extra_pts (", label, "-direction)=",
                         extra_pts, " exceeds available knot spans across ",
                         n_segs, " segment(s) (max ", total_avail, " total); ",
                         "reduced to ", total_avail, "."))
              : 0,

        // Distribute k_use proportionally to avail_spans, capped per segment.
        seg_ep = extra_pts == 0 || total_avail == 0 ? repeat(0, n_segs)
               : [for (s = [0:1:n_segs-1])
                     avail_spans[s] == 0 ? 0
                     : min(avail_spans[s],
                           ceil(k_use * avail_spans[s] / total_avail))]
    )
    [for (s = [0:1:n_segs-1])
        let(
            i0      = seg_bounds[s],
            i1      = seg_bounds[s+1],
            seg_par = [for (k = [i0:1:i1]) params[k]],
            // Remap to [0,1]
            t0      = seg_par[0],
            t1      = last(seg_par),
            span    = max(t1 - t0, 1e-15),
            local_p = [for (t = seg_par) (t - t0) / span],
            seg_p   = seg_p_arr[s],
            // Derivative extension requires at least seg_p+1 data points
            // (same minimum as basic interpolation); each derivative row
            // adds one control point and one equation, keeping the system
            // square.  Degree-reduced segments with fewer points silently
            // skip the constraint.
            n_pts   = seg_n_pts[s],
            seg_sd  = has_sd && s == 0          && n_pts >= seg_p + 1,
            seg_ed  = has_ed && s == n_segs - 1 && n_pts >= seg_p + 1,
            // extra_pts only applies when degree >= 2; silently skip for
            // degree-reduced (seg_p < 2) segments.
            cur_ep  = seg_p >= 2 ? seg_ep[s] : 0,
            sys     = (seg_sd || seg_ed)
                    ? _build_clamped_system_with_derivs(local_p, seg_p,
                                                        seg_sd, seg_ed, cur_ep)
                    : _build_interp_system(local_p, seg_p, "clamped", cur_ep)
        )
        [sys[0], sys[1], seg_p, i0, i1, seg_sd, seg_ed]
    ];


// Solve one row (or column) using precomputed edge-aware systems.
// Each segment is solved independently; short segments are degree-elevated.
// Results are assembled into a single clamped B-spline via _combine_corner_segs.
//
// systems    = list from _build_edge_systems
// data       = row/column data points (same length as params)
// params     = averaged parameter values
// edge_idxs  = edge index list (same as passed to _build_edge_systems)
// p          = target degree
// start_deriv  = derivative vector at start of first segment (undef if none)
// end_deriv    = derivative vector at end of last segment (undef if none)

function _solve_with_edges(systems, data, params, edge_idxs, p,
                            start_deriv=undef, end_deriv=undef, smooth=3) =
    let(
        raw_segments = [for (sys = systems)
            let(
                N_mat    = sys[0],
                knots    = sys[1],
                i0       = sys[3],
                i1       = sys[4],
                seg_p    = sys[2],
                seg_sd   = sys[5],
                seg_ed   = sys[6],
                seg_data = [for (k = [i0:1:i1]) data[k]],
                // dS/dlocal = dS/dglobal times the segment's parameter width.
                width    = params[i1]-params[i0],
                rhs      = concat(seg_data,
                                  seg_sd ? [width*start_deriv] : [],
                                  seg_ed ? [width*end_deriv]   : []),
                M        = len(N_mat[0]),
                N_rows   = len(rhs),
                // When M > N_rows the segment system is underdetermined (extra_pts).
                // Use null-space method: exact interpolation + minimum bending energy.
                ctrl = M > N_rows
                     ? let(
                         int_kn     = [for (i = [1:1:len(knots)-2]) knots[i]],
                         U_full     = _full_clamped_knots(int_kn, seg_p),
                         eff_smooth = (smooth == 3 && seg_p < 2) ? 2 : smooth,
                         R          = _regularization_matrix(M, eff_smooth, seg_p, U_full)
                       )
                       _nullspace_solve(R, N_mat, rhs)
                     : linear_solve(N_mat, rhs)
            )
            assert(ctrl != [] && !is_undef(ctrl),
                   str("nurbs_interp_surface: singular edge-segment system for rows/cols ",
                       i0, "-", i1, " (", i1-i0+1, " points, degree ", seg_p,
                       seg_sd ? ", start deriv" : "",
                       seg_ed ? ", end deriv" : "", ")"))
            [ctrl, knots, seg_p]
        ],
        // Degree-elevate short segments to full degree p.
        segments = [for (seg = raw_segments)
            seg[2] == p ? seg
            : let(elev = nurbs_elevate_degree(seg[0], seg[2], seg[1],
                              type="clamped", times=p - seg[2]))
              [elev[2], elev[3], p]
        ]
    )
    _combine_corner_segs(segments, params, edge_idxs, p);



// Compute per-point tangent vectors for a degenerate apex row or column.
// Returns true if all points in pts are collinear (lie on a single line).
// Computes the direction from first to last point, then checks that every
// intermediate point projects onto that line within eps.  Points that are
// all identical also pass (dn < eps branch).

// Returns true if all points in pts are coplanar (lie in a single plane).
// For 2D points always returns true.  For 3D: finds the plane through the
// first three non-collinear points (using their cross-product normal), then
// checks that all remaining points satisfy |dot(pt-p0, nhat)| < eps.
// Points that are all collinear (degenerate plane) also return true.

function _is_coplanar_pts(pts, eps=1e-10) =
    let(n = len(pts), dim = len(pts[0]))
    n <= 3 || dim <= 2 ? true
    : let(
        p0  = pts[0],
        d1  = pts[1] - p0,
        // Index of first point not collinear with pts[0..1].
        nc  = [for (i = [2:1:n-1])
                   let(c = cross(d1, pts[i] - p0))
                   if (norm(c) > eps) i][0]
    )
    is_undef(nc) ? true   // all collinear → trivially coplanar
    : let(
        normal = cross(d1, pts[nc] - p0),
        nhat   = normal / norm(normal)
    )
    max([for (pt = pts) abs((pt - p0) * nhat)]) < eps;


// Plane normal for a set of 3D points (returns 3D vector, or undef if collinear).
// Always returns [0,0,1] for 2D points.

function _pts_plane_normal(pts, eps=1e-10) =
    let(dim = len(pts[0]))
    dim <= 2
    ? [0, 0, 1]
    : let(
          p0 = pts[0],
          d1 = last(pts) - p0,
          nc = [for (i = [1:1:len(pts)-1])
                    let(c = cross(d1, pts[i] - p0))
                    if (norm(c) > eps) c][0]
      )
      is_undef(nc) ? undef : nc;


// Used to auto-generate first_row_deriv / last_row_deriv / first_col_deriv / last_col_deriv
// when normal1=/normal2= or flat_end1=/flat_end2= is supplied.
//
// Apex edge (all boundary points identical):
//   _apex_tangents(N, apex, ring)
//   N defines the symmetry axis (user-supplied vector); magnitude sets derivative scale.
//   Returns per-point outward vectors (apex→ring, projected ⊥ N) of magnitude norm(N).
//   Pass the negated result for an end (u=1 or v=1) apex; see caller.
//
// Coplanar edge (boundary points coplanar and span a plane, i.e. non-collinear):
//   _coplanar_inward_tangents(scales, edge, ring, periodic=false)
//   At each edge point computes a unit vector perpendicular to the polygon edge tangent,
//   lying in the edge plane, oriented toward the polygon interior.
//
//   Interior orientation uses polygon winding: the signed area of the edge polygon
//   projected onto the edge plane (via the area vector = Σ cross(edge[i], edge[(i+1)%n])).
//   If the area vector aligns with P_hat (CCW when viewed from P_hat) the interior is to
//   the LEFT of the traversal direction; cross(P_hat, T3) already points left and so is
//   the inward normal.  If CW (area vector opposes P_hat), cross(P_hat, T3) points right
//   (outward) and is negated.  This is robust for any non-convex polygon.
//
//   scales: scalar or per-point list; positive = inward (closes surface),
//           negative = outward (flares surface).  Same convention at start and end edges.
//   periodic=true uses wrapped central differences at the first/last point (for closed v/u).

function _apex_tangents(N, apex, ring) =
    let(
        mag   = norm(N),
        N_hat = N / max(mag, 1e-15)
    )
    [for (pt = ring)
        let(
            d      = pt - apex,
            d_perp = d - (d * N_hat) * N_hat,
            n_perp = norm(d_perp)
        )
        n_perp > 1e-12 ? mag * d_perp / n_perp : repeat(0, len(N))
    ];


function _coplanar_inward_tangents(scales, edge, ring, periodic=false) =
    let(
        n     = len(edge),
        dim   = len(edge[0]),
        P     = _pts_plane_normal(edge),
        zero  = repeat(0, dim),
        sc    = is_num(scales) ? repeat(scales, n) : scales
    )
    is_undef(P) ? repeat(zero, n)
    : let(
        P_hat    = P / norm(P),
        // Polygon area vector = Σ cross(edge[i], edge[(i+1)%n]).
        // Positive dot with P_hat → CCW when viewed from P_hat → interior is LEFT.
        // Negative dot                → CW                       → interior is RIGHT.
        area_vec = sum([for (i = [0:1:n-1])
                            cross(dim == 2 ? [edge[i][0],          edge[i][1],          0]
                                          :  edge[i],
                                  dim == 2 ? [edge[(i+1)%n][0],    edge[(i+1)%n][1],    0]
                                          :  edge[(i+1)%n])]),
        sign     = (area_vec * P_hat) >= 0 ? 1 : -1
    )
    [for (j = [0:1:n-1])
        let(
            jm   = periodic ? (j == 0   ? n-1 : j-1) : max(0,   j-1),
            jp   = periodic ? (j == n-1 ? 0   : j+1) : min(n-1, j+1),
            // Incoming and outgoing edge vectors (lifted to 3D for 2D input).
            seg1 = dim == 2 ? [edge[j][0]-edge[jm][0], edge[j][1]-edge[jm][1], 0]
                            :  edge[j] - edge[jm],
            seg2 = dim == 2 ? [edge[jp][0]-edge[j][0], edge[jp][1]-edge[j][1], 0]
                            :  edge[jp] - edge[j],
            s1   = norm(seg1),
            s2   = norm(seg2),
            // Inward normal to each adjacent edge (unit vector), using polygon
            // winding sign.  cross(P_hat, unit_edge) = 90° left rotation in plane.
            // Angle-bisector (average of unit normals) is length-independent, so
            // non-uniform sample spacing has no effect — unlike the chord-average
            // tangent method it replaces.
            n1   = s1 < 1e-12 ? undef : sign * cross(P_hat, seg1 / s1),
            n2   = s2 < 1e-12 ? undef : sign * cross(P_hat, seg2 / s2),
            bis  = is_undef(n1) ? n2 : is_undef(n2) ? n1 : n1 + n2,
            blen = is_undef(bis) ? 0 : norm(bis)
        )
        blen < 1e-12 ? zero
        : let(
            in3    = bis / blen,
            inward = dim == 2 ? [in3[0], in3[1]] : in3
        )
        sc[j] * inward
    ];

// Averaged parameterization for the u-direction (across rows).
// For each column, compute chord-length params, then average.

function _surface_params_u(points, method, periodic) =
    let(
        n_rows = len(points),
        n_cols = len(points[0]),
        col_params = [for (l = [0:1:n_cols-1])
            let(col = [for (k = [0:1:n_rows-1]) points[k][l]])
            _interp_params(col, method, closed=periodic)
        ],
        n_p = len(col_params[0])
    )
    [for (k = [0:1:n_p-1])
        sum([for (l = [0:1:n_cols-1]) col_params[l][k]]) / n_cols
    ];


// Averaged parameterization for the v-direction (across columns).
// For each row, compute chord-length params, then average.

function _surface_params_v(points, method, periodic) =
    let(
        n_rows = len(points),
        n_cols = len(points[0]),
        row_params = [for (k = [0:1:n_rows-1])
            _interp_params(points[k], method, closed=periodic)
        ],
        n_p = len(row_params[0])
    )
    [for (l = [0:1:n_p-1])
        sum([for (k = [0:1:n_rows-1]) row_params[k][l]]) / n_rows
    ];


// vim: expandtab tabstop=4 shiftwidth=4 softtabstop=4 nowrap
