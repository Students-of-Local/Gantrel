/////////////////////////////////////////////////////////////////////
// LibFile: nurbs.scad
//   B-Splines and Non-uniform Rational B-Splines (NURBS) are a way to represent smooth curves and smoothly curving
//   surfaces with a set of control points.  The curve or surface is defined by
//   the control points and a set of "knot" points.  The NURBS can be "clamped" in which case the curve passes through
//   the first and last point, or they can be "closed" in which case the first and last point are coincident.  Also possible
//   are "open" curves which do not necessarily pass through any of their control points.  Unlike Bezier curves, a NURBS
//   can have an unlimited number of control points and changes to the control points only affect the curve locally.
//   
// Includes:
//   include <BOSL2/std.scad>
//   include <BOSL2/nurbs.scad>
// FileGroup: Advanced Modeling
// FileSummary: NURBS and B-spline curves and surfaces.
//////////////////////////////////////////////////////////////////////


_BOSL2_NURBS = is_undef(_BOSL2_STD) && (is_undef(BOSL2_NO_STD_WARNING) || !BOSL2_NO_STD_WARNING) ?
       echo("Warning: nurbs.scad included without std.scad; dependencies may be missing\nSet BOSL2_NO_STD_WARNING = true to mute this warning.") true : true;

// Section: NURBS Curves

// Private helper: compute the internal control list, multiplicities,
// expanded knot vector, and public-u domain mapping used by nurbs_curve().
// Returns [control2, mult2, knot2, bound].
function _nurbs_param_info(control, degree, mult, type="clamped", knots) =
    let(
        uniform = is_undef(knots),
        dum = assert(in_list(type, ["closed","open","clamped"]), str("Unknown nurbs spline type: ", type))
              assert(type=="closed" || len(control)>=degree+1, str(type," nurbs requires at least degree+1 control points"))
              assert(is_undef(mult) || is_vector(mult), "mult must be a vector")
              0,
        badmult = is_undef(mult) ? []
                : [for(i=idx(mult)) if (!(
                                            is_int(mult[i])
                                              && mult[i]>0
                                              && (mult[i]<=degree
                                                   || (type!="closed"
                                                       && mult[i]==degree+1
                                                       && (i==0 || i==len(mult)-1)
                                                      )
                                                 )
                                           )) i],
        dummy0 = assert(badmult==[], str("mult vector should contain positive integers no larger than the degree, except at ends of open splines, ",
                                         "where degree+1 is allowed.  The mult vector has bad values at indices: ",badmult))
                 assert(is_undef(knots) || is_undef(mult) || len(mult)==len(knots), "If both mult and knots are given they must be vectors of the same length")
                 assert(is_undef(mult) || type!="clamped" || sum(mult)==len(control)-degree+1,
                        str("For clamped spline knot count (sum of multiplicity vector) must be ",len(control)-degree+1," but is instead ",
                            is_undef(mult)?0:sum(mult)))
                 assert(is_undef(mult) || type!="closed" || sum(mult)==len(control)+1,
                        str("For closed spline knot count (sum of multiplicity vector) must be ",len(control)+1," but is instead ",
                            is_undef(mult)?0:sum(mult)))
                 assert(is_undef(mult) || type!="open" || sum(mult)==len(control)+degree+1,
                        str("For open spline knot count (sum of multiplicity vector) must be ",len(control)+degree+1," but is instead ",
                            is_undef(mult)?0:sum(mult)))
                 assert(uniform || is_increasing(knots), "Knot vector must be increasing")
                 0,
        control2 = type=="open" ? control
                 : type=="clamped" ? control
                 : concat(control, select(control,count(degree))),
        mult2 = !uniform ? mult
              : type=="clamped" ? assert(is_undef(mult) || mult[0]==1 && last(mult)==1,"For clamped b-splines, first and last multiplicity must be 1")
                                  [degree+1,each slice(default(mult, repeat(1,len(control2)-degree+1)),1,-2),degree+1]
              : is_undef(mult) ? repeat(1,len(control2)+degree+1)
              : type=="open" ? mult
              : let(
                    lastmult = last(mult)+mult[0]-1,
                    dummy=assert(lastmult<=degree, "For closed spline, first and last knot multiplicity cannot total more than the degree+1"),
                    adjlast = [each select(mult,0,-2), lastmult]
                )
                _extend_knot_mult(adjlast,1,len(control2)+degree+1),
        // IMPORTANT: this must use mult2, not the raw input mult.
        knot2 = uniform && is_undef(mult2) ? lerpn(0,1,len(control2)+degree+1)
              : uniform ? [for(i=idx(mult2)) each repeat(i/(len(mult2)-1),mult2[i])]
              : let(
                    xknots = is_undef(mult2)? knots
                           : assert(len(mult2) == len(knots), "Knot vector and mult vector must be the same length")
                             [for(i=idx(mult2)) each repeat(knots[i], mult2[i])]
                )
                type=="open" ? assert(len(xknots)==len(control2)+degree+1, str("For open spline, knot vector with multiplicity must have length ",
                                                                        len(control2)+degree+1," but has length ", len(xknots)))
                               xknots
              : type=="clamped" ? assert(len(xknots) == len(control2)+1-degree, str("For clamped spline of degree ",degree,", knot vector with multiplicity must have length ",
                                                                        len(control2)+1-degree," but has length ", len(xknots)))
                                  assert(xknots[0]!=xknots[1] && last(xknots)!=select(xknots,-2),
                                         "For clamped spline, first and last knots cannot repeat (must have multiplicity one)")
                                  concat(repeat(xknots[0],degree), xknots, repeat(last(xknots),degree))
              : assert(len(xknots) == len(control2)+1-degree,  str("For closed spline, knot vector (including multiplicity) must have length ",
                                                                    len(control2)+1-degree," but has length ", len(xknots),control2))
                let(gmult=_calc_mult(xknots))
                assert(gmult[0]+last(gmult)<=degree+1, "For closed spline, first and last knot multiplicity together cannot total more than the degree+1")
                _extend_knot_vector(xknots,0,len(control2)+degree+1),
        bound = type=="clamped" ? undef
              : [knot2[degree], knot2[len(control2)]]
    )
    [control2, mult2, knot2, bound];




// Private helper: return the public-u breakpoints from _nurbs_param_info().
function _nurbs_breaks(degree, pinfo) =
    let(
        control = pinfo[0],
        knot    = pinfo[2],
        bound   = pinfo[3],
        tvals   = [
            for (i=[degree:1:len(control)-1])
                if (!approx(knot[i],knot[i+1])) knot[i],
            knot[len(control)]
        ]
    )
    is_undef(bound) ? tvals
  : [for (t=tvals) (t-bound[0])/(bound[1]-bound[0])];


// Function: nurbs_curve_breaks()
// Synopsis: Returns the parameter-space breakpoints of a NURBS curve.
// Topics: NURBS Curves
// See Also: nurbs_curve(), nurbs_length()
// Usage:
//   breaks = nurbs_curve_breaks(control, degree, [mult=], [type=], [knots=]);
//   breaks = nurbs_curve_breaks(nurbs_param_list);
// Description:
//   Returns the breakpoints of the curve in the public `u` parameter space `[0,1]`.
//   These are the parameter values where knot spans meet.  For `type="closed"` both
//   `0` and `1` are returned; they represent the same geometric point at the seam.
// Arguments:
//   control = list of control points in any dimension or a NURBS parameter list
//   degree = degree of NURBS
//   ---
//   mult = list of multiplicities of the knots.  Default: all 1
//   type = One of "clamped", "closed" or "open" to define end point handling of the spline.  Default: "clamped"
//   knots = List of knot values.  Default: uniform
// Example(2D,NoAxes): Show the breakpoints of a curve in parameter space
//   pts = [[13,43],[30,52],[49,22],[24,3]];
//   echo(nurbs_curve_breaks(pts, 2));
function nurbs_curve_breaks(control, degree, mult, type="clamped", knots) =
    is_list(control) && in_list(control[0], ["closed","open","clamped"]) ?
       assert(len(control)>=6, "Invalid NURBS parameter list")
       assert(num_defined([degree,mult,knots])==0,
              "Cannot give degree, mult or knots when you provide a NURBS parameter list")
       nurbs_curve_breaks(control[2], control[1], mult=control[4], type=control[0], knots=control[3])
  : _nurbs_breaks(degree, _nurbs_param_info(control, degree, mult, type, knots));



// Function: nurbs_curve()
// Synopsis: Computes one or more points (or derivatives) on a NURBS curve.
// SynTags: Path
// Topics: NURBS Curves
// See Also: debug_nurbs()
// Usage:
//   pts = nurbs_curve(control, degree, splinesteps, [mult=], [weights=], [type=], [knots=], [close_loop=]);
//   pts = nurbs_curve(control, degree, u=, [mult=], [weights=], [type=], [knots=], [close_loop=]);
//   dpts = nurbs_curve(control, degree, splinesteps, deriv=d, [two_sided=], [close_loop=], ...);
//   dpts = nurbs_curve(control, degree, u=, deriv=d, [two_sided=], [close_loop=], ...);
//   list = nurbs_curve(control, degree, splinesteps, deriv=[d1,d2,...], [two_sided=], [close_loop=], ...);
//   list = nurbs_curve(control, degree, u=, deriv=[d1,d2,...], [two_sided=], [close_loop=], ...);
// Description:
//   Compute the points specified by a NURBS curve.  You specify the NURBS by supplying the control points, knots and weights.
//   Only the control points are required.  The knots and weights default to uniform, in which case you get a uniform B-spline.
//   The length of `weights`, if given, must match the length of `control`.
//   You can specify endpoint behavior using the `type` parameter.  The default, "clamped", gives a curve which starts and
//   ends at the first and last control points and moves in the tangent direction to the first and last control point segments.
//   A "closed" curve is a one that starts where it ends.  An "open" spline is a generic curve that starts somewhere
//   in the middle of the control points. The "open" curve is less common; you only need this if you are managing the
//   knots and control points yourself to create your own clamped or closed curve, so avoid this type unless you know what you're doing.
//   Each of these types of curve require a different number of knots as described below.
//   .
//   The control points are the most important control over the shape
//   of the curve.  You must have at least degree+1 control points for clamped and open NURBS.  Don't confuse the degree of a
//   NURBS with its *order*:  the order of a NURBS, often called $p$, is degree+1.  Unlike a bezier, there is no maximum
//   number of control points.  A single NURBS is more like a bezier **path** than like a single bezier spline.
//   .
//   A NURBS or B-spline is a curve made from a moving average of several Bezier curves.  The knots specify when one Bezier fades
//   away to be replaced by the next one.  The knot list is a non-decreasing list of values that you specify using two parameters,
//   `knots` and `mult`.  In practice changing the knot values doesn't have a strong effect on the curve, so it usually suffices
//   to use a uniform knot vector, which is the default.  The major exception to this is repeated knot values.
//   At generic points in the NURBS, the curve is infinitely differentiable, but at a point that
//   corresponds to a knot, a NURBS with degree $d$ will have a $(d-1)\mathrm{th}$ derivative that is continuous.
//   However, if a value repeats in the knot vector that creates a knot with a multiplicity larger than 1, and each
//   repetition decreases the smoothness of the curve at the corresponding NURBS point by 1.  This means that
//   if the multiplicity equals the degree then the curve is not differentiable: it has a corner at the knot point.  Using the `mult` parameter
//   without giving `knots` allows you to give a vector of multiplicities, which produces a knot vector that is uniform
//   except it has some repeated knots.  A value of 1 in the `mult` vector means the knot is not repeated; a value of 2 means it is
//   repeated twice.  The multiplicity can be as large as the degree but no larger.  (A special exception is at the ends for open
//   NURBS, where multiplicity degree+1 is permitted.)  When you specify the multiplicity vector the total number of knots is the sum of that vector.  You can also list
//   the knots explicitly yourself.  The knots exist in the parameter space of the NURBS, but the knot values you give can cover any range;
//   they will be scaled to correspond properly to the NURBS parameter space: regardless of the knot values you give, the domain of evaluation
//   for u is always the interval [0,1], and it will be scaled to give the entire valid portion of the curve you have chosen.
//   .
//   For an open spline the number of knots must be `len(control)+degree+1`.  For a clamped spline the number of knots is `len(control)-degree+1`,
//   and for a closed spline you need `len(control)+1` knots.  If you are using the default uniform knots then the way to
//   ensure that you have the right number is to check that mult is not set or `sum(mult)` equals the correct value.
//   .
//   You can use this function to evaluate the NURBS at `u`, which can be a single point or a list of points.  You can also
//   use it to evaluate the NURBS over its entire domain by giving a splinesteps value.  This specifies the number of segments
//   to use between each knot and guarantees a point exactly at each knot.  This may be important if you set the knot multiplicity
//   to the degree somewhere in your curve, which creates a corner at the knot, because it guarantees a sharp corner regardless
//   of the number of points.  If you don't give `u` or `splinesteps` then `splinesteps=16` is used as the default evaluation.
//   .
//   Instead of providing separate parameters you can give a first parameter of the form of a NURBS parameter list: `[type, degree, control, knots, mult, weights]`.
//   .
//   **Derivatives:** The `deriv` parameter requests curve derivatives in addition to, or instead of, curve points.
//   - `deriv=0` (default) — returns the curve points, same as without the parameter.  The output is a flat list of points, backward-compatible with code that does not use `deriv`.
//   - `deriv=d` (positive integer) — returns a flat list of d-th derivative entries at each evaluation point, one entry per point.
//   - `deriv=[d1,d2,...]` (list of integers) — returns a list of lists.  Each element of the outer list corresponds to one entry of the `deriv` list, and contains the derivative entries of that order at every evaluation point.  The output order matches the order of the `deriv` list, so `deriv=[0,1,2]` gives `[curve_pts, first_derivs, second_derivs]`.
//   .
//   The derivative order must be non-negative and cannot exceed the curve degree.  When `u` is a single scalar and `deriv` is a list, the return value is a list of single entries (one per requested order) rather than a list of lists.
//   .
//   A NURBS curve need not be differentiable everywhere: at a knot of multiplicity m, derivatives
//   of order larger than degree−m generally do not exist because the left and right limits differ.
//   At a corner (m equal to the degree) already the first derivative jumps.  Because `splinesteps`
//   sampling places an evaluation point exactly at every knot, such points are hit routinely; in
//   particular `deriv=degree` does not exist at any interior knot unless the curve happens to be
//   smoother there than the multiplicity guarantees.  The `two_sided` parameter selects what is
//   returned at these points:
//   - `two_sided=false` (default) — every derivative entry is a single vector.  Where the requested
//     derivative does not exist, the entry is `NAN`.  You can detect these entries with `is_nan()`.
//     Note that NAN propagates silently through further arithmetic, so check for it before using
//     derivative values from a curve that may have corners.
//   - `two_sided=true` — every derivative entry is a list: a singleton `[d]` containing the
//     derivative vector at differentiable points, and a pair `[dleft, dright]` giving the one-sided
//     left and right derivatives at non-differentiable points.  Test `len(entry)==2` to detect the
//     non-differentiable points.
//   .
//   Whether a derivative exists is decided by comparing the two one-sided values, not from the knot
//   multiplicity alone, so a curve that is accidentally smoother than its knot multiplicity
//   guarantees is treated as differentiable.  At the domain endpoints of clamped and open curves
//   only one side of the curve exists, and the one-sided derivative is returned as the derivative
//   there (never NAN).  Closed curves are periodic, so both sides exist everywhere, including at
//   the seam.  A clamped or open curve whose first and last control points coincide is also treated
//   as periodic at its domain boundary — this is the case for a clamped curve built by gluing
//   segments end to end (as in the circle example below), and for the curve
//   {{nurbs_interp()}}(`closed=true`, `corners=`) returns, whose corners force a "clamped" type
//   NURBS that nonetheless starts and ends at the same corner point.  The `two_sided` parameter
//   affects only derivative orders 1 and higher: order-0 entries (curve points) are always plain
//   points.
//   .
//   For unweighted B-splines the derivatives are computed exactly using the difference-control-point method (Piegl & Tiller, "The NURBS Book", Algorithm A3.3).  For rational NURBS (when `weights` is given) the geometric derivatives are obtained from the homogeneous B-spline derivatives via the quotient-rule formula (Piegl & Tiller, Eq. 4.8 / Algorithm A4.2).
//   .
//   **Closed curves and point repetition:** For `type="closed"` with `splinesteps`, the default behavior (`close_loop=false`) omits the final curve point because the curve is periodic: u=0 and u=1 map to the same point. This is consistent with BOSL2's general convention of not repeating closing points. Set `close_loop=true` to include the final point explicitly, making the output path suitable for direct use with `polygon()`. This parameter only affects the output when using `splinesteps`; it has no effect when specifying explicit `u` values. For derivatives with `two_sided=true`, the seam point uses wraparound logic to obtain two-sided derivatives, so no information is lost even though the final point is not repeated in the default output.
// Arguments:
//   control = list of control points in any dimension or a NURBS parameter list
//   degree = degree of NURBS
//   splinesteps = evaluate whole spline with this number of segments between each pair of knots.  Default: 16 if `u` is not given
//   ---
//   u = list of values or range in the interval [0,1] where the NURBS should be evaluated
//   mult = list of multiplicities of the knots.  Default: all 1
//   weights = vector whose length is the same as control giving weights at each control point.  Default: all 1
//   type = One of "clamped", "closed" or "open" to define end point handling of the spline.  Default: "clamped"
//   knots = List of knot values.  Default: uniform
//   deriv = Integer or list of integers selecting which derivative orders to return.  0 = curve points.  Default: 0
//   two_sided = If true, return each derivative entry as a singleton `[d]` at differentiable points and as a pair `[dleft,dright]` of one-sided derivatives at non-differentiable points.  If false, return plain derivative vectors, with NAN where the derivative does not exist.  Default: false
//   close_loop = For `type="closed"`, if true include the final curve point (which coincides with the first point, making the output path explicitly closed).  If false, omit the final point.  Default: false
// Example(2D,NoAxes): Compute some points and draw a curve and also some specific points:
//   control = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   curve = nurbs_curve(control,2,splinesteps=16);
//   pts = nurbs_curve(control,2,u=[0.4,0.8]);
//   stroke(curve);
//   color("red")move_copies(pts) circle(r=1.5,$fn=16);
// Example(2D,NoAxes): Compute NURBS points and make a polygon
//   control = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   curve = nurbs_curve(control,2,splinesteps=16,type="closed");
//   polygon(curve);
// Example(2D,NoAxes): Simple quadratic uniform clamped b-spline with some points computed using splinesteps.  
//   pts = [[13,43],[30,52],[49,22],[24,3]];
//   debug_nurbs(pts,2);
//   npts = nurbs_curve(pts, 2, splinesteps=3);
//   color("red")move_copies(npts) circle(r=1);
// Example(2D,NoAxes): Simple quadratic uniform clamped b-spline with some points computed using the u parameter. Note that a uniform u parameter doesn't necessarily sample the curve uniformly.  
//   pts = [[13,43],[30,52],[49,22],[24,3]];
//   debug_nurbs(pts,2);
//   npts = nurbs_curve(pts, 2, u=[0:.2:1]);
//   color("red")move_copies(npts) circle(r=1);
// Example(2D,NoAxes): Same control points, but cubic
//   pts = [[13,43],[30,52],[49,22],[24,3]];
//   debug_nurbs(pts,3);
// Example(2D,NoAxes): Same control points, quadratic and closed
//   pts = [[13,43],[30,52],[49,22],[24,3]];
//   debug_nurbs(pts,2,type="closed");
// Example(2D,NoAxes): Same control points, cubic and closed
//   pts = [[13,43],[30,52],[49,22],[24,3]];
//   debug_nurbs(pts,3,type="closed");
// Example(2D,NoAxes): Ten control points, quadratic, clamped
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   debug_nurbs(pts,2);
// Example(2D,NoAxes): Same thing, degree 4
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   debug_nurbs(pts,4);
// Example(2D,NoAxes): Same control points, degree 2, open.  Note it doesn't reach the ends
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   debug_nurbs(pts,2, type="open");
// Example(2D,NoAxes): Same control points, degree 4, open.  Note it starts farther from the ends
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   debug_nurbs(pts,4,type="open");
// Example(2D,NoAxes): Same control points, degree 2, closed
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   debug_nurbs(pts,2,type="closed");
// Example(2D,NoAxes): Same control points, degree 4, closed
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   debug_nurbs(pts,4,type="closed");
// Example(2D,Med,NoAxes): Adding weights
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   weights = [1,1,1,3,1,1,3,1,1,1];
//   debug_nurbs(pts,4,type="clamped",weights=weights);
// Example(2D,NoAxes): Using knot multiplicity with quadratic clamped case.  Knot count is len(control)-degree+1 = 9.  The multiplicity 2 knot creates a corner for a quadratic.
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   mult = [1,1,1,2,1,1,1,1];
//   debug_nurbs(pts,2,mult=mult,show_knots=true);
// Example(2D,NoAxes): Using knot multiplicity with quadratic clamped case.  Two knots of multiplicity 2 gives two corners
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   mult = [1,1,1,2,2,1,1];
//   debug_nurbs(pts,2,mult=mult,show_knots=true);
// Example(2D,NoAxes): Using knot multiplicity with cubic clamped case.  Knot count is now 8.  We need multiplicity equal to degree (3) to create a corner.  
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   mult = [1,3,1,1,1,1];
//   debug_nurbs(pts,3,mult=mult,show_knots=true);
// Example(2D,NoAxes): Using knot multiplicity with cubic closed case.  Knot count is now len(control)+1=11.  Here are three corners.  
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   mult = [1,3,1,3,3];
//   debug_nurbs(pts,3,mult=mult,type="closed",show_knots=true);
// Example(2D,NoAxes): Explicitly specified knots only change the quadratic clamped curve slightly.  Knot count is len(control)-degree+1 = 9.
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   knots = [0,1,3,5,9,13,14,19,21];
//   debug_nurbs(pts,2,knots=knots);
// Example(2D,NoAxes): Combining explicit knots with mult for the quadratic curve to add a corner
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   knots = [0,1,3,9,13,14,19,21];
//   mult = [1,1,1,2,1,1,1,1];
//   debug_nurbs(pts,2,knots=knots,mult=mult);
// Example(2D,NoAxes): Directly repeating a knot in the knot list to create a corner for a cubic spline
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   knots = [0,1,3,13,13,13,19,21];
//   debug_nurbs(pts,3,knots=knots);
// Example(2D,NoAxes): Open cubic spline with explicit knots
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   knots = [0,1,3,13,13,13,19,21,27,28,29,40,42,44];
//   debug_nurbs(pts,3,knots=knots,type="open");
// Example(2D,NoAxes): Closed quintic spline with explicit knots
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   knots = [0,1,3,13,13,13,19,21,27,28,33];
//   debug_nurbs(pts,5,knots=knots,type="closed");
// Example(2D,Med,NoAxes): Closed quintic spline with explicit knots and weights
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   weights = [1,2,3,4,5,6,7,6,5,4];
//   knots = [0,1,3,13,13,13,19,21,27,28,33];
//   debug_nurbs(pts,5,knots=knots,weights=weights,type="closed");
// Example(2D,NoAxes): Circular arcs are possible with NURBS.  This example gives a semi-circle
//   control = [[1,0],[1,2],[-1,2],[-1,0]];
//   w = [1,1/3,1/3,1];
//   debug_nurbs(control, 3, weights=w, width=0.1, size=.2);
// Example(2D,NoAxes): Gluing two semi-circles together gives a whole circle.  Note that this is a clamped not a closed NURBS.  The interface uses a knot of multiplicity 3 where the clamped ends of the semi-circles meet. 
//   control = [[1,0],[1,2],[-1,2],[-1,0],[-1,-2],[1,-2],[1,0]];
//   w = [1,1/3,1/3,1,1/3,1/3,1];
//   debug_nurbs(control, 3, splinesteps=16,weights=w,mult=[1,3,1],width=.1,size=.2);
// Example(2D,NoAxes): Circle constructed with type="closed"
//   control = [[1,0],[1,2],[-1,2],[-1,0],[-1,-2],[1,-2]];
//   w = [1,1/3,1/3,1,1/3,1/3];
//   debug_nurbs(control, 3, splinesteps=16,weights=w,mult=[1,3,3],width=.1,size=.2,type="closed",show_knots=true);
// Example(2D,NoAxes): One-sided derivatives at a corner.  This quadratic has a corner at the multiplicity-2 knot (u=3/7).  The default `two_sided=false` returns NAN for the first derivative there; `two_sided=true` returns both one-sided tangents, drawn here as arrows into (red) and out of (blue) the corner.
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   mult = [1,1,1,2,1,1,1,1];
//   stroke(nurbs_curve(pts,2,mult=mult,splinesteps=16));
//   corner = nurbs_curve(pts,2,mult=mult,u=3/7);
//   tang = nurbs_curve(pts,2,mult=mult,u=3/7,deriv=1,two_sided=true);
//   color("red") stroke([corner-15*unit(tang[0]), corner], endcap2="arrow2", width=1);
//   color("blue") stroke([corner, corner+15*unit(tang[1])], endcap2="arrow2", width=1);
                     
function nurbs_curve(control,degree,splinesteps,u,  mult,weights,type="clamped",knots,deriv=0,two_sided=false,close_loop=false) =
    let(
        splinesteps = !any_defined([splinesteps,u]) ? 16 : splinesteps
    )
    is_list(control) && in_list(control[0], ["closed","open","clamped"]) ?
       assert(len(control)>=6, "Invalid NURBS parameter list")
       assert(num_defined([degree,mult,weights,knots])==0,
              "Cannot give degree, mult, weights or knots when you provide a NURBS parameter list")
       nurbs_curve(control[2], control[1], splinesteps, u, weights=control[5],mult=control[4], type=control[0], knots=control[3], deriv=deriv, two_sided=two_sided, close_loop=close_loop)
  : assert(num_defined([splinesteps,u])==1, "Must define exactly one of u and splinesteps")
    is_finite(u) ?
        let(r=nurbs_curve(control,degree,u=[u],mult=mult,weights=weights,knots=knots,type=type,deriv=deriv,two_sided=two_sided,close_loop=close_loop))
        !is_list(deriv) ? r[0] : [for(d=r) d[0]]
  : assert(is_undef(splinesteps) || (is_int(splinesteps) && splinesteps>0), "splinesteps must be a positive integer")
    let(u=is_range(u) ? list(u) : u)
    assert(is_undef(u) || (is_vector(u) && min(u)>=0 && max(u)<=1), "u must be a list of points on the interval [0,1] or a range contained in that interval")
    assert(is_bool(two_sided), "two_sided must be a boolean")
    is_def(weights) ? assert(is_vector(weights, len(control)), "Weights should be a vector whose length is the number of control points")
                      let(
                           dim   = len(control[0]),
                           hctrl = [for(i=idx(control)) [each control[i]*weights[i],weights[i]]]
                      )
                      deriv == 0 ?
                          let(curve = nurbs_curve(hctrl,degree,u=u,splinesteps=splinesteps, mult=mult, knots=knots, type=type, close_loop=close_loop))
                          [for(pt=curve) select(pt,0,-2)/last(pt)]
                      :
                          assert(is_list(deriv) ? min(deriv)>=0 : deriv>=0, "Derivative orders must be non-negative")
                          assert(is_list(deriv) ? max(deriv)<=degree : deriv<=degree,
                                 str("Derivative order exceeds curve degree ",degree))
                          let(
                               max_d   = is_list(deriv) ? max(deriv) : deriv,
                               // Request both one-sided homogeneous derivatives so the geometric
                               // left/right derivatives can be formed at points where the curve
                               // may not be differentiable.  Entries of hderivs[k] for k>=1 are
                               // singletons [v] or pairs [left,right]; hderivs[0] is plain points.
                               hderivs = nurbs_curve(hctrl, degree, u=u, splinesteps=splinesteps,
                                                     mult=mult, knots=knots, type=type,
                                                     deriv=[for(k=[0:1:max_d]) k], two_sided=true, close_loop=close_loop),
                               n_u     = len(hderivs[0]),
                               geo_lr  = [for(i=[0:1:n_u-1])
                                   let(
                                        anypair = [for(k=[1:1:max_d]) if (len(hderivs[k][i])==2) 1] != [],
                                        geo_l = _rational_derivs_at_u(
                                                    [hderivs[0][i], for(k=[1:1:max_d]) hderivs[k][i][0]],
                                                    dim, max_d),
                                        geo_r = !anypair ? geo_l
                                              : _rational_derivs_at_u(
                                                    [hderivs[0][i], for(k=[1:1:max_d]) last(hderivs[k][i])],
                                                    dim, max_d)
                                   )
                                   [geo_l, geo_r]
                               ]
                          )
                          is_list(deriv) ?
                              [for(d=deriv) [for(i=[0:1:n_u-1]) _sided_out(geo_lr[i][0][d], geo_lr[i][1][d], d, two_sided)]]
                          :
                              [for(i=[0:1:n_u-1]) _sided_out(geo_lr[i][0][deriv], geo_lr[i][1][deriv], deriv, two_sided)]
  :
    let(
         uniform = is_undef(knots),
         pinfo   = _nurbs_param_info(control, degree, mult, type, knots),
         control = pinfo[0],
         mult    = pinfo[1],
         knot    = pinfo[2],
         bound   = pinfo[3],
         dummy_deriv = is_list(deriv) ?
             assert(min(deriv)>=0, "Derivative orders must be non-negative")
             assert(max(deriv)<=degree, str("Maximum derivative order ",max(deriv)," exceeds curve degree ",degree))
             0
           : deriv != 0 ?
             assert(deriv>=0, "Derivative order must be non-negative")
             assert(deriv<=degree, str("Derivative order ",deriv," exceeds curve degree ",degree))
             0 : 0,
         adjusted_u_orig = !is_undef(splinesteps) ?
                              [for(i=[degree:1:len(control)-1])
                                each
                                  if (!approx(knot[i],knot[i+1]))
                                    lerpn(knot[i],knot[i+1],splinesteps, endpoint=false),
                               if (type!="closed" || close_loop) knot[len(control)]
                              ]
                         : is_undef(bound) ? u
                         : add_scalar((bound[1]-bound[0])*u,bound[0]),
         reorder = is_undef(splinesteps) && !is_increasing(adjusted_u_orig) ?
                      let(ind = sortidx(adjusted_u_orig))
                      [ind,sortidx(ind)]
                 : false,
         // The u list needs to be sorted for the algorithm to identify the knot spans, so sort it if necessary
         adjusted_u = reorder ? select(adjusted_u_orig,reorder[0]) : adjusted_u_orig,
         nurbs_pts =
                   deriv != 0 ?
                       let(
                           msum_d = uniform ? cumsum(mult) : undef,
                           kmult_d = !uniform ? _calc_mult(knot) : undef,
                           knotidx_list = uniform ?
                               [for(uval=adjusted_u)
                                  let(
                                      mind = floor(uval*(len(mult)-1)),
                                      knotidxR = msum_d[mind]-1
                                  )
                                  knotidxR<len(control) ? knotidxR : knotidxR - mult[mind]
                               ]
                           : [for(
                                  kind=kmult_d[0]-1, uind=0, kmultind=1, output=undef, done=false
                                     ;
                                  !done
                                     ;
                                  output = (uind<len(adjusted_u) && approx(adjusted_u[uind],knot[kind]) && kind>kmult_d[0]-1
                                            && ((kmultind>=len(kmult_d)-1 || kind+kmult_d[kmultind]>=len(control))))
                                                            ?kind-kmult_d[kmultind-1]
                                         : (uind<len(adjusted_u) && adjusted_u[uind]>=knot[kind] && adjusted_u[uind]>=knot[kind]
                                             && adjusted_u[uind]<knot[kind+kmult_d[kmultind]]) ? kind
                                         : undef,
                                  done = uind==len(adjusted_u),
                                  uind = is_def(output) ? uind+1 : uind,
                                  inc_k = uind<len(adjusted_u) && adjusted_u[uind]>=knot[kind+kmult_d[kmultind]],
                                  kind = inc_k ? kind+kmult_d[kmultind] : kind,
                                  kmultind = inc_k ? kmultind+1 : kmultind
                              )
                              if (is_def(output)) output]
                       )
                       // Chain rule: t = bound[0] + (bound[1]-bound[0])*u, so
                       // d^k/du^k = (bound[1]-bound[0])^k * d^k/dt^k.
                       // For clamped, bound=undef and the mapping is identity (no scaling needed).
                       let(
                           // Knot-run info for every evaluation point: [first_index, multiplicity]
                           // when the point lies (approx) on a knot, undef otherwise.  Used to
                           // detect points where the requested derivative order may not exist.
                           runinfo = [for(uval=adjusted_u) _knot_run_info(knot, uval)]
                       )
                       is_list(deriv) ?
                           [for(d=deriv)
                               let(scale = is_undef(bound) || d==0 ? 1 : pow(bound[1]-bound[0], d))
                               [for(i=idx(adjusted_u))
                                   let(base = scale * _nurbs_eval_deriv(knot,
                                                             select(control, knotidx_list[i]-degree, knotidx_list[i]),
                                                             adjusted_u[i], knotidx_list[i], degree, d))
                                   d==0 ? base
                                   : _deriv_sided(base, d, runinfo[i], adjusted_u[i], knot, control,
                                                  degree, type, scale, two_sided)
                               ]
                           ]
                       : // integer deriv > 0: flat list of derivative entries
                         let(scale = is_undef(bound) ? 1 : pow(bound[1]-bound[0], deriv))
                         [for(i=idx(adjusted_u))
                             let(base = scale * _nurbs_eval_deriv(knot,
                                                       select(control, knotidx_list[i]-degree, knotidx_list[i]),
                                                       adjusted_u[i], knotidx_list[i], degree, deriv))
                             _deriv_sided(base, deriv, runinfo[i], adjusted_u[i], knot, control,
                                          degree, type, scale, two_sided)
                         ]
                   : uniform?
                          let(
                              msum = cumsum(mult)
                          )
                          [for(uval=adjusted_u)
                             let(
                                 mind = floor(uval*(len(mult)-1)),
                                 knotidxR=msum[mind]-1,
                                 knotidx = knotidxR<len(control) ? knotidxR : knotidxR - mult[mind]
                             )
                             _nurbs_pt(knot,select(control,knotidx-degree,knotidx),uval,1,degree,knotidx)
                          ]
                      : let(
                          kmult = _calc_mult(knot),
                          knotidx =
                            [for(
                                 kind = kmult[0]-1,
                                 uind=0,
                                 kmultind=1,
                                 output=undef,
                                 done=false
                                    ;
                                 !done
                                    ;
                                 output = (uind<len(adjusted_u) && approx(adjusted_u[uind],knot[kind]) && kind>kmult[0]-1
                                           && ((kmultind>=len(kmult)-1 || kind+kmult[kmultind]>=len(control))))
                                                           ?kind-kmult[kmultind-1]
                                        : (uind<len(adjusted_u) && adjusted_u[uind]>=knot[kind] && adjusted_u[uind]>=knot[kind]
                                            && adjusted_u[uind]<knot[kind+kmult[kmultind]]) ? kind
                                        : undef,
                                 done =  uind==len(adjusted_u),
                                 uind = is_def(output) ? uind+1 : uind,
                                 inc_k = uind<len(adjusted_u) && adjusted_u[uind]>=knot[kind+kmult[kmultind]],
                                 kind = inc_k ? kind+kmult[kmultind] : kind,
                                 kmultind = inc_k ? kmultind+1 : kmultind
                             )
                             if (is_def(output)) output]
                        )
                        [for(i=idx(adjusted_u))
                           _nurbs_pt(knot,slice(control, knotidx[i]-degree,knotidx[i]), adjusted_u[i], 1, degree, knotidx[i])
                        ]
         )
         !reorder ? nurbs_pts
         : !is_list(deriv) ? select(nurbs_pts,reorder[1])
         : [for(dr=nurbs_pts) select(dr,reorder[1])];
       

function _nurbs_pt(knot, control, u, r, p, k) = 
    r>p ? control[0]
  :                          
    let( 
         ctrl_new = [for(i=[k-p+r:1:k])
                       let(
                            alpha = (u-knot[i]) / (knot[i+p-r+1]-knot[i])
                       )
                       (1-alpha) * control[i-1-(k-p)-r+1] + alpha*control[i-(k-p)-r+1]
                    ]
    )
    _nurbs_pt(knot,ctrl_new,u,r+1,p,k);


// Piegl & Tiller Algorithm A3.3: build difference control points for the d-th derivative.
// Each call reduces the local control polygon by one point and increments d_so_far.
// A zero knot span (repeated knot) produces a zero vector, giving zero derivative there.
function _bspline_deriv_cpts(local_ctrl, knot, k, p, d_so_far, target_d) =
    d_so_far >= target_d ? local_ctrl
  : let(
        step = d_so_far + 1,
        coef = p - d_so_far,
        new_cpts = [for(i=[0:1:len(local_ctrl)-2])
                      let(denom = knot[k+i+1] - knot[k-p+i+step])
                      denom == 0 ? 0*local_ctrl[0]
                                 : coef * (local_ctrl[i+1] - local_ctrl[i]) / denom
                   ]
    )
    _bspline_deriv_cpts(new_cpts, knot, k, p, step, target_d);


// Evaluate the d-th derivative of a B-spline at u in knot span k.
// Reduces to a degree-(p-d) B-spline evaluation on the difference control points.
function _nurbs_eval_deriv(knot, local_ctrl, u, k, p, d) =
    d == 0 ? _nurbs_pt(knot, local_ctrl, u, 1, p, k)
  : _nurbs_pt(knot, _bspline_deriv_cpts(local_ctrl, knot, k, p, 0, d), u, 1, p-d, k);


// Locate t in the knot vector: returns [first_index, multiplicity] of the run of
// knots (approx) equal to t, or undef when t does not lie on a knot.

function _knot_run_info(knot, t) =
    let(idxs = [for(i=idx(knot)) if (approx(knot[i], t)) i])
    idxs == [] ? undef : [idxs[0], len(idxs)];


// Package the d-th derivative at one evaluation point from its one-sided values.
// Existence is decided by comparing the sides with a magnitude-relative tolerance
// (derivative magnitudes scale with the curve size, so the absolute EPSILON of
// approx() alone would misclassify large curves).

function _sided_out(left, right, d, two_sided) =
    d == 0 ? left
  : approx(left, right, EPSILON * (1 + norm(left) + norm(right)))
      ? (two_sided ? [left] : left)
  : two_sided ? [left, right] : NAN;


// Resolve the d-th derivative at an evaluation point that may fall on a knot
// where that derivative does not exist.
//
//   base = one-sided value the span logic produced (right-sided, except
//          left-sided at the domain end), already chain-rule scaled.
//   run  = [first_knot_index, multiplicity] if the point lies on a knot, else undef.
//
// At a knot of multiplicity m the curve is guaranteed C^(degree-m), so for
// d <= degree-m the derivative exists and base is returned.  Otherwise both
// one-sided derivatives are computed and compared: if they agree the curve is
// smoother there than the multiplicity bound guarantees and the common value is
// returned; if they disagree the result is NAN (two_sided=false) or the pair
// [left, right] (two_sided=true).  At true clamped/open domain endpoints only
// one side exists and it is returned as the derivative; closed curves are
// periodic, so the side missing at one end of the seam is evaluated at the
// other end.
//
// A clamped/open curve whose first and last control points coincide is also
// periodic at its domain boundary even though its type is not "closed" --
// this is BOSL2's own documented pattern for gluing curve segments into a
// loop via a repeated endpoint (see the nurbs_curve() "gluing two
// semi-circles together" example), and it is exactly what
// nurbs_interp(closed=true, corners=...) produces: corners force a
// "clamped" assembly, but the assembled curve starts and ends at the same
// corner point, so u=0 and u=1 are the same point in space with a real
// corner there.  The wraparound math below only depends on knot[degree]
// being the domain-start value and knot[len(control)] the domain-end value
// (both true for clamped and open knot vectors by construction, independent
// of any array extension), so the same formula that handles the "closed"
// type's pre-extended arrays works unchanged on the plain unextended arrays
// of such a loop.

function _deriv_sided(base, d, run, t, knot, control, degree, type, scale, two_sided) =
    is_undef(run) || d <= degree - run[1] ? (two_sided ? [base] : base)
  : let(
        n_ctrl    = len(control),
        k_l       = run[0] - 1,
        k_r       = run[0] + run[1] - 1,
        valid_l   = k_l >= degree,
        valid_r   = k_r <= n_ctrl - 1,
        loop_ends = type != "closed"
                  && approx(control[0], last(control),
                            EPSILON * (1 + norm(control[0]) + norm(last(control))))
    )
    type != "closed" && !loop_ends && (!valid_l || !valid_r) ? (two_sided ? [base] : base)
  : let(
        lrun  = valid_l ? run : _knot_run_info(knot, knot[n_ctrl]),
        lt    = valid_l ? t   : knot[n_ctrl],
        lk    = valid_l ? k_l : lrun[0] - 1,
        rrun  = valid_r ? run : _knot_run_info(knot, knot[degree]),
        rt    = valid_r ? t   : knot[degree],
        rk    = valid_r ? k_r : rrun[0] + rrun[1] - 1,
        left  = scale * _nurbs_eval_deriv(knot, select(control, lk-degree, lk), lt, lk, degree, d),
        right = scale * _nurbs_eval_deriv(knot, select(control, rk-degree, rk), rt, rk, degree, d)
    )
    _sided_out(left, right, d, two_sided);


// Binomial coefficient C(n,k), computed recursively via Pascal's triangle.
function _binom(n, k) =
    k == 0 || k == n ? 1 : _binom(n-1, k-1) + _binom(n-1, k);


// Piegl & Tiller Eq. 4.8 / Algorithm A4.2: convert homogeneous B-spline derivatives to
// geometric NURBS derivatives at a single u.  Aw[k] is the k-th homogeneous derivative
// (a dim+1 vector); returns [C^0, C^1, ..., C^max_d] in geometric (un-homogenised) space.
function _rational_derivs_at_u(Aw, dim, max_d, k=0, Cders=[]) =
    k > max_d ? Cders
  : let(
        w0   = last(Aw[0]),
        Ak   = select(Aw[k], 0, dim-1),
        corr = k == 0 ? repeat(0, dim)
             : sum([for(j=[1:1:k]) _binom(k,j) * last(Aw[j]) * Cders[k-j]]),
        Ck   = (Ak - corr) / w0
    )
    _rational_derivs_at_u(Aw, dim, max_d, k+1, [each Cders, Ck]);


function _extend_knot_mult(mult, next, len) =
    let(total = sum(mult))
    total == len ? mult
  : total>len ? [ each select(mult,0,-2), last(mult)-(total-len) ]
  : _extend_knot_mult([each mult,mult[next]], next+1, len);

function _extend_knot_vector(knots,next,len) =
    len(knots)==len ? knots
  : _extend_knot_vector([each knots, last(knots)+knots[next+1]-knots[next]], next+1, len);


function _calc_mult(knots) =
  let(
      ind=[ 0,
            for(i=[1:len(knots)-1])
              if (!approx(knots[i],knots[i-1])) i,
            len(knots)
          ]
  )
  deltas(ind);


// Module: debug_nurbs()
// Synopsis: Shows a NURBS curve and its control points, knots and weights
// SynTags: Geom
// Topics: NURBS, Debugging
// See Also: nurbs_curve()
// Usage:
//   debug_nurbs(control, degree, [width], [splinesteps=], [type=], [mult=], [knots=], [size=], [show_weights=], [show_knots=], [show_index=]);
// Description:
//   Displays a 2D or 3D NURBS and the associated control points to help debug NURBS curves.  You can display the
//   control point indices and weights, and can also display the knot points.
//   Instead of providing separate parameters you can give a first parameter of the form of a NURBS parameter list: `[type, degree, control, knots, mult, weights]`.  
// Arguments:
//   control = list of control points in any dimension or a NURBS parameter list
//   degree = degree of NURBS
//   splinesteps = number of segments between each pair of knots.  Default: 16
//   width = width of the line.  Default: 1
//   size = size of text annotations.  Default: 3 times the width
//   mult = multiplicity vector for NURBS
//   weights = weight vector for NURBS
//   type = NURBS type, one of "clamped", "open" or "closed".  Default: "clamped"
//   show_index = if true then display index of each control point vertex.  Default: true
//   show_weights = if true then display any non-unity weights.  Default: true if weights vector is supplied, false otherwise
//   show_knots = If true then show the knots on the spline curve.  Default: false
//   show_control = If true then show the control points and its polygon.  Default: true
//
// Example(2D,Med,NoAxes): If you want to see the knots set `show_knots=true`:
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   debug_nurbs(pts,4,type="clamped",show_knots=true);
//
// Example(2D,Med,NoAxes): Non-unity weights are displayed if you give a weight vector
//   pts = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   weights = [1,1,1,7,1,1,7,1,1,1];
//   debug_nurbs(pts,4,type="closed",weights=weights);
//

module debug_nurbs(control,degree,splinesteps=16,width=1, size, mult,weights,type="clamped",knots, show_weights, show_knots=false, show_index=true, show_control=true)
{
  if (is_list(control) && in_list(control[0], ["closed","open","clamped"])) {
    assert(len(control)>=6, "Invalid NURBS parameter list")
    assert(num_defined([degree,mult,weights,knots])==0,
           "Cannot give degree, mult, weights or knots when you provide a NURBS parameter list")
    debug_nurbs(control[2], control[1], splinesteps, width, size, weights=control[5],mult=control[4], type=control[0], knots=control[3],
                show_weights=show_weights, show_knots=show_knots, show_index=show_index, show_control=show_control);
  }
  else {
    $fn=8;
    size = default(size, 3*width);
    show_weights = default(show_weights, is_def(weights));
    N=len(control);
    twodim = len(control[0])==2;
    curve = nurbs_curve(control=control,degree=degree,splinesteps=splinesteps, mult=mult,weights=weights, type=type, knots=knots);
    stroke(curve, width=width, closed=type=="closed");//, color="green");
    if (show_control)
      stroke(control, width=width/2, color="white", closed=type=="closed");
    if (show_knots){
      knotpts = nurbs_curve(control=control, degree=degree, splinesteps=1, mult=mult, weights=weights, type=type, knots=knots);
        color([0,.8,0])
        move_copies(knotpts)
          if (twodim) union(){rect([3*width,width]); rect([width,3*width]);} //circle(r=width);
          else for(i=[0:2]) cuboid(list_rotate([3*width,width,width],i));
    }
    color("blue")
      if (show_index && show_control)
        move_copies(control){
          let(label = str($idx),
              anch = show_weights && is_def(weights[$idx]) && weights[$idx]!=1 ? FWD : CENTER)
            if (twodim) text(text=label, size=size, anchor=anch);
            else rot($vpr) text3d(text=label, size=size, anchor=anch);
      }
    color("blue")
      if ( show_weights)
        move_copies(control){
          if(is_def(weights[$idx]) && weights[$idx]!=1)
            let(label = str("w=",weights[$idx]), 
                anch = show_index ? BACK : CENTER
                )
            if (twodim) text(text=label, size=size, anchor=anch);
            else rot($vpr) text3d(text=label, size=size, anchor=anch);
      }
  }
}  



// Function: nurbs_interp()
// Synopsis: Finds a NURBS curve passing through a point list with optional derivative constraints.
// Topics: NURBS Curves, Interpolation
// See Also: nurbs_curve(), debug_nurbs(), debug_nurbs_interp()
//
// Usage:
//   nurbs_param = nurbs_interp(points, degree, [method=], [closed=], [start_deriv=], [end_deriv=], [curvature=], [start_curvature=], [end_curvature=], [corners=], [deriv=], [extra_pts=], [smooth=]);
//
// Description:
//   Given a list of data points and a NURBS degree, computes a curve of the specified degree
//   that passes exactly through every data point.  The computed curve always has
//   uniform weights, but irregularly spaced knots, so it is actually a non-uniform B-spline.  
//   Data points may 2D or any higher dimension.  Returns a NURBS parameter list of the form
//   `[type, degree, control_points, knots, undef, undef, u]` that can be
//   passed directly to {{nurbs_curve()}} and other NURBS functions. The extra return value `u`,
//   described in detail below, enables you to locate your input points in the computed spline
//   .
//   When `closed=false` (the default) the output is a "clamped" NURBS.  
//   When `closed=true`, the interpolation treats the data points as a loop and produces a
//   curve that is smooth at the closing point.  The output will be a "closed" NURBS (unless you
//   specify corners as described below).  
//   If you instead duplicate the closing point and set `closed=false` then the
//   result will have a corner at the closing point. 
//   .  
//   Inserting a corner converts the output from a closed NURBS to to a clamped NURBS.  Adding
//   more than one corner converts the output to a piecewise sequence of clamped NURBS. 
//   .
//   **Parameterization** (`method=`)
//   .
//   In order to solve the interpolation problem, the algorithm first chooses
//   the NURBS parameter value `u[k]` that will correspond to each `points[k]`. 
//   This parametrization step significantly affects the shape of the output curve, particularly when the
//   data points are not evenly spaced.  The following methods are supported:
//   .
//   - `"length"` — Base parameters values on the chord length, which is distance between the consecutive data points.
//     Best when data points are fairly evenly spaced.  
//   - `"centripetal"` (default) — Base parameters values on the square root of the chord length. (Lee 1989).
//   - `"dynamic"` — like centripetal, but the exponent 0.5 is replaced
//     by a per-chord value chosen based on local spacing variation.  Long chords
//     get a smaller exponent and short chords a larger one, compressing the
//     influence of outliers.  Chord lengths are normalized, which makes the method scale
//     invariant and prevents misbehavior at extreme scales.  Scaling is not given in the original reference. (Balta et al. 2020).
//   - `"foley"` — centripetal base, augmented by corrections at each point that
//     are proportional to the local turn angle.  Sharp bends pull parameter values
//     closer together, which tends to reduce overshoot at corners (Foley & Neilson 1987).
//   - `"fang"` — centripetal base, augmented by a correction based on the radius
//     of the osculating circle at each point.  Said to handles mixed straight-and-curved
//     segments particularly well.  This method is NOT scale invariant, so results will
//     change if you scale your input data. (Fang & Hung 2013).
//   .
//   The other required input to the interpolation is the location of the knots.
//   We place knots using a moving average of `degree` consecutive parameter values, which links
//   the knots to the local parameter spacing.  A consequence of this process for selection
//   of the parameters and knot locations is that even if your input data has symmetry it is
//   likely that the symmetry will be broken in the output.  For closed curves, another
//   consequence is that the resulting curve will depend on which point is chosen as the
//   starting point for the interpolation.  The algorithm chooses a starting point 
//   that is expected to provide the best behaved interpolation curve.  Examining the
//   knot positions with {{debug_nurbs_interp()}} may help you understand unexpected behavior
//   you observe in the output.  If your curve does not
//   behave as desired you may be able to adjust it by imposing additional constraints or
//   by giving it more freedom using `extra_pts`.              
//   .
//   **Derivative constraints** (`deriv=`, `start_deriv=`, `end_deriv=`)
//   .
//   `deriv[k]` specifies the tangent direction and speed the curve must have
//   as it passes through `points[k]`.  The length of `deriv[k]` gives the speed
//   as a multiple of `path_length(points)` which means a unit vector gives a natural
//   speed that is a good starting point.  
//   The speed has a big effect on the shape of the curve, so if the local shape is
//   not as you desire you should try increasing it, which will make the curve around
//   the point flatter or decreasing it, which will make the curve more pointy. 
//   Set `deriv[k] = undef` to leave point `k` unconstrained.  
//   If you only want to set the derivative at the ends of a "clamped" curve you can use
//   `start_deriv=` and `end_deriv=`, which set 
//   `deriv[0]` and `last(deriv)` without the need to provide a list of undefs for all the interior points. 
//   .
//   **Curvature constraints** (`curvature=`, `start_curvature=`, `end_curvature=`)
//   .
//   The curvature at a point measures how tightly a curve bends.
//   When a point has curvature $\kappa$ then a circle with radius $1/\kappa$ 
//   locally matches the curve at that point so both its first and second derivatives agree.
//   This matched circle is called the osculating circle.  When you set `curvature[k]` this
//   constrains the curvature at `points[k]`.  Every curvature-constrained point **must** also have a derivative constraint
//   at the same index.  Curvature constraints require a degree of at least 2.  
//   .
//   In general curvature constraints require the curvature **vector**, which
//   points in the direction of the osculating circle and has length equal to the curvature. 
//   The curvature vector must be orthogonal to the tangent vector at the point;
//   when you specify a curvature vector any component parallel to the tangent is removed.
//   The magnitude of the curvature is taken as the magnitude of your original input vector,
//   even if subtracting the tangent component changes its length.  
//   For 2D curves you can also provide curvature as a scalar, with the sign indicating direction. 
//   (positive = left/CCW,  negative = right/CW).
//   .
//   You can specify the curvature at the ends of "clamped" curves using
//   `start_curvature=` and `end_curvature=`, which specify `curvature[0]`
//   and `last(curvature)` without the need to create undefs for all the interior points. 
//   .
//   **Corners** (`corners=`)
//   .
//   `corners=` is a list of interior point indices where the curve has
//   a corner, a discontinuity in the derivative.  You can also specify a corner
//   at point `k` by setting `deriv[k]=NAN`.  When you request corners, the
//   algorithm chops up the input data into separate clamped splines that run from corner
//   to corner.  When `closed=true` this results in a "clamped" output spline, and the curve
//   will start at one of your corner points.              
//   If you place corners close together, the effective degree of the short segment
//   in between the corners may be reduced.  These curve sections are assembled into a single
//   NURBS so this process is transparent to the user.  A limitation is that you cannot control
//   the derivatives of the two segments that meet at a corner.  If you need to do this you
//   must construct your own sequence of clamped interpolations.  
//   .
//   **Extra control points** (`extra_pts=`, `smooth=`)
//   .
//   By default, the solver uses exactly as many control points as are needed to
//   satisfy the interpolation and constraint conditions, which gives a unique
//   solution.  This unique solution may be badly behaved, with undesirable oscillations.
//   You can improve the behavior by requesting extra points.  
//   Specifying `extra_pts=N` inserts `N` additional control points and knots, making the
//   system underdetermined: infinitely many curves pass through the data points and satisfy 
//   the constraints.  The solver picks the one that satisfies
//   a smoothness criterion specified by `smooth=`:
//   .
//   - `smooth=1` — minimises the sum of squared differences between consecutive
//     control points.  This tends to keep the control polygon short and reduces
//     large-scale variation in the curve.
//   - `smooth=2` — minimises the sum of squared second differences of the control
//     points.  This penalises bending in the control polygon, generally producing
//     a fairer, less wiggly curve than `smooth=1`.
//   - `smooth=3` (default) — minimises the integrated squared second derivative
//     $\int \|\mathbf{C}''(t)\|^2 \, dt$, often called the *bending energy* of
//     the curve.  Unlike `smooth=2`, which only looks at the control polygon,
//     this criterion acts directly on the curve shape and is the most
//     mathematically principled choice for smooth interpolation.  Requires
//     `degree >= 2`.
//   .
//   The number of extra control points cannot exceed the number of knot spans.
//   If you request too many, the number is capped and a warning is displayed.
//   With `corners=`, the curve is split into independent clamped segments and 
//   the extra points are distributed across eligible segments proportionally
//   to their control-point count, rounding up, so the total may
//   exceed the requested number but will never be less.  A segment is eligible when
//   its effective degree is 3 or higher, or when it is degree 2 with `smooth=1`.
//   .
//   **Locating points in the spline** — In order to locate your original data
//   points in the spline you need the `u` parameter value that you
//   can pass to {{nurbs_curve()}}.  The last return value `u` is a list
//   where `u[k]` is the NURBS parameter at which the curve passes through
//   `points[k]`.
//   .
//   **Smoothness** &mdash; The smoothness of B-splines is determined by the
//   degree.  If you request a degree $p$ spline then it will be $C^{p-1}$ at
//   knot points and $C^\infty$ everywhere else.  If you request corners then 
//   these are points where the curve is not differentiable; corners may
//   also divide the curve into small segments that lack sufficient points
//   to support an interpolation at your requested degree: a degree $p$ interpolation
//   requires $p+1$ points.  In this case, the interpolation is performed at a lower
//   degree and elevated, which means it will be less smooth at knots.  
//
// Arguments:
//   points = List of data points to interpolate (2D or any higher dimension).
//   degree = Degree of the NURBS.  Degree 3 (cubic) is the most common choice.
//   ---
//   method    = Parameterization method: `"length"`, `"centripetal"`, `"dynamic"`, `"foley"`, or `"fang"`. Default: `"centripetal"`
//   closed    = If true treat point list as a loop .  Default: `false`
//   start_deriv    = If `closed=false`, gives the tangent vector at the first point
//   end_deriv      = If `closed=false`, gives tangent vector at the last point.  
//   deriv     = List of tangent vector constraints for every point, NAN at corners or undef at unconstrained points.  Cannot be combined with `start_deriv=`/`end_deriv=`.
//   start_curvature = If `closed=false` gives curvature at first point.  (Requires matching derivative.)
//   end_curvature   = If `closed=false` gives curvature at last point.  (Requires matching derivative.)
//   curvature = List of curvature constraints for every point, or undef at unconstrained points.  Each curvature constraint must be paired with a derivative constraint at the same point.  Cannot be combined with `start_curvature=`/`end_curvature=`. 
//   corners   = List of interior point indices where corners are permitted.  Equivalent to setting entries of `deriv` to NAN.
//   extra_pts = Number of extra control points to add to provide additional freedom to control undesirable oscillations.  Default: 0
//   smooth    = Smoothness criterion used with extra control points.  Set to 1 (minimize control-polygon length), 2 (minimize control-polygon bending) or 3 (minimize curve bending energy).   Default: 3
//
// Example(2D): A NURBS curve where closed = false. (default)
//   data = [[0,0], [10,30], [25,15], [40,35], [60,10], [80,25]];
//   debug_nurbs_interp(data, 3);
//
// Example(2D,VPT=[40,12,0],VPD = 200): A NURBS curve where closed = true - Do NOT repeat the first point at the end.
//   data = [[0,0], [30,50], [60,40], [80,10], [50,-20], [20,-10]];
//   debug_nurbs_interp(data, 3, closed = true);
//
// Example(2D, VPT=[40,12,0],VPD = 200): Closed polygon - All data points lie exactly on the polygon boundary.
//   data = [[0,0], [30,50], [60,40], [80,10], [50,-20], [20,-10]];
//   path = nurbs_curve(nurbs_interp(data, 3, closed=true), splinesteps=16);
//   polygon(path);
//   color("red") move_copies(data) circle(r=1, $fn=16);
//
// Example(3D,VPT=[0,0,10],VPR=[60,0,330],VPD=120): 3D closed curve
//   data3d = [[20,0,0],[0,20,20],[-20,0,0],[0,-20,10]];
//   debug_nurbs_interp(data3d, 3, splinesteps=32, closed=true);
//
// Example(2D): Get just the path
//   data = [[0,0], [10,30], [25,15], [40,35], [60,10], [80,25]];
//   path = nurbs_curve(nurbs_interp(data, 3), splinesteps=16);
//   stroke(path, width=0.5);
//   color("red") move_copies(data) circle(r=1, $fn=16);
//
// Example(2D): Low-level NURBS parameter list — nurbs_interp() returns a BOSL2 NURBS parameter list compatible with nurbs_curve(), debug_nurbs(), etc.
//   data = [[0,0], [10,30], [25,15], [40,35], [60,10], [80,25]];
//   result = nurbs_interp(data, 3);
//   curve = nurbs_curve(result, splinesteps=24);
//   stroke(curve, width=0.5);
//   color("red") move_copies(data) circle(r=1, $fn=16);
//
// Example(2D,Med,VPT=[40,20,0],VPD=160): Endpoint tangent control — Specify start and/or end tangent vectors.  Each vector is automatically scaled by the total chord length; a unit vector produces natural arc-length speed.  Magnitude > 1 increases pull, < 1 weakens it.
//   data = [[0,0], [20,30], [50,25], [80,0]];
//   // No tangent control (natural):
//   color("lime") stroke(nurbs_curve(nurbs_interp(data, 3)), width=0.3);
//   // Start going straight up, end going straight down:
//   color("blue") stroke(
//     nurbs_curve(nurbs_interp(data, 3, start_deriv=[0,1], end_deriv=[0,-1])), width=0.3);
//   // Start going right, end going right:
//   color("red") stroke(
//     nurbs_curve(nurbs_interp(data, 3, start_deriv=[1,0], end_deriv=[1,0])), width=0.3);
//   color("black") move_copies(data) circle(r=0.75, $fn=16);
//
// Example(2D,Med): An unconstrained NURBS curve.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//      debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1);
//
// Example(2D,Med): Controlling the start using derivatives. Note the effect of the starting derivative on the end of the curve.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1,
//      start_deriv=RIGHT);
//
// Example(2D,Med): Increasing the start derivative and adding an end derivative.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1,
//      start_deriv=2*RIGHT,end_deriv=RIGHT);
//
// Example(2D,Med): Adding an additional derivative at data point 1.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1,
//      deriv=[2*RIGHT,[0,1],undef,undef,undef,RIGHT]);
//
// Example(2D,Med): Unconstrained ends, but derivative control of the data points adjacent to the ends.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1,
//      deriv=[undef,[0,1],undef,undef,RIGHT,undef]);
//
// Example(2D,Med): Controlling shape with a derivative and a corner.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1,
//      deriv=[undef,[0,1],undef,undef,NAN,undef]);
//
// Example(2D,Med):  Zero curvature at the start and end.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1,
//      start_deriv=RIGHT,end_deriv=RIGHT, start_curvature=0,end_curvature=0);
//
// Example(2D,Med): Adjusting the curvature at the end points to match the attached arcs.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1,
//      start_deriv=RIGHT,end_deriv=RIGHT, start_curvature=1/10*unit([1000,1]),end_curvature=1/5
//      );
//      color("lime") {
//          stroke(arc(angle=[180,270], cp=[0,10],r=10));
//          stroke(arc(angle=[270,360], cp=last(data)+[0,5], r=5,$fn=32));
//      }
//
// Example(2D,Med): Curvature control at point 1 with derivative control at point 1 and 3.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1,
//      deriv=[undef,[0,1],undef,[1,0],undef,undef],
//      curvature=[undef,-1/10,undef,0,undef,undef]);
//
// Example(2D,Med): Taming the extremes by adding extra points.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1,
//      deriv=[undef,[0,1],undef,[1,0],undef,undef],
//      curvature=[undef,-1/10,undef,0,undef,undef],
//      extra_pts=2);
//
// Example(2D,Med):  The same data but for an unconstrained closed NURBS curve.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1, closed = true);
//
// Example(2D,Med): Adding extra points gives a better behaved curve that doesn't cross itself.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1, closed = true,
//      extra_pts = 2);
//
// Example(2D,Med):  Small derivatives at the first and last data points also calm the curve.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];        
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1, closed = true,
//      deriv=[[0,1]/4, undef, undef, undef, undef, [0,-1]/3]);
//
// Example(2D,Med): A NURBS curve with a derivative at pt 1, and a corner at pt 4. While closed=true, adding the corner converts the NURBS from closed to clamped.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1, closed = true,
//      deriv=[undef,[0,1],undef,undef,NAN,undef]);
//
// Example(2D,Med): The same input data but with corners at points 1 and 4. This yields two connected clamped NURBS.
//   data = [[0,0], [20,30], [30,90], [36,111], [50,25], [80,0]];
//   debug_nurbs_interp(data, degree=3, splinesteps=32, width=2, data_size=1, closed = true,
//      deriv=[undef,NAN,undef,undef,NAN,undef]);
//
// Example(2D,NoAxes): Keyhole Shape: A NURBS curve where closed = false, and the first and last data point the same.  But simply interpolating a NURBS through the data points yields disappointing results.
//   data = [[0,0],[0,10],[-5,20],[5,30],[15,20],[10,10],[10,0],[0,0]];
//   debug_nurbs_interp(data, degree=3, method="centripetal");
//
// Example(2D,NoAxes,VPT=[3,15,0],VPD=130): Keyhole Shape: Adding derivative constraints causes unwanted oscillation.
//   data = [[0,0],[0,10],[-5,20],[5,30],[15,20],[10,10],[10,0],[0,0]];
//      debug_nurbs_interp(data, degree=3, method="centripetal",
//      deriv=[undef,NAN,UP,RIGHT*1.3,DOWN,NAN,NAN,undef]);
//
// Example(2D,NoAxes): Keyhole Shape: Adding extra points calms oscillations.
//   data = [[0,0],[0,10],[-5,20],[5,30],[15,20],[10,10],[10,0],[0,0]];
//   debug_nurbs_interp(data, degree=3, method="centripetal",
//      deriv=[undef,NAN,UP,RIGHT*1.3,DOWN,NAN,NAN,undef],
//      extra_pts = 1, smooth = 3);
//
// Example(2D,NoAxes): Keyhole Shape: Constrained curvature at point 3 improves the shape.
//   data = [[0,0],[0,10],[-5,20],[5,30],[15,20],[10,10],[10,0],[0,0]];
//   debug_nurbs_interp(data, degree=3, method="centripetal",
//      deriv=[undef,NAN,UP,RIGHT*1.3,DOWN,NAN,NAN,undef],
//      curvature=[undef,undef,undef,-.1,undef,undef,undef,undef],
//      extra_pts = 1, smooth = 3);
//
// Example(2D,NoAxes,Big): Unconstrained NURBS through the same data points vary depending on the parameterization method chosen
//   data = [[0,0], [20,30], [35,120], [50,30], [70,0]];
//   method = ["length", "centripetal", "dynamic", "foley", "fang"];
//   color = ["blue","lime","yellow","orange","red"]; 
//   for (i = [0:4]) {
//      color(color[i]) {
//      debug_nurbs_interp(data, 3, closed = true, method = method[i], size = 5, data_size = 3);
//      move([80,100-i*15]) text(method[i]);
//    }
//   }
//
// Example(2D,NoAxes,Big): Adding extra points reduces the differences between the methods.
//   data = [[0,0], [20,30], [35,120], [50,30], [70,0]];
//   method = ["length", "centripetal", "dynamic", "foley", "fang"];
//   color = ["blue","lime","yellow","orange","red"]; 
//   for (i = [0:4]) {
//      color(color[i]) {
//      debug_nurbs_interp(data, 3, closed = true, method = method[i], extra_pts = 3, size = 5, data_size = 3);
//      move([80,100-i*15]) text(method[i]);
//    }
//   }
//
// Example(2D,NoAxes,Big): Switching from the default to smooth = 1 improves things further. 
//   data = [[0,0], [20,30], [35,120], [50,30], [70,0]];
//   method = ["length", "centripetal", "dynamic", "foley", "fang"];
//   color = ["blue","lime","yellow","orange","red"]; 
//   for (i = [0:4]) {
//      color(color[i]) {
//      debug_nurbs_interp(data, 3, closed = true, method = method[i], extra_pts = 3, smooth = 1, size = 5, data_size = 3);
//      move([80,100-i*15]) text(method[i]);
//    }
//   }
//
// Example(2D,NoAxes,Med,VPT=[37.5,0,0],VPD=275): We can generate a heart shape with a clamped NURBS where the first and last data points are co-incident, and we insert a corner at data point 4.
//   data = [[0,10], [25,20], [30,0], [20,-15], [0,-30], [-20,-15], [-30,0], [-25,20], [0,10]];
//   debug_nurbs_interp(data, 3, closed = false, method = "centripetal", corners=[4]);
//   path = nurbs_curve(nurbs_interp(data, 3, closed = false, method = "centripetal", corners=[4]));
//   right(75) stroke(path, closed = true);
//
// Example(2D,NoAxes,Med,VPT=[37.5,0,0],VPD=275): We can get the same result by dropping the last data point and setting closed=true. A closed=true case with a single corner is exactly equivalent to a closed=false case where the single corner occurs at coincident endpoints.
//   data = [[0,10], [25,20], [30,0], [20,-15], [0,-30], [-20,-15], [-30,0], [-25,20]];
//   debug_nurbs_interp(data, 3, closed = true, method = "centripetal", corners=[0,4]);
//   path = nurbs_curve(nurbs_interp(data, 3, closed = true, method = "centripetal", corners = [0,4]));
//   right(75) stroke(path, closed = true);
//
// Example(2D,NoAxes,Med,VPT=[37.5,0,0],VPD=275): For better shape control we can add derivative constraints and curvature control at data points 1 and 7
//   data = [[0,10], [25,20], [30,0], [20,-15], [0,-30], [-20,-15], [-30,0], [-25,20]];
//   debug_nurbs_interp(data, 3, closed = true, method = "centripetal", 
//      deriv = [NAN,[1,-1]*0.8,undef,undef,NAN,undef,undef,[1,1]*0.8],
//      curvature = [undef,-0.06,undef,undef,undef,undef,undef,-0.06]);
//   path = nurbs_curve(nurbs_interp(data, 3, closed = true, method = "centripetal", 
//      deriv = [NAN,[1,-1]*0.8,undef,undef,NAN,undef,undef,[1,1]*0.8],
//      curvature = [undef,-0.06,undef,undef,undef,undef,undef,-0.06]));
//   right(75) stroke(path, closed = true);
//
// Example(2D,NoAxes,Med,VPT=[37.5,0,0],VPD=275): Finer control of derivative direction made easier by specifying the angle.
//   data = [[0,10], [25,20], [30,0], [20,-15], [0,-30], [-20,-15], [-30,0], [-25,20]];
//   debug_nurbs_interp(data, 3, closed = true, method = "centripetal", 
//      deriv = [NAN,polar_to_xy(1.1,-40),undef,undef,NAN,undef,undef,polar_to_xy(1.1,40)],
//      curvature = [undef,-0.06,undef,undef,undef,undef,undef,-0.06]);
//   path3 = nurbs_curve(nurbs_interp(data, 3, closed = true, method = "centripetal", 
//      deriv = [NAN,polar_to_xy(1.1,-40),undef,undef,NAN,undef,undef,polar_to_xy(1.1,40)],
//      curvature = [undef,-0.06,undef,undef,undef,undef,undef,-0.06]));
//   right(75) stroke(path3, closed = true);
//
// Example(2D,Med,VPT=[30,15,0],VPD=147): Parameterization methods for sharp turns. For data with sudden direction changes or uneven chord spacing, "centripetal" and "dynamic" reduce unwanted oscillations.
//   // "length" (blue), "centripetal" (red), "dynamic" (green) compared.
//   sharp = [[0,0], [5,40],[6,40], [10,0], [50,0], [55,40],[56,42], [60,0]];
//   color("blue")   stroke(nurbs_curve(nurbs_interp(sharp, 3, method = "centripetal"), splinesteps=32), width=0.25);
//   color("red")    stroke(nurbs_curve(nurbs_interp(sharp, 3, method="foley"),         splinesteps=32), width=0.25);
//   color("lime") stroke(nurbs_curve(nurbs_interp(sharp, 3, method="dynamic"),       splinesteps=32), width=0.25);
//   color("black") move_copies(sharp) circle(r=.6, $fn=16);

 
function nurbs_interp(points, degree, method="centripetal", closed=false,
                      deriv=undef, start_deriv=undef, end_deriv=undef,
                      curvature=undef, start_curvature=undef, end_curvature=undef,
                      corners=undef, extra_pts=0, smooth=3) =
    assert(is_path(points, undef) && len(points) >= 2,
           "nurbs_interp: points must be a path (list of same-dimension vectors) with at least 2 points")
    assert(is_num(degree) && degree >= 1,
           "nurbs_interp: degree must be >= 1")
    assert(method == "length" || method == "centripetal" || method == "dynamic"
               || method == "foley" || method == "fang",
           str("nurbs_interp: method must be \"length\", \"centripetal\", \"dynamic\", \"foley\", or \"fang\", got \"", method, "\""))
    assert(is_undef(deriv) || (is_undef(start_deriv) && is_undef(end_deriv)),
           "nurbs_interp: use deriv= OR start_deriv=/end_deriv=, not both")
    assert(!closed || (is_undef(start_deriv) && is_undef(end_deriv)),
           "nurbs_interp: start_deriv/end_deriv only supported for closed=false")
    assert(is_undef(deriv) || len(deriv) == len(points),
           str("nurbs_interp: deriv= must have same length as points (",
               len(points), " points, ", is_undef(deriv) ? 0 : len(deriv), " deriv)"))
    assert(is_undef(curvature) || (is_undef(start_curvature) && is_undef(end_curvature)),
           "nurbs_interp: use curvature= OR start_curvature=/end_curvature=, not both")
    assert(!closed || (is_undef(start_curvature) && is_undef(end_curvature)),
           "nurbs_interp: start_curvature=/end_curvature= only supported for closed=false")
    assert(is_undef(curvature) || len(curvature) == len(points),
           str("nurbs_interp: curvature= must have same length as points (",
               len(points), " points, ", is_undef(curvature) ? 0 : len(curvature), " curvature)"))
    assert(is_undef(corners) || is_list(corners),
           "nurbs_interp: corners= must be a list of point indices")
    assert(is_undef(corners) || [for (c = corners) if (!is_int(c)) c] == [],
           str("nurbs_interp: corners= indices must be integers, got ", corners))
    assert(is_undef(corners) || len(corners) == 0 || (
               !closed
                 ? (min(corners) >= 1 && max(corners) <= len(points)-2)
                 : (min(corners) >= 0 && max(corners) <= len(points)-1)),
           str("nurbs_interp: corners= indices must be ",
               !closed ? str("interior (1..", len(points)-2, ")")
                       : str("valid point indices (0..", len(points)-1, ")")))
    assert(is_num(extra_pts) && extra_pts >= 0 && extra_pts == floor(extra_pts),
           str("nurbs_interp: extra_pts must be a non-negative integer, got ", extra_pts))
    assert(extra_pts == 0 || degree >= 2,
           "nurbs_interp: extra_pts requires degree >= 2")
    assert(smooth == 1 || smooth == 2 || smooth == 3,
           str("nurbs_interp: smooth must be 1, 2, or 3, got ", smooth))
    assert(smooth != 3 || degree >= 2,
           "nurbs_interp: smooth=3 (bending energy) requires degree >= 2")
    let(
        type     = closed ? "closed" : "clamped",
        raw = type == "clamped"
            ? _nurbs_interp_clamped(points, degree, method,
                                     deriv, start_deriv, end_deriv,
                                     curvature, start_curvature, end_curvature,
                                     corners, extra_pts, smooth)
            : _nurbs_interp_closed(points, degree, method, deriv, curvature,
                                    corners, extra_pts, smooth),
        eff_type = is_string(raw[3]) ? raw[3] : type,
        rot      = raw[2],
        n        = len(points),
        u        = type == "closed" && !is_string(raw[3])
                   ? list_rotate(
                         _interp_params(list_rotate(points, rot), method, closed=true),
                         -rot)
                   : type == "closed"
                     ? let(
                           aug_pts    = [for (k = [0:1:n-1]) points[(k + rot) % n], points[rot]],
                           aug_params = _interp_params(aug_pts, method)
                       )
                       [for (j = [0:1:n-1]) aug_params[(j - rot + n) % n]]
                   : _interp_params(points, method)
    )
    [eff_type, degree, raw[0], raw[1], undef, undef, u];





// Module: debug_nurbs_interp()
// Synopsis: Interpolates a NURBS using {{nurbs_interp()}} and displays the curve with informative overlays.
// Topics: NURBS Curves, Interpolation, Debugging
// See Also: nurbs_interp(), debug_nurbs()
//
// Usage:
//   debug_nurbs_interp(points, degree, [splinesteps=], [method=], [closed=], [deriv=], [start_deriv=], [end_deriv=], [curvature=], [start_curvature=], [end_curvature=], [corners=], [extra_pts=], [smooth=], [width=], [size=], [data_size=], [data_index=], [show_control=], [control_index=], [show_knots=], [show_deriv=], [show_curvature=]);
//
// Description:
//   Calls {{nurbs_interp()}} with the supplied arguments and displays the
//   resulting curve together with a informative overlays.  All interpolation
//   arguments are passed through unchanged; see {{nurbs_interp()}} for their 
//   descriptions.  The overlays are:
//   .
//   - **Data points** — red circles (2D) or spheres (3D) at each input point.
//     When `data_index=true` (the default), the point index is printed in red next
//     to its marker.  Set `data_size=0` to suppress display of the data point dots.
//   - **Derivative constraints** — a black arrow at each derivative constrained data point.
//     Arrow direction and length reflect the constraint vector, scaled to the average
//     point spacing.  When the derivative is NAN or a point has a corner, this is shown
//     using a black diamond.  Shown by default: set `show_deriv=false` to hide.
//   - **Curvature constraints** — a transparent green overlay at each curvature-constrained point.
//     In 2D the overlay is the osculating circle.  In 3D the overlay is a cylinder created
//     from the 3D osculating circle.  Zero curvature appears as a short green bar.
//     Shown by default: Set `show_curvature=false` to hide.
//   - **Knots** — Green crosses mark each knot position.  Not shown by default.  
//     Enable with `show_knots=true`.
//   - **Control points and polygon** — If you set `show_control=true` then a gray control polygon
//     Is displayed.  If you additionally set `control_index=true` then blue control-point
//     index labels appear.
//
// Arguments:
//   points  = List of 2-D or 3-D data points to interpolate through.
//   degree  = NURBS degree.
//   splinesteps     = Steps per knot span for curve rendering.  Default: `16`
//   ---
//   method          = Parameterization method; see {{nurbs_interp()}}.  Default: `"centripetal"`
//   closed          = If true, interpolate as a closed loop; if false, interpolate as clamped.  Default: `false`
//   deriv           = Per-point derivative constraints; see {{nurbs_interp()}}.  Default: `undef`
//   start_deriv     = Derivative at first point.  Default: `undef`
//   end_deriv       = Derivative at last point.  Default: `undef`
//   curvature       = Per-point curvature constraints; see {{nurbs_interp()}}.  Default: `undef`
//   start_curvature = Curvature at first point.  Default: `undef`
//   end_curvature   = Curvature at last point.  Default: `undef`
//   corners         = Corner indices; see {{nurbs_interp()}}.  Default: `undef`
//   extra_pts       = Extra control points; see {{nurbs_interp()}}.  Default: `0`
//   smooth          = Smoothness criterion for `extra_pts`; see {{nurbs_interp()}}.  Default: `3`
//   width           = Stroke width for the curve.  Arrows and other overlays scale with this.  Default: `1`
//   size            = Text size for labels on control points and data points.  Default: `3*width`
//   data_size       = Radius of the red data-point markers.  Set to `0` to hide data points and their labels.  Default: equal to `width`
//   data_index      = Show index labels next to each data point.  Only shown when `data_size > 0`.  Default: `true`
//   show_control    = Show the control polygon.  Default: `false`
//   control_index   = Show control-point index labels if `show_control=true`.  Default: `false`
//   show_knots      = Show knot position markers on the curve.  Default: `false`
//   show_deriv      = Show derivative-constraint arrows.  Default: `true`
//   show_curvature  = Show curvature-constraint circles / disks.  Default: `true`
//

module debug_nurbs_interp(points, degree, splinesteps=16, method="centripetal",
                          closed=false, deriv=undef,
                          start_deriv=undef, end_deriv=undef,
                          curvature=undef, start_curvature=undef, end_curvature=undef,
                          corners=undef, extra_pts=0, smooth=3,
                          width=1, size=undef, data_size=undef,
                          show_control=false, show_knots=false,
                          show_deriv=true, show_curvature=true,
                          control_index=false, data_index=true) {
    result = nurbs_interp(points, degree, method=method,
                          closed=closed, deriv=deriv,
                          start_deriv=start_deriv, end_deriv=end_deriv,
                          curvature=curvature, start_curvature=start_curvature,
                          end_curvature=end_curvature, corners=corners,
                          extra_pts=extra_pts, smooth=smooth);

    np          = len(points);
    dim         = len(points[0]);
    is2d        = (dim == 2);
    ds          = default(data_size, width);
    sz          = default(size, 3 * width);
    ctrl        = result[2];
    arrow_scale = (path_length(points)/2) / np;

    // Helpers project BOSL2 direction constants and pad dimensions automatically.
    eff_der  = _merge_deriv_list(np-1, deriv, dim=dim, start_deriv=start_deriv, end_deriv=end_deriv);
    eff_curv = _merge_curv_list(np-1, curvature, dim=dim, start_curvature=start_curvature, end_curvature=end_curvature);

    // --- Curve, control polygon, knot markers (delegated to debug_nurbs) ---
    debug_nurbs(result, splinesteps=splinesteps, width=width, size=sz,
                show_knots=show_knots, show_control=show_control,
                show_index=control_index);

    // --- Corner marks (NaN-deriv corners + explicit corners= indices) ---
    // 2D: rotated square stroke.  3D: octahedron wireframe.
    nan_corner_idxs = is_undef(eff_der) ? []
                    : [for (i = [0:1:np-1]) if (!is_undef(eff_der[i]) && is_nan(eff_der[i])) i];
    explicit_corner_idxs = default(corners, []);
    all_corner_idxs = deduplicate(sort(concat(nan_corner_idxs, explicit_corner_idxs)));
    for (i = all_corner_idxs)
        color("black")
            translate(points[i])
                if (is2d)
                    zrot(45) stroke(rect(3.5*width*ds), width=width/2, closed=true);
                else
                    vnf_wireframe(octahedron(size=5*width), width=width/4);

    // --- Derivative arrows (black, half width, arrow2 endcap) ---
    // Length = norm(eff_der[i]) * arrow_scale: preserves relative magnitudes;
    // arrow_scale = path_length(points)/np gives a geometry-relative baseline.
    if (show_deriv && !is_undef(eff_der))
        for (i = [0:1:np-1])
            if (!is_undef(eff_der[i]) && !is_nan(eff_der[i]) && norm(eff_der[i]) > 1e-12)
                color("black")
                    stroke([points[i], points[i] + eff_der[i] * arrow_scale],
                           width=width/2,
                           endcap1="butt", endcap2="arrow2");

    // --- Data points and index labels ---
    if (ds > 0)
        color("red")
            move_copies(points) {
                if (is2d) circle(r=ds, $fn=16);
                else      sphere(r=ds, $fn=16);
                if (data_index)
                    if (is2d)
                        fwd(2*ds) text(text=str($idx), size=sz, anchor=BACK);
                    else
                        rot($vpr) back(ds + sz/3) text3d(text=str($idx), size=sz, anchor=CENTER);
            }

    // --- Curvature overlays (rendered last so transparent objects don't occlude dots) ---
    // Validator already asserted every curvature-constrained point has a derivative,
    // so eff_der[i] is always defined and non-NaN here.
    if (show_curvature && !is_undef(eff_curv))
        color([0,1,0,0.1])
        for (i = [0:1:np-1])
            if (!is_undef(eff_curv[i])) {
                // cv is either a signed scalar (2D) or a dim-projected vector.
                cv    = eff_curv[i];
                kn    = is_num(cv) ? abs(cv) : norm(cv);
                T_hat = unit(eff_der[i]);
                if (kn < 1e-12) {
                    // Zero curvature: fixed-length segment (0.6*arrow_scale) along
                    // the exact derivative direction.
                    half = 0.3 * arrow_scale;
                    stroke([points[i] - T_hat * half,
                            points[i] + T_hat * half],
                           width=2*width, endcaps="butt");
                } else {
                    // Non-zero curvature: osculating circle (2D) or cylinder (3D).
                    // N_hat: unit principal normal — component of cv perpendicular to T_hat.
                    N_hat = is_num(cv)
                        ? // Signed scalar (2D): rotate T_hat 90° left or right by sign(cv).
                          sign(cv) * [-T_hat[1], T_hat[0]]
                        : // Vector: strip tangential component via vector_perp, then unit.
                          unit(vector_perp(T_hat, cv));
                    r   = 1 / kn;
                    ctr = points[i] + N_hat * r;
                    // move(ctr) applies to both 2D and 3D branches.
                    move(ctr)
                        if (is2d) {
                            circle(r=r);
                        } else {
                            // Cylinder in the osculating plane: axis along binormal B̂ = T̂ × N̂.
                            // cyl(orient=binom) aligns the cylinder axis to B̂ without rot().
                            binom = cross(T_hat, N_hat);
                            cyl(h=width, r=r, orient=binom);
                        }
                }
            }
}


// Function: nurbs_elevate_degree()
// Synopsis: Raises the degree of a clamped or open NURBS.
// Topics: NURBS Curves
// See Also: nurbs_interp(), nurbs_curve()
//
// Usage:
//   result = nurbs_elevate_degree(control, degree, [knots=], [mult=], [type=], [times=], [weights=]);
//   result = nurbs_elevate_degree(nurbs_param_list, [times=]);
//
// Description:
//   Raises the degree of a "clamped" or "open" NURBS by `times` steps, producing
//   a geometrically identical curve at the higher degree.  Returns a NURBS parameter list
//   of the form `[type, degree, control_points, knots, undef, weights]` that can be
//   passed directly to {{nurbs_curve()}} and other NURBS functions.  The returned `mult`
//   parameter is always undef; the returned `weights` will be defined only if you provided
//   weights in your input.  If you give `times=0` your input parameters are returned unchanged.  
//   .
//   An elevated curve has the same smoothness as the original at each knot.  A degree-2
//   curve that is $C^1$ at its knots will still be $C^1$ after elevation to degree 3,
//   not $C^2$ as a fresh cubic NURBS with simple knots would be.
//   .
//   Instead of providing separate parameters you can give a first parameter of the form of a
//   NURBS parameter list: `[type, degree, control, knots, mult, weights]`.  
//
// Arguments:
//   control = Control points, or a NURBS parameter list `[type, degree, ctrl, knots, mult, weights]`
//   degree  = Degree of NURBS
//   ---
//   knots   = Knot vector.  Default: uniform
//   mult    = List of multiplicities of the knots.  Default: all 1
//   type    = `"clamped"` or `"open"`.  Default: `"clamped"`
//   times   = Number of degree-elevation steps.  Default: `1`
//   weights = Weight at each control point

function nurbs_elevate_degree(control, degree, knots=undef,
                              type="clamped", times=1, weights=undef,
                              mult=undef) =
    // Accept a NURBS parameter list as the first argument.
    is_list(control) && in_list(control[0], ["closed","open","clamped"]) ?
         assert(len(control)>=6, "Invalid NURBS parameter list")
         assert(num_defined([degree,mult,weights,knots])==0,
                "Cannot give degree, mult, weights or knots when you provide a NURBS parameter list")
         times == 0 ? control
         : nurbs_elevate_degree(control[2], control[1], control[3],
                                type=control[0], times=times,
                                weights=control[5], mult=control[4])
  : times == 0
    ? [type, degree, control, knots, mult, weights]
    // Rational NURBS: lift to homogeneous space, elevate as a plain B-spline,
    // then extract weights from the last coordinate.  The recursive call handles
    // all asserts, knot normalization, and the times loop.
  : !is_undef(weights)
    ? assert(len(weights) == len(control),
             "nurbs_elevate_degree: weights must have same length as control points")
      let(
          homo      = [for (i = idx(control)) [each control[i]*weights[i],weights[i]]],
          r         = nurbs_elevate_degree(homo, degree, knots=knots, type=type, times=times, mult=mult),
          new_w     = [for (pt = r[2]) last(pt)],
          new_ctrl  = [for (pt = r[2]) slice(pt,0,-2)/last(pt) ]
      )
      [r[0], r[1], new_ctrl, r[3], undef, new_w]
    // Non-rational B-spline path.
  : assert(type == "clamped" || type == "open",
           str("nurbs_elevate_degree: type must be \"clamped\" or \"open\", got \"", type, "\""))
    assert(is_num(times) && times >= 1,
           "nurbs_elevate_degree: times must be a positive integer")
    assert(is_num(degree) && degree >= 1,
           "nurbs_elevate_degree: degree must be >= 1")
    assert(is_list(control) && len(control) >= 2,
           "nurbs_elevate_degree: need at least 2 control points")
    assert(is_undef(knots) || is_undef(mult) || len(mult) == len(knots),
           str("nurbs_elevate_degree: mult and knots must have the same length; got len(mult)=",
               is_undef(mult) ? "undef" : len(mult),
               " len(knots)=",
               is_undef(knots) ? "undef" : len(knots)))
    let(
        // Normalize (knots, mult) → internal format for _elevate_once.
        //
        //   clamped: xknots = [k0, interior..., km] — one copy each including endpoints.
        //   open:    xknots = full expanded knot vector (all multiplicities present).
        //
        // Neither knots nor mult → BOSL2-compatible uniform knots.
        //   clamped → interior format [0, uniform interior..., 1]
        //   open    → full expanded vector (length n+p+2, uniform)
        //
        // knots only (no mult): pass through unchanged.
        //
        // mult only (no knots): uniform positions 0..1 with given multiplicities.
        //   clamped: endpoint mult forced to degree+1; expand then strip.
        //   open:    full expanded vector.
        //
        // knots + mult: explicit distinct positions with per-knot multiplicities.
        //   clamped: endpoint mult forced to degree+1; expand then strip.
        //   open:    full expanded vector.
        xknots =
            is_undef(knots) && is_undef(mult)
            ? ( type == "clamped" ? lerpn(0, 1, len(control) - degree + 1)
              :                     lerpn(0, 1, len(control) + degree + 1) )
            : is_undef(mult) ? knots
            : is_undef(knots)
              ? let(
                    m   = len(mult),
                    adj = type == "clamped" && m >= 2
                          ? [degree+1, each [for (i = [1:1:m-2]) mult[i]], degree+1]
                          : mult,
                    pos = [for (i = [0:1:m-1]) m == 1 ? 0 : i / (m - 1)],
                    exp = [for (i = [0:1:m-1]) each repeat(pos[i], adj[i])]
                )
                type == "clamped"
                ? [for (i = [degree : 1 : len(exp) - degree - 1]) exp[i]]
                : exp
              : let(
                    m   = len(mult),
                    adj = type == "clamped" && m >= 2
                          ? [degree+1, each [for (i = [1:1:m-2]) mult[i]], degree+1]
                          : mult,
                    exp = [for (i = [0:1:m-1]) each repeat(knots[i], adj[i])]
                )
                type == "clamped"
                ? [for (i = [degree : 1 : len(exp) - degree - 1]) exp[i]]
                : exp
    )
    assert(type != "clamped" || len(xknots) >= 2,
           "nurbs_elevate_degree: clamped knots must have at least 2 entries [first,...,last]")
    assert(type != "open" || len(xknots) == len(control) + degree + 1,
           str("nurbs_elevate_degree: open knots must have length len(control)+degree+1 = ",
               len(control) + degree + 1, ", got ", len(xknots)))
    let(
        // _elevate_once works on the full expanded knot vector.
        // Clamped xknots = [k0, interior..., km]; expand to full by adding p copies
        // of each endpoint.  Open xknots is already full.  After elevation, strip the
        // p+1 endpoint copies back off for clamped so the output stays in xknots format.
        U_full    = type == "clamped"
                    ? concat(repeat(xknots[0], degree), xknots, repeat(last(xknots), degree))
                    : xknots,
        r         = _elevate_once(control, degree, U_full),
        // Degree elevation increases exterior-knot multiplicities as well.
        // Trim basis functions supported entirely outside the original open
        // domain so that public u=0..1 still describes the same curve segment.
        trim_left = type != "open" ? 0 :
                    max(0,len([for(k=r[1]) if(k<U_full[degree]) 1])-r[2]),
        trim_right = type != "open" ? 0 :
                     max(0,len([for(k=r[1]) if(k>U_full[len(control)]) 1])-r[2]),
        new_ctrl = type == "open" ? slice(r[0],trim_left,len(r[0])-trim_right-1) : r[0],
        new_knots = type == "clamped"
                    ? slice(r[1], degree+1, -degree-2)
                    : slice(r[1],trim_left,len(r[1])-trim_right-1)
    )
    times == 1
    ? [type, r[2], new_ctrl, new_knots, undef, undef]
    : nurbs_elevate_degree(new_ctrl, r[2], new_knots, type=type, times=times-1);


// Length is the integral of speed ||C'(u)|| over the public u-domain.
// We first split the requested interval at knot-span boundaries so each
// integration interval is smooth and quadrature never samples exactly at a knot.
// On each subinterval we compare 3-point and 5-point Gauss-Legendre rules
// and subdivide only where the two estimates differ beyond tolerance.

function _nurbs_speed_at_u(degree, pinfo, u, dim=undef) =
    let(
        control = pinfo[0],
        knot    = pinfo[2],
        bound   = pinfo[3],
        t       = is_undef(bound) ? u : bound[0] + (bound[1]-bound[0]) * u,
        scale   = is_undef(bound) ? 1 : (bound[1]-bound[0]),
        k       = _find_span(t, knot),
        dummy   = assert(!is_undef(k), "nurbs_length: u is outside the valid parameter domain"),
        local   = select(control, k-degree, k)
    )
    is_undef(dim) ?
        norm(scale * _nurbs_eval_deriv(knot, local, t, k, degree, 1))
  : let(
        Aw0   = _nurbs_eval_deriv(knot, local, t, k, degree, 0),
        Aw1   = scale * _nurbs_eval_deriv(knot, local, t, k, degree, 1),
        Cders = _rational_derivs_at_u([Aw0, Aw1], dim, 1)
    )
    norm(Cders[1]);


// n-point Gauss-Legendre rule over [a,b], reusing the shared node/weight
// table in _gauss_legendre() rather than hardcoding coefficients again.
function _nurbs_length_gl(n, degree, pinfo, a, b, dim=undef) =
    let(
        gl    = _gauss_legendre(n),
        nodes = gl[0],
        wts   = gl[1],
        m     = (a+b)/2,
        h     = (b-a)/2
    )
    h * sum([for (i=idx(nodes)) wts[i] * _nurbs_speed_at_u(degree, pinfo, m+h*nodes[i], dim)]);


function _nurbs_length_adapt(degree, pinfo, a, b, tol, maxdepth, dim=undef) =
    a >= b ? 0
  : let(
        i3  = _nurbs_length_gl(3, degree, pinfo, a, b, dim),
        i5  = _nurbs_length_gl(5, degree, pinfo, a, b, dim),
        err = abs(i5 - i3),
        m   = (a+b)/2
    )
    (maxdepth <= 0 || err <= tol * (1 + abs(i5)))
      ? i5
      : _nurbs_length_adapt(degree, pinfo, a, m, tol/2, maxdepth-1, dim)
      + _nurbs_length_adapt(degree, pinfo, m, b, tol/2, maxdepth-1, dim);


function _nurbs_length_range(degree, pinfo, start_u, end_u, tol, maxdepth, dim=undef) =
    let(
        breaks   = _nurbs_breaks(degree, pinfo),
        cuts     = [start_u,
                    each [for (b=breaks) if (b>start_u && b<end_u) b],
                    end_u],
        npieces  = len(cuts)-1,
        piece_tol = tol / max(1, npieces)
    )
    npieces <= 0 ? 0
  : sum([
        for (i=[0:1:npieces-1])
            _nurbs_length_adapt(degree, pinfo, cuts[i], cuts[i+1], piece_tol, maxdepth, dim)
    ]);


// Function: nurbs_length()
// Synopsis: Approximates the arc length of a NURBS curve.
// Topics: NURBS Curves
// See Also: nurbs_curve(), nurbs_curve_breaks()
// Usage:
//   len = nurbs_length(control, degree, [u=], [mult=], [weights=], [type=], [knots=], [tol=], [maxdepth=]);
//   len = nurbs_length(nurbs_param_list, [u=], [tol=], [maxdepth=]);
// Description:
//   Approximates the length of the curve over the parameter interval `u=[u0,u1]`, using
//   adaptive Gauss-Legendre quadrature: each knot span in the interval is integrated with
//   both a 3-point and a 5-point rule, and only subdivided further where the two estimates
//   disagree beyond `tol`.  For closed curves, if `u1 < u0` the length wraps across the seam.
//   The approximation length is very accurate when your curve has no cusps between knots.
//   To improve accuracy for the general case increase `tol`.  If you want more accuracy
//   when cusps appear between knots and you cannot divide the curve at the cusp, you
//   will get improved accuracy by increasing `maxdepth`.
// Arguments:
//   control = list of control points in any dimension or a NURBS parameter list
//   degree = degree of NURBS
//   ---
//   u = [u0, u1] specifying the parameter interval.  Default: [0, 1]
//   mult = list of multiplicities of the knots.  Default: all 1
//   weights = vector whose length is the same as control giving weights at each control point.  Default: all 1
//   type = One of "clamped", "closed" or "open" to define end point handling of the spline.  Default: "clamped"
//   knots = List of knot values.  Default: uniform
//   tol = requested numerical tolerance controlling adaptive refinement.  Smaller values usually improve accuracy but increase runtime.  This is not a strict bound on the final arc-length error.  Default: 1e-6
//   maxdepth = maximum adaptive subdivision depth.  Default: 10
// Example(2D,NoAxes): Compute the length of a curve
//   control = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   echo(nurbs_length(control, 2));
// Example(2D,NoAxes): Partial length on a closed curve
//   pts = [[13,43],[30,52],[49,22],[24,3]];
//   echo(nurbs_length(pts, 2, type="closed", u=[0.75,0.25]));
function nurbs_length(control, degree, u=[0,1], mult, weights, type="clamped", knots,
                      tol=1e-6, maxdepth=10) =
    is_list(control) && in_list(control[0], ["closed","open","clamped"]) ?
       assert(len(control)>=6, "Invalid NURBS parameter list")
       assert(num_defined([degree,mult,weights,knots])==0,
              "Cannot give degree, mult, weights or knots when you provide a NURBS parameter list")
       nurbs_length(control[2], control[1], u=u, mult=control[4], weights=control[5], type=control[0], knots=control[3],
                    tol=tol, maxdepth=maxdepth)
  : assert(is_vector(u,2) && u[0]>=0 && u[0]<=1 && u[1]>=0 && u[1]<=1,
           "u must be a 2-vector [u0,u1] with both entries in the interval [0,1]")
    assert(is_num(tol) && tol > 0, "tol must be a positive number")
    assert(is_int(maxdepth) && maxdepth >= 0, "maxdepth must be a non-negative integer")
    assert(is_undef(weights) || is_vector(weights, len(control)),
           "Weights should be a vector whose length is the number of control points")
    let(
        start_u = u[0], end_u = u[1],
        dim = is_undef(weights) ? undef : len(control[0]),
        eval_control = is_undef(weights)
                     ? control
                     : [for(i=idx(control)) [each control[i]*weights[i], weights[i]]],
        pinfo = _nurbs_param_info(eval_control, degree, mult, type, knots)
    )
    type=="closed" && end_u < start_u
      ? _nurbs_length_range(degree, pinfo, start_u, 1, tol/2, maxdepth, dim)
      + _nurbs_length_range(degree, pinfo, 0, end_u, tol/2, maxdepth, dim)
      : assert(end_u >= start_u, "u[1] must be >= u[0] unless type=\"closed\"")
        _nurbs_length_range(degree, pinfo, start_u, end_u, tol, maxdepth, dim);


// Build piece lengths for a directional sequence of u-cuts.
// Each entry is [u0, u1, piece_length], where u0->u1 is the travel direction.
// The length is always computed on the corresponding monotone interval.
function _nurbs_length_pieces_dir(degree, pinfo, cuts, tol, maxdepth, dim=undef) =
    let(
        npieces = max(0, len(cuts)-1),
        ptol    = tol / max(1, npieces)
    )
    [for (i=[0:1:npieces-1])
        let(
            u0 = cuts[i],
            u1 = cuts[i+1]
        )
        [u0, u1, _nurbs_length_range(degree, pinfo, min(u0,u1), max(u0,u1), ptol, maxdepth, dim)]
    ];


// Find which length piece contains the target travel distance.
// Returns [u0, u1, local_target] where local_target is measured from u0
// along the piece direction.
function _nurbs_find_piece(pieces, target, eps, i=0, accum=0) =
    i >= len(pieces) ? undef
  : target <= accum + pieces[i][2] + eps
    ? [pieces[i][0], pieces[i][1], max(0, target-accum)]
    : _nurbs_find_piece(pieces, target, eps, i+1, accum + pieces[i][2]);


// Bisection on a single directional piece [u0,u1], where travel starts at u0
// and proceeds monotonically to u1.  The target length is measured from u0.
function _nurbs_cut_bisect_dir(degree, pinfo, u0, u1, target, tol, u_tol, maxdepth, maxiter, dim=undef) =
    target <= 0 ? u0
  : maxiter <= 0 || abs(u1-u0) <= u_tol ? (u0+u1)/2
  : let(
        m   = (u0+u1)/2,
        sm  = u1 >= u0
            ? _nurbs_length_range(degree, pinfo, u0, m, tol, maxdepth, dim)
            : _nurbs_length_range(degree, pinfo, m, u0, tol, maxdepth, dim),
        err = abs(sm-target)
    )
    err <= tol * (1 + abs(target)) ? m
  : sm < target
    ? _nurbs_cut_bisect_dir(degree, pinfo, m, u1, target-sm, tol, u_tol, maxdepth, maxiter-1, dim)
    : _nurbs_cut_bisect_dir(degree, pinfo, u0, m, target,    tol, u_tol, maxdepth, maxiter-1, dim);


// Function: nurbs_cut()
// Synopsis: Finds the parameter value at a given arc length along a NURBS curve.
// Topics: NURBS Curves
// See Also: nurbs_length(), nurbs_curve(), nurbs_curve_breaks()
// Usage:
//   u2 = nurbs_cut(dist, control, degree, [mult=], [weights=], [type=], [knots=], [u=], [tol=], [u_tol=], [maxdepth=], [maxiter=]);
//   u2 = nurbs_cut(dist, nurbs_param_list, [u=], [tol=], [u_tol=], [maxdepth=], [maxiter=]);
// Description:
//   Finds the parameter value reached by traveling a signed distance `dist`
//   along the curve starting from `u`.  Positive distances move forward
//   in increasing curve parameter; negative distances move backward.  For
//   closed curves, the search wraps around the seam as needed in either
//   direction.  For clamped or open curves, an error is raised if the
//   requested distance exceeds the available curve length in the chosen direction.
// Arguments:
//   dist = signed distance to travel along the curve
//   control = list of control points in any dimension or a NURBS parameter list
//   degree = degree of NURBS
//   ---
//   mult = list of multiplicities of the knots.  Default: all 1
//   weights = vector whose length is the same as control giving weights at each control point.  Default: all 1
//   type = One of "clamped", "closed" or "open" to define end point handling of the spline.  Default: "clamped"
//   knots = List of knot values.  Default: uniform
//   u = start of the search interval in [0,1].  Default: 0
//   tol = requested numerical tolerance controlling the internal arc-length calculations.  Smaller values usually improve accuracy but increase runtime.  This is not a strict bound on the final error in the result.  Default: 1e-6
//   u_tol = stopping tolerance in parameter space for the inverse search.  Default: 1e-8
//   maxdepth = maximum adaptive subdivision depth used by the length calculations.  Default: 10
//   maxiter = maximum number of bisection steps in the inverse search.  Default: 50
// Example(2D,NoAxes): Find the point 50 units forward along a curve
//   control = [[5,0],[0,20],[33,43],[37,88],[60,62],[44,22],[77,44],[79,22],[44,3],[22,7]];
//   u2 = nurbs_cut(50, control, 2);
//   pt = nurbs_curve(control, 2, u=u2);
//   stroke(nurbs_curve(control, 2, splinesteps=16));
//   color("red") move(pt) circle(r=1.5, $fn=16);
// Example(2D,NoAxes): Go backward from a starting point
//   pts = [[13,43],[30,52],[49,22],[24,3]];
//   u2 = nurbs_cut(-20, pts, 2, u=0.6, type="closed");
//   pt = nurbs_curve(pts, 2, u=u2, type="closed");
//   stroke(nurbs_curve(pts, 2, splinesteps=16, type="closed"));
//   color("red") move(pt) circle(r=1.5, $fn=16);
function nurbs_cut(dist, control, degree, mult, weights, type="clamped", knots,
                   u=0, tol=1e-6, u_tol=1e-8, maxdepth=10, maxiter=50) =
    is_list(control) && in_list(control[0], ["closed","open","clamped"]) ?
       assert(len(control)>=6, "Invalid NURBS parameter list")
       assert(num_defined([degree,mult,weights,knots])==0,
              "Cannot give degree, mult, weights or knots when you provide a NURBS parameter list")
       nurbs_cut(dist, control[2], control[1], mult=control[4], weights=control[5], type=control[0], knots=control[3],
                u=u, tol=tol, u_tol=u_tol, maxdepth=maxdepth, maxiter=maxiter)
  : assert(is_num(dist), "dist must be a number")
    assert(is_num(u) && u>=0 && u<=1, "u must be in the interval [0,1]")
    assert(is_num(tol) && tol > 0, "tol must be a positive number")
    assert(is_num(u_tol) && u_tol > 0, "u_tol must be a positive number")
    assert(is_int(maxdepth) && maxdepth >= 0, "maxdepth must be a non-negative integer")
    assert(is_int(maxiter) && maxiter >= 0, "maxiter must be a non-negative integer")
    assert(is_undef(weights) || is_vector(weights, len(control)),
           "Weights should be a vector whose length is the number of control points")
    let(
        dim = is_undef(weights) ? undef : len(control[0]),
        eval_control = is_undef(weights)
                     ? control
                     : [for(i=idx(control)) [each control[i]*weights[i], weights[i]]],
        pinfo   = _nurbs_param_info(eval_control, degree, mult, type, knots),
        breaks  = _nurbs_breaks(degree, pinfo),
        forward = dist >= 0,

        mids1 = forward
              ? [for (b=breaks) if (b>u && b<1) b]
              : [for (b=breaks) if (b>0 && b<u) b],
        mids2 = type!="closed" ? []
              : forward
                ? [for (b=breaks) if (b>0 && b<u) b]
                : [for (b=breaks) if (b>u && b<1) b],

        rev1 = [for (i=[1:1:len(mids1)]) mids1[len(mids1)-i]],
        rev2 = [for (i=[1:1:len(mids2)]) mids2[len(mids2)-i]],

        cuts1 = forward
              ? [u, each mids1, 1]
              : [u, each rev1, 0],
        cuts2 = type!="closed" ? []
              : forward
                ? [0, each mids2, u]
                : [1, each rev2, u],

        pieces1 = _nurbs_length_pieces_dir(degree, pinfo, cuts1, tol, maxdepth, dim),
        pieces2 = type!="closed" ? []
                : _nurbs_length_pieces_dir(degree, pinfo, cuts2, tol, maxdepth, dim),
        pieces  = concat(pieces1, pieces2),

        total   = sum([for (p=pieces) p[2]]),
        eps     = tol * (1 + abs(total)),
        target  = type=="closed" && total > 0
                ? abs(dist) - floor(abs(dist)/total) * total
                : abs(dist)
    )
    total <= eps ? assert(abs(dist) <= eps, "nurbs_cut: curve has zero length") u
  : approx(target,0,eps) ? u
  : type!="closed" && approx(target, total, eps) ? (forward ? 1 : 0)
  : assert(type=="closed" || target <= total + eps,
           str("nurbs_cut: requested distance ",dist," exceeds the available curve length ",total," from u=",u))
    let(
        loc = _nurbs_find_piece(pieces, target, eps)
    )
    assert(!is_undef(loc), "nurbs_cut: failed to bracket the requested distance")
    _nurbs_cut_bisect_dir(degree, pinfo, loc[0], loc[1], loc[2], tol, u_tol, maxdepth, maxiter, dim);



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
// patches the collapse runs in homogeneous space and the geometric partials
// come from the quotient rule at each point.

function _nurbs_normals_grid(hpatch, degree, splinesteps, u, v, type, mult, knots, rational, two_sided) =
    let(
        // collapse v, then differentiate in u (also yields the surface points)
        rowcurves = [for (r = idx(hpatch))
            nurbs_curve(hpatch[r], degree[1], splinesteps=splinesteps[1], u=v, type=type[1], mult=mult[1], knots=knots[1])],
        ures = [for (b = idx(rowcurves[0]))
            nurbs_curve([for (r = idx(hpatch)) rowcurves[r][b]], degree[0], splinesteps=splinesteps[0], u=u,
                        type=type[0], mult=mult[0], knots=knots[0], deriv=[0,1], two_sided=true)],
        // collapse u, then differentiate in v
        colcurves = [for (c = idx(hpatch[0]))
            nurbs_curve(column(hpatch,c), degree[0], splinesteps=splinesteps[0], u=u, type=type[0], mult=mult[0], knots=knots[0])],
        vres = [for (a = idx(colcurves[0]))
            nurbs_curve([for (c = idx(hpatch[0])) colcurves[c][a]], degree[1], splinesteps=splinesteps[1], u=v,
                        type=type[1], mult=mult[1], knots=knots[1], deriv=1, two_sided=true)]
    )
    [for (a = idx(colcurves[0]))
        [for (b = idx(rowcurves[0]))
            _nurbs_normal_at(ures[b][0][a], ures[b][1][a], vres[a][b], rational, two_sided)]];


// Assemble the normal entry at one sample point from the (possibly two-sided)
// homogeneous partials.  hu and hv are singletons [t] or pairs [t_minus,t_plus]
// as returned by nurbs_curve(two_sided=true).

function _nurbs_normal_at(H, hu, hv, rational, two_sided) =
    let(
        S  = rational ? select(H,0,-2)/last(H) : H,
        w  = rational ? last(H) : 1,
        su = [for (h = hu) rational ? (select(h,0,-2) - last(h)*S)/w : h],
        sv = [for (h = hv) rational ? (select(h,0,-2) - last(h)*S)/w : h],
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
   vnf_vertex_array(tpts, style=style, row_wrap=type[flip?1:0]=="closed", col_wrap=type[flip?0:1]=="closed",reverse=reverse,triangulate=triangulate,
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
       vnf_vertex_array(tpts, style=style, row_wrap=type[flip?1:0]=="closed", col_wrap=type[flip?0:1]=="closed", reverse=reverse, triangulate=triangulate, cp=cp,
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

