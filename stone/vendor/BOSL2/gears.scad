//////////////////////////////////////////////////////////////////////////////////////////////
// LibFile: gears.scad
//   Provides involute spur gears, ring gears, crown face gears, and racks, with the option to
//   create helical and herringbone forms.  Provides octoid bevel gears and enveloping and
//   globoid (double enveloping) worm drives; the globoid worm can be constructed with asymmetric
//   teeth for easier printing.
//   .
//   The {{attach_gear()}} module lets you assemble and then automatically drive
//   a meshing gear chain without having to manually fiddle with gear spacing or teeth alignment for
//   the proper mesh.
//   .
//   Originally inspired by code by Leemon Baird, 2011, Leemon@Leemon.com.
// 
// Includes:
//   include <BOSL2/std.scad>
//   include <BOSL2/gears.scad>
// FileGroup: Parts
// FileSummary: Gears, racks, worms, and worm gears.
//////////////////////////////////////////////////////////////////////////////////////////////
include <threading.scad>
// BEGIN GEAR_API_COMPAT
// Transitional positional circular pitch. Only documented positional prefixes are captured.
function _gear_legacy_missing(v) = v == "__gear_legacy_omitted__";
function _gear_legacy_index(name,names) =
    let(found=[for(i=[0:1:len(names)-1]) if(names[i]==name) i])
    len(found)==0 ? undef : found[0];
function _gear_legacy_merge(p,n,fname,name) =
    assert(is_undef(p) || is_undef(n), str("\n", fname, ": ",name," supplied positionally and by name"))
    is_undef(p) ? n : p;
function _gear_legacy_args(fname,slots,extra,old_names,new_names,named,circ_pitch,mod,diam_pitch) =
    let(
        explicit_size=num_defined([mod,circ_pitch,diam_pitch])>0,
        has_pos=!_gear_legacy_missing(slots[0]),
        legacy=has_pos && (len(new_names)==0 || is_undef(slots[0]) || !explicit_size),
        order=legacy?old_names:new_names,
        excess=[for(i=[0:1:len(slots)-1]) if(i>=len(order) && !_gear_legacy_missing(slots[i])) i]
    )
    assert(_gear_legacy_missing(extra) && len(excess)==0,
           str("\nToo many positional arguments (only ",len(order),
               len(order)==1?" is accepted) for ":" are accepted) for ",fname))
    let(cp=_gear_legacy_merge(legacy && !_gear_legacy_missing(slots[0]) ? slots[0] : undef,circ_pitch,fname,"circ_pitch"),
        names=new_names, values=named,
        dimensions=[for(i=[0:1:len(names)-1])
            let(k=_gear_legacy_index(names[i],order),
                v=is_undef(k)?undef:slots[k])
            _gear_legacy_merge(_gear_legacy_missing(v)?undef:v,values[i],fname,names[i])],
        result=[cp,each dimensions]
    )
    legacy ? echo(str("DEPRECATED: ",fname,
        len(new_names)==0 ? ": name the size measure: mod=, circ_pitch=, or diam_pitch=."
            : ": positional circular pitch; use a named size followed by dimensions, or name dimensions to inherit size.")) result : result;
// END GEAR_API_COMPAT
_BOSL2_GEARS = is_undef(_BOSL2_STD) && (is_undef(BOSL2_NO_STD_WARNING) || !BOSL2_NO_STD_WARNING) ?
       echo("Warning: gears.scad included without std.scad; dependencies may be missing\nSet BOSL2_NO_STD_WARNING = true to mute this warning.") true : true;
_GEAR_PITCH = undef;
_GEAR_HELICAL = 0;
_GEAR_THICKNESS = 10;
_GEAR_PA = 20;
/// Resolved values published to the user's children; no historical pitch state.
$parent_gear_type = undef;
$parent_gear_mod = undef;
$parent_gear_teeth = undef;
$parent_gear_pa = undef;
$parent_gear_helical = undef;
$parent_gear_thickness = undef;
$parent_gear_face_width = undef;
$parent_gear_shaft_offset = undef;
$_gear_worm_face_data = undef;
$parent_gear_profile_shift = undef;
$parent_gear_worm_diam = undef;
$parent_gear_starts = undef;
$parent_gear_worm_length = undef;
$parent_gear_wheel_teeth = undef;
$parent_gear_left_handed = undef;
$parent_gear_clearance = undef;
$parent_gear_herringbone = undef;
$gear_rotation = 0;
$_gear_tooth_angle = 0;
$gear_ratio = 0;
$gear_travel = 0;
$_gear_tooth_travel = 0;
$gear_travel_ratio = 0;
$gear_input = undef;
$gear_contact_dir = undef;
$gear_contact_angle = undef;
$gear_chain_locs = [];
$gear_chain_axes = [];
/// Private mating and coordinate-frame bookkeeping.
$_gear_parent_spec = undef;
$_gear_attach_request = undef;
$_gear_frame_motion = ident(4);
$_gear_frame_phase = 0;
// Carrier support [angular displacement, signed gain]. Entry retains a distinct
// meshing parent while ordinary children belong to the carrier output shaft.
$_gear_carrier = undef;
$_gear_carrier_parent = undef;
$_gear_chain_active = false;
$_gear_driver = undef;
/// Motion ownership: constructors resolve tooth geometry; poses carry placement and drive displacement.
/// Ordinary tooth offsets are not drive input. Carrier state retains its meshing parent separately.
/// Driver/mount identities survive gear_shaft() and gear_exit_carrier(); neither starts a new drive.
// Motion provenance is independent of the geometry/reset scopes.
$_gear_drive_id = undef;
$_gear_mount_id = undef;
$_gear_motion_plane_ok = true;
$_gear_shaft_motion = undef;
$gear_angle_offset = 0;
$gear_travel_offset = 0;
$worm_length = undef;

$backlash = 0;
$_gear_rack_reference = undef;

function _gear_backlash(value) =
    let(b=default(value,default($backlash,0)))
    assert(is_finite(b) && b>=0, "\nbacklash (or $backlash) must be nonnegative and finite")
    b;
function _inherit_gear_param(name, val, pval, dflt, invert=false) =
    let(resolved=is_undef(val) ? default(pval,dflt) : val)
    assert(is_finite(resolved), str("\n", name," must be a finite number; got ",resolved))
    (!is_undef(pval) && is_undef(val) && invert ? -1 : 1)*resolved;
function _inherit_gear_pitch(fname,circ_pitch,diam_pitch,mod) =
    assert(num_defined([mod,circ_pitch,diam_pitch])<=1,
           str("\n", fname, ": specify only one of mod, circ_pitch, or diam_pitch"))
    assert(is_undef(mod) || (is_finite(mod) && mod>0), "\nmod must be greater than zero and finite")
    assert(is_undef(circ_pitch) || (is_finite(circ_pitch) && circ_pitch>0), "\ncirc_pitch must be greater than zero and finite")
    assert(is_undef(diam_pitch) || (is_finite(diam_pitch) && diam_pitch>0), "\ndiam_pitch must be greater than zero and finite")
    let(cp = num_defined([mod,circ_pitch,diam_pitch])>0
          ? circular_pitch(mod=mod,circ_pitch=circ_pitch,diam_pitch=diam_pitch)
          : is_undef($parent_gear_mod) ? undef : PI*$parent_gear_mod)
    assert(!is_undef(cp), str("\n", fname, ": no tooth size supplied or inherited; specify mod, circ_pitch, or diam_pitch.\n",
               "Earlier versions used circ_pitch=5 here. Specify circ_pitch=5 explicitly to retain that tooth size."))
    assert(is_finite(cp) && cp>0, str("\n", fname, ": inherited tooth size must be greater than zero and finite; got ",cp))
    cp;
// Resolve the rack-only alias before API dispatch, defaults, or inheritance.
function _rack_circ_pitch(fname,pitch,circ_pitch,mod,diam_pitch) =
    assert(num_defined([pitch,circ_pitch,mod,diam_pitch])<=1,
           str("\n", fname, ": specify only one of pitch=, circ_pitch=, mod=, or diam_pitch="))
    is_undef(pitch) ? circ_pitch : pitch;
function _inherit_gear_pa(pressure_angle) =
    _inherit_gear_param(name="pressure_angle", val=pressure_angle, pval=$parent_gear_pa, dflt=20);
function _inherit_gear_helical(helical,invert=false,rack=false) =
    // The native herringbone rack mirrors a different extrusion axis from a
    // spur. Its canonical automatic orientation therefore needs the SAME sign.
    let(rack_herringbone=default($parent_gear_herringbone,false) &&
                         (rack || $parent_gear_type=="rack"))
    _inherit_gear_param(name="helical", val=helical, pval=$parent_gear_helical, dflt=0,
                        invert=invert && !rack_herringbone);
/// A crown publishes the pinion used to generate its tooth spaces.
function _crown_spur_value(value,slot,fallback=undef) =
    is_def(value)?value:$parent_gear_type=="crown"?$_gear_parent_spec[16][slot]:fallback;

function _inherit_gear_thickness(thickness,dflt=10) =
    _inherit_gear_param(name="thickness",val=thickness,
        pval=$parent_gear_type=="crown" ?
                $parent_gear_face_width : $parent_gear_thickness,dflt=dflt);
/// Same shaft-axis angle spelling accepted by both bevel APIs.
function _gear_shaft_angle(shaft_angle,drive_angle) =
    assert(num_defined([shaft_angle,drive_angle])<=1,
           "\nspecify only one of shaft_angle and drive_angle")
    let(angle=first_defined([shaft_angle,drive_angle,90]))
    assert(is_finite(angle) && angle>0 && angle<180,
           str("\nshaft_angle/drive_angle must be between 0 and 180 degrees; got ",angle))
    angle;
// Bevel-only compatibility: the old right_handed and the consistent
// left_handed spelling are inverse aliases, not independent options.
function _gear_left_handed(left_handed,right_handed,default_left=false) =
    assert(is_undef(left_handed) || is_bool(left_handed), "\nleft_handed must be boolean")
    assert(is_undef(right_handed) || is_bool(right_handed), "\nright_handed must be boolean")
    assert(num_defined([left_handed,right_handed])<=1, "\nSpecify left_handed OR right_handed, not both")
    is_undef(right_handed) ? default(left_handed,default_left) : !right_handed;
/// The worm's mate tooth count controls its double-enveloping throat.
function _gear_mate_teeth(teeth,mate_teeth) =
    assert(num_defined([teeth,mate_teeth])<=1,
           "\nspecify only one of teeth and mate_teeth")
    first_defined([teeth,mate_teeth,$parent_gear_wheel_teeth]);
function _gear_worm_length(l,length,h,height,worm_length) =
    assert(num_defined([l,length,h,height,worm_length])<=1,
           "\nspecify only one of l, length, h, height, and worm_length")
    first_defined([l,length,h,height,worm_length,$parent_gear_worm_length,100]);
/// Shared worm aliases are resolved before literal defaults or derived geometry.
/// Keep them outside the removable positional-size compatibility blocks.
function _gear_worm_diameter(d,worm_diam,dflt,worm_root_diam,mod,circ_pitch,diam_pitch,clearance,family=1) =
    assert(num_defined([d,worm_diam,worm_root_diam])<=1,
           "\nspecify only one of d, worm_diam and worm_root_diam")
    let(value=is_undef(worm_root_diam)
            ? first_defined([d,worm_diam,$parent_gear_worm_diam,dflt])
            : _gear_worm_pitch_from_root(worm_root_diam,mod,circ_pitch,diam_pitch,clearance,family))
    assert(is_finite(value) && value>0,
           str("\nworm_diam, d or worm_root_diam must be supplied and must be greater than zero and finite; got ",value))
    value;
/// Convert a nominal minimum root diameter before reference geometry is built.
/// The cylindrical and globoid families inherit clearance independently.
function _gear_worm_pitch_from_root(root,mod,cp,dp,clearance,family) =
    assert(is_finite(root) && root>0,
           "\nworm_root_diam must be positive and finite")
    let(m=_inherit_gear_pitch("worm_root_diam",cp,dp,mod)/PI,
        c=default(clearance,default(_gear_worm_family($parent_gear_type)==family
                                   ?$parent_gear_clearance:undef,m/4)))
    assert(is_finite(c) && c>=0,"\nclearance must be nonnegative and finite")
    root+2*(m+c);

function _gear_worm_starts(starts,worm_starts) =
    assert(num_defined([starts,worm_starts])<=1,
           "\nspecify only one of starts and worm_starts")
    let(value=first_defined([starts,worm_starts,$parent_gear_starts,1]))
    assert(is_int(value) && value>0,
           str("\nstarts (or worm_starts) must be a positive integer; got ",value))
    value;
// Section: Legacy Gear Parameters and Migration
//   Legacy invocation of many gear modules and functions has the form
//   `spur_gear(circ_pitch, teeth, thickness, ...)`
//   The gears parameter order is migrating to a unified calling convention
//   where the size **must** be given as a named parameter:
//   `mod=`, `circ_pitch=`, or `diam_pitch=`.  You can still give the size first,
//   so an invocation with 3 positional parameters becomes `spur_gear(circ_pitch=10, 47, 15)`.
//   Gear parameters can be inherited from parent gears.  If you want to use inheritance, use all named arguments:
//   `spur_gear(teeth=20, thickness=10)`. Fully named call will always work correctly.  
//   An old style call such as `spur_gear(5,20,10)` still means circ_pitch 5, 20 teeth and
//   thickness 10, and emits a deprecation message.  The legacy default gear size, which is no longer supported, was 
//   `circ_pitch=5`.  The legacy support is temporary and will be removed in July 2027 with the
//   final migration.
//   .
//   The legacy crown gear was inaccurate and didn't have a proper mesh.  An accurate model requires that the crown gear be sized to the mating spur gear.
//   If you must adapt an existing model that places two different spur gears into a crown gear, try using the larger tooth count for `mate_teeth`.  
// Section: Quick Introduction to Gears
//   This section gives a quick overview of gears with a focus on the information you need
//   to know to understand the gear parameters and create some gears.  The topic of gears is very complex and highly technical and
//   this section provides the minimal information needed for gear making.  If you want more information about the
//   details of gears, consult the references below, which are the ones that we consulted when writing the library code.
//   - Tec Science
//       * [Involute Gears](https://www.tec-science.com/mechanical-power-transmission/involute-gear/geometry-of-involute-gears/)
//       * [Gear engagement](https://www.tec-science.com/mechanical-power-transmission/involute-gear/meshing-line-action-contact-pitch-circle-law/)
//       * [Gears meshing with racks](https://www.tec-science.com/mechanical-power-transmission/involute-gear/rack-meshing/)
//       * [Gear undercutting](https://www.tec-science.com/mechanical-power-transmission/involute-gear/undercut/)
//       * [Profile shifting](https://www.tec-science.com/mechanical-power-transmission/involute-gear/profile-shift/)
//       * [Detailed gear calculations](https://www.tec-science.com/mechanical-power-transmission/involute-gear/calculation-of-involute-gears/)
//       * [Worm drive](https://www.tec-science.com/mechanical-power-transmission/gear-types/worms-and-worm-gears/)
//       * [Bevel gears](https://www.tec-science.com/mechanical-power-transmission/gear-types/bevel-gears/)
//   - SDPSI (A long document covering a variety of gear types and gear calculations)
//       * [Elements of Gear Technology](https://www.sdp-si.com/resources/elements-of-metric-gear-technology/index.php)
//   - Drivetrain Hub (A collection of "notebooks" on some gear topics)
//       * [Gear Geometry, Strength, Tooling and Mechanics](https://drivetrainhub.com/notebooks/#toc)
//   - Crown Face Gears
//       * [Crown Gearboxes](https://mag.ebmpapst.com/en/industries/drives/crown-gearboxes-efficiency-energy-savings-decentralized-drive-technology_14834/)
//       * [Crown gear pressure angle](https://mag.ebmpapst.com/en/industries/drives/the-formula-for-the-pressure-angle_14624/)
//       * [Face Gears: Geometry and Strength](https://www.geartechnology.com/ext/resources/issues/0107x/kissling.pdf)
//       * [NASA Handbook on Face Gear Drives](https://ntrs.nasa.gov/citations/20000027536)
// Subsection: Involute Spur Gears
// The simplest gear form is the involute spur gear, which is an extrusion of a two dimensional form.
// Figure(3D,Med,NoAxes,VPT=[4.62654,-1.10349,0.281802],VPR=[55,0,25],VPD=236.957): Involute Spur Gear
//   spur_gear(mod=5,teeth=18,pressure_angle=20,thickness=25,shaft_diam=15);
// Continues:
//   The term "involute" refers to the shape of the teeth:  the curves of the teeth are involutes of circles, 
//   which are curves that optimize gear performance.
// Figure(2D,Med,NoAxes,VPT=[8,74,0],VPR=[0,0,0],VPD=150): The three marked circles are key references on gear teeth.  The pitch circle, which is roughly in the middle of the teeth, is the reference used to define the pitch of teeth on the gear.  The pressure angle is the angle the tooth makes with the pitch circle.  In this example, the pressure angle is 20° as shown by the red lines.  
//   $fn=128;
//   intersection(){
//     spur_gear2d(mod=5,teeth=30,pressure_angle=20);
//     back(82)rect([45, 20],anchor=BACK);
//   }
//   color("black"){
//     stroke(arc(r=_root_radius_basic(mod=5,teeth=30),angle=[70,110]),width=.25);
//     stroke(arc(r=pitch_radius(mod=5,teeth=30),angle=[70,110]),width=.25);
//     stroke(arc(r=outer_radius(mod=5,teeth=30),angle=[70,110]),width=.25);
//     back(63.5)right(24.2)text("root circle",size=2.5);
//     back(69.5)right(26.5)text("pitch circle",size=2.5);
//     back(74)right(28)text("outer circle",size=2.5);    
//   }  
//   base = _base_radius(mod=5, teeth=30);
//   pitchpt = pitch_radius(mod=5, teeth=30);
//   color("red"){
//     zrot(87-360/30) zrot(20,cp=[pitchpt,0]) stroke([[base-5,0],[base+15,0]], width=0.25);
//     zrot(87-360/30) stroke([[pitchpt,0],[pitchpt+11,0]], width=0.25);
//     right(8.3) back(74) zrot(87-360/30) zrot(10,cp=[pitchpt,0]) stroke(arc(angle=[0,20],r=10.5),endcaps="arrow2",width=.25);
//     back(84) right(13) text("pressure angle",size=2.5);
//   }
//   stroke(arc(r=pitch_radius(mod=5,teeth=30),angle=[87,87+12]),width=.4,endcaps="arrow2",color="red");
//   color([1,0,0,1])     back(70)right(-13)zrot(4)text("circular pitch", size=2.5);
// Continues:
//   The size of the teeth can be specified as the *circular pitch*, which is the tooth width, or more precisely,
//   the distance along the pitch circle from the start of one tooth to the start of the text tooth.
//   The circular pitch can be computed as
//   `PI*d/teeth` where `d` is the diameter of the pitch circle and `teeth` is the number of teeth on the gear.
//   This simply divides up the pitch circle into the specified number of teeth.  However, the customary
//   way to specify metric gears is using the module, ratio of the diameter of the gear to the number of teeth: `m=d/teeth`.
//   The module is hence the circular pitch divided by a factor of π.  A third way, and the most common for Imperial gears,
//   is to give the size using the diametral pitch,
//   which is the number of teeth that fit on a gear with a diameter of one inch, or π times the number of teeth per inch.
//   Note that for the module or circular pitch, larger values make larger teeth,
//   but for the diametral pitch, the opposite is true.  Throughout this library, module and circular pitch
//   are specified basic OpenSCAD units, so if you work in millimeters and want to give circular pitch in inches, be
//   sure to multiply by `INCH`.  The diametral pitch is given based on inches under the assumption that OpenSCAD units are millimeters.
//   .
//   You cannot directly specify the size of a gear.  The diameter of a gear depends on its tooth count
//   and tooth size.  If you want a gear with a particular diameter you can get close by setting the module to `d/teeth`,
//   but that specifies the pitch circle, so the gear teeth will have a somewhat larger radius.  You should **not**
//   apply scale() to gears.  Always change their size by adjusting the tooth size parameters.  
//   .
//   Basic gears as shown above will mesh when their pitch circles are tangent.
//   The critical requirements for two gears to mesh are that
//   - The teeth are the same size
//   - The pressure angles are identical
//   .
//   Increasing pressure angle makes the tooth stronger, increases power transmission, and can reduce tooth interference for
//   gears with a small number of teeth, but it also increases gear wear and meshing noise.  Higher pressure angles also
//   increase the force that tries to push the gears apart, and hence the load on the gear axles.  The current standard pressure
//   angle is 20°.  It replaces an old 14.5° standard.  
// Figure(2D,Med,NoAxes): Teeth of the same size with different pressure angles.  The industry standard is 20°.
//   pang = [30,20,14.5];
//   ycopies(n=3, spacing=25){
//     intersection(){
//       spur_gear2d(mod=5, teeth=30, pressure_angle=pang[$idx]);
//       back(82) rect([45,20], anchor=BACK);
//     }
//     back(68) right(26) text(str(pang[$idx]), size=6.5);
//   }
// Continues:
//   In order for the gear teeth to fit together, and to allow space for lubricant, the valleys of the teeth
//   are made deeper by the `clearance` distance.  This defaults to `module/4`.  
// Figure(2D,Med,NoAxes,VPT=[5.62512,-1.33268,-0.0144912],VPR=[0,0,0],VPD=126): The clearance is extra space at the tooth valley that separates the tooth tip (in green) from the tooth valley below it.  
//   intersection(){
//     rack2d(mod=5, teeth=10, bottom=15, pressure_angle=14.5);
//     rect([35,20]);
//   }  
//   color("lightgreen")render()
//   intersection(){
//      back(gear_dist(mod=5, teeth1=146, teeth2=0 ,profile_shift1=0))
//          spur_gear2d(mod=5, teeth=146, profile_shift=0, pressure_angle=14.5);
//      rect([45,20]);
//   }   
//   color("black") {
//       stroke([[-10,-5],[20,-5]], width=.25);
//       stroke([[-10,-6.2],[20,-6.2]], width=.25);
//       fwd(6.4) right(22) text("clearance", size=2.5);
//   }    
// Continues:
//   If the clearance is too large it can lead to a self-intersecting gear profile.  When this occurs, you
//   will see a message indicating that the profile was clipped, and what the required clearance is to
//   avoid the clipping.  This can be a starting point for adjusting the clipping.  Typical gear pressure angles,
//   as noted above, are 14.5°, 20°, or sometimes 25°, but in some cases, larger pressure angles
//   may be useful.  These large pressure angles can give rise to self-intersecting gear geometry even
//   with a zero clearance.  To get a valid model, such gears need a **negative** clearance value.
// Figure(2D,NoAxes): This gear has a 55° pressure angle. If you don't specify clearance, the message tells you it clipped at -2.2.  Here we have used -2.3 to avoid a sharp corner in the valleys between teeth.  
//   spur_gear2d(mod=5, teeth=7, profile_shift=0, pressure_angle=55,clearance=-2.3);
// Continues:
//   Another clearance requirement can present a serious problem when the number of teeth is low.  As the gear rotates, the
//   teeth may interfere with each other.  This may require undercutting the gear teeth to create space, which weakens the teeth.
//   Is is best to avoid gears with very small numbers of teeth when possible.  
// Figure(2D,Med,NoAxes,VPT=[0.042845,6.5338,-0.0144912],VPR=[0,0,0],VPD=126):  The green gear with only five teeth has a severe undercut, which weakens its teeth.  This undercut is necessary to avoid interference with the teeth from the other gear during rotation.  Note that the yellow rack tooth is deep into the undercut space.
//   ang=16;
//   rack2d(mod=5, teeth=3, bottom=15, pressure_angle=14.5, rounding=0);
//   left(2*PI*pitch_radius(mod=5, teeth=5)*ang/360)
//   color("lightgreen")
//     back(gear_dist(mod=5, teeth1=5, profile_shift1=0, teeth2=0))
//       zrot(ang)
//         spur_gear2d(mod=5, teeth=5, clearance=.00001, profile_shift=0, pressure_angle=14.5, shaft_diam=5);
// Subsection: Corrected Gears and Profile Shifting
//   A solution to the problem of undercutting is to use profile shifting.  Profile shifting uses a different portion of the
//   involute curve to form the gear teeth, and this adjustment to the tooth form can eliminate undercutting, while
//   still allowing the gear to mesh with unmodified gears.  Profile shifting
//   changes the diameter at which the gear meshes so it no longer meshes at the pitch circle.  
//   A profile shift of `x`
//   will increase the mesh distance by approximately `x*m` where `m` is the gear module.  The exact adjustment,
//   which you compute with {{gear_dist()}}, is a complex calculation that depends on the profile shifts of both meshing gears.  This means that profile shifting
//   can also be used to fine tune the spacing between gears.  When the gear has many teeth a negative profile shift may
//   be able to bring the gears slightly closer together, while still avoiding undercutting.
//   Profile shifting also changes the effective pressure angle of the gear engagement.
// Figure(2D,Med,NoAxes): The green gear is a 7 tooth gear without profile shifting.  Its teeth are narrow and weak at their base.  In yellow is the same gear, profile shifted.  It has much stronger teeth.  The profile shifted gear also has a larger root circle radius and longer teeth.  
//   spur_gear2d(mod=5, teeth=7);
//   color("green")spur_gear2d(mod=5, teeth=7, profile_shift=0);
// Continues:
//   The minimum number of teeth to avoid undercutting is 17 for a pressure angle of 20°, but it is 32 for a pressure
//   angle of 14.5°.  It can be computed as `2/(sin(alpha))^2` where `alpha` is the pressure angle.
//   By default, the gear modules produce corrected gears.  You can override this by specifying the profile shift
//   yourself.  A small undercut may be acceptable, for example: a rule of thumb indicates that gears as small as 14
//   teeth are OK with a 20° pressure angle, because the undercut is too small to weaken the teeth significantly.  
// Figure(2D,Med,NoAxes,VPT=[1.33179,10.6532,-0.0144912],VPR=[0,0,0],VPD=155.556): Basic five tooth gear form on the left.  Corrected gear with profile shifting on the right.  The profile shifted teeth lack the weak undercut section.  The axis of the corrected gear is shifted away from the mating rack.
//   $fn=32;
//   ang1=-20;
//   ang2=20;
//   color("blue")
//   left(2*PI*pitch_radius(mod=5, teeth=5)*ang1/360)
//   left(3*5*PI/2)
//     back(gear_dist(mod=5,teeth1=5,profile_shift1=0,teeth2=0,pressure_angle=14.5))
//       zrot(ang1)
//          spur_gear2d(mod=5, teeth=5, profile_shift=0, pressure_angle=14.5, shaft_diam=2);
//   color("green")
//   left(2*PI*pitch_radius(mod=5, teeth=5)*ang2/360)
//   right(3*5*PI/2)
//     back(gear_dist(mod=5, teeth1=5, teeth2=0,pressure_angle=14.5))
//       zrot(ang2)
//         spur_gear2d(mod=5, teeth=5, pressure_angle=14.5, shaft_diam=2);
//   rack2d(teeth=4, bottom=15, mod=5, pressure_angle=14.5);
// Continues:
//   Profile shifting brings with it another complication: in order to maintain the specified clearance, the tips of the
//   gear teeth need to be shortened.  The shortening factor depends on characteristics of both gears, so it cannot
//   be automatically incorporated.  (Consider the situation where one gear mates with multiple other gears.)  With modest
//   profile shifts, you can probably ignore this adjustment, but with more extreme profile shifts, it may be important.
//   You can compute the shortening parameter using {{gear_shorten()}}.  The actual shortening distance is obtained
//   by scaling the shortening factor by the gear's module.  
// Figure(2D,Big,NoAxes,VPT=[55.8861,-4.31463,8.09832],VPR=[0,0,0],VPD=325.228): With large profile shifts the teeth need to be shortened or they don't have clearance in the valleys of the teeth in the meshing gear.  
//   teeth1=25;
//   teeth2=19;
//   mod=4;
//   ps1 = 0.75;
//   ps2 = 0.75;
//   d = gear_dist(mod=mod, teeth1=teeth1,teeth2=teeth2,helical=0,profile_shift1=ps1,profile_shift2=ps2);
//   color("lightblue")
//     spur_gear2d(mod=mod,teeth=teeth1,profile_shift=ps1,gear_spin=-90);
//   right(d)
//     spur_gear2d(mod=mod,teeth=teeth2,profile_shift=ps2,gear_spin=-90);
//   right(9)stroke([[1.3*d/2,0],[d/2+4,0]], endcap2="arrow2",color="black");
//   fwd(2)right(d/2+25)color("black"){back(4)text("No clearance",size=6);
//                           fwd(4)text("at tooth tip",size=6);}
// Figure(2D,Big,NoAxes,VPT=[55.8861,-4.31463,8.09832],VPR=[0,0,0],VPD=325.228): Applying the correct shortening factor restores the clearance to its set value.  
//   teeth1=25;
//   teeth2=19;
//   mod=4;
//   ps1 = 0.75;
//   ps2 = 0.75;
//   d = gear_dist(mod=mod, teeth1=teeth1,teeth2=teeth2,helical=0,profile_shift1=ps1,profile_shift2=ps2);
//   shorten=gear_shorten(teeth1=teeth1,teeth2=teeth2,helical=0,profile_shift1=ps1,profile_shift2=ps2);
//   color("lightblue")
//     spur_gear2d(mod=mod,teeth=teeth1,profile_shift=ps1,shorten=shorten,gear_spin=-90);
//   right(d)
//     spur_gear2d(mod=mod,teeth=teeth2,profile_shift=ps2,shorten=shorten,gear_spin=-90);
//   right(9)stroke([[1.3*d/2,0],[d/2+4,0]], endcap2="arrow2",color="black");
//   fwd(2)right(d/2+25)color("black"){back(4)text("Normal",size=6);
//                           fwd(4)text("Clearance",size=6);}
// Subsection: Helical Gears
//   Helical gears are a modification of spur gears.  They can replace spur gears in any application.  The teeth are cut
//   following a slanted, helical path.  The angled teeth engage more gradually than spur gear teeth, so they run more smoothly
//   and quietly.  A disadvantage of helical gears is that they have thrust along the axis of the gear that must be 
//   accommodated.  Helical gears also have more sliding friction between the meshing teeth compared to spur gears. 
// Figure(3D,Med,NoAxes,VPT=[3.5641,-7.03148,4.86523],VPR=[62.7,0,29.2],VPD=263.285): A Helical Gear
//   spur_gear(mod=5,teeth=18,pressure_angle=20,thickness=35,helical=-29,shaft_diam=15,slices=15);
// Continues:
//   Helical gears have the same compatibility requirements as spur gears, with the additional requirement that
//   the helical angles must be opposite each other, so a gear with a helical angle of 35 must mesh with one
//   that has an angle of −35.  The industry convention refers to these as left-handed and right handed.  In
//   this library, positive helical angles produce a left handed gear and negative angles produce a right handed gear.
// Figure(3D,Med,NoAxes,VPT=[73.6023,-29.9518,-12.535],VPR=[76,0,1.2],VPD=610): Left and right handed helical gears at 35°.
//   spur_gear(mod=5, teeth=20, helical=35, thickness=70,slices=15);
//   right(150)
//   spur_gear(mod=5, teeth=20, helical=-35, thickness=70,slices=15);
//   down(22)
//   left(60)
//   fwd(220)
//   rot($vpr)
//   color("black")text3d("left handed    right handed",size=18);
//   down(52)
//   left(55)
//   fwd(220)
//   rot($vpr)
//   color("black")text3d("helical=35     helical=−35",size=18);
// Continues:
//   The pitch circle of a helical gear is larger compared to a spur gear
//   by the cosine of the helical angle, so you cannot simply drop helical gears in to replace spur gears without
//   making other adjustments.  This dependence does allow you to make 
//   make much bigger spacing adjustments than are possible with profile shifting—without changing the tooth count.
//   The {{gear_dist()}} function will also compute the appropriate gear spacing for helical gears.
//   The effective pressure angle of helical gears is larger than the nominal pressure angle.  This can make it possible
//   to avoid undercutting without having to use profile shifting, so smaller tooth count gears can be more effective
//   using the helical form. 
// Figure(Anim,Med,Frames=8,NoAxes,VPT=[43.8006,15.9214,3.52727],VPR=[62.3,0,20.3],VPD=446.129): Meshing compatible (coplanar) helical gears
//   $fn=54;
//   zrot($t*360/18)
//     color("lightblue")spur_gear(mod=5, teeth=18, pressure_angle=20, thickness=25, helical=-29, shaft_diam=15);
//   right(gear_dist(mod=5, teeth1=18, teeth2=18, helical=29))
//     zrot(360/18/2)
//       zrot(-$t*360/18)
//         spur_gear(mod=5, teeth=18, pressure_angle=20, thickness=25, helical=29, shaft_diam=15);
// Continues:
//   Helical gears can mesh in a second manner that is different from spur gears: they can rotate on skew, or crossed axes.  These are also
//   sometimes called "screw gears".  The general requirement for two non-profile-shifted helical gears to mesh is that the angle 
//   between the gears' axes must equal the sum of the helical angles of the two gears, thus for parallel axes, the helical
//   angles must sum to zero.  If helical gears are profile shifted, then in addition to adjusting the distance between the
//   gears, a small adjustment in the angle is needed, so profile shifted gears won't mesh exactly at the sum of their angles.
//   The calculation for gear spacing is different for skew axis gears than for parallel gears, so you do this using {{gear_dist_skew()}},
//   and if you use profile shifting, then you can compute the angle using {{gear_skew_angle()}}. 
// Figure(Anim,Med,NoAxes,Frames=8,VPT=[44.765,6.09492,-3.01199],VPR=[55.7,0,33.2],VPD=401.289): Two helical gears meshing with axes at a 45 degree angle
//   $fn=54;
//   dist = gear_dist_skew(mod=5, teeth1=18, teeth2=18, helical1=22.5,helical2=22.5);
//    axiscolor="darkgray";
//      down(10)color(axiscolor) cyl(d=15, l=145);
//       zrot($t*360/18)
//              color("lightblue")spur_gear(mod=5,teeth=18,pressure_angle=20,thickness=25,helical=22.5,shaft_diam=15);
//   right(dist)
//       xrot(45) {color(axiscolor)cyl(d=15,l=85);
//           zrot(360/18/2)
//               zrot(-$t*360/18)
//                   spur_gear(mod=5,teeth=18,pressure_angle=20,thickness=25,helical=22.5,shaft_diam=15);}
// Subsection: Herringbone Gears
//   The herringbone gear is made from two stacked helical gears with opposite angles.  This design addresses the problem
//   of axial forces that afflict helical gears by having one section that slopes to the
//   right and another that slopes to the left.  Herringbone gears also have the advantage of being self-aligning.
// Figure(3D,Med,NoAxes,VPT=[3.5641,-7.03148,4.86523],VPR=[62.7,0,29.2],VPD=263.285): A herringbone gear
//   spur_gear(mod=5, teeth=16, pressure_angle=20, thickness=35, helical=-20, herringbone=true, shaft_diam=15);
// Subsection: Ring Gears (Internal Gears)
//   A ring gear (or internal gear) is a gear where the teeth are on the inside of a circle.  Such gears must be mated
//   to a regular (external) gear, which rotates around the inside.
// Figure(2D,Med,NoAxes,VPT=[0.491171,1.07815,0.495977],VPR=[0,0,0],VPD=292.705): A interior or ring gear (yellow) with a mating spur gear (blue)
//   teeth1=18;
//   teeth2=30;
//   ps1=undef;
//   ps2=auto_profile_shift(teeth=teeth1);
//   mod=3;
//   d = gear_dist(mod=mod, teeth1=teeth1, teeth2=teeth2,profile_shift1=ps1, profile_shift2=ps2,helical=0, internal2=true);
//   ang = 0;
//     ring_gear2d(mod=mod, teeth=teeth2,profile_shift=ps2,helical=0,backing=4);
//     zrot(ang*360/teeth2)
//     color("lightblue")
//     fwd(d)
//        spur_gear2d(mod=mod, teeth=teeth1, profile_shift=ps1,gear_spin=-ang*360/teeth1,helical=0);
// Continues:
//    Ring gears are subject to all the usual mesh requirements: the teeth must be the same size, the pressure angles must
//    match and they must have opposite helical angles.  The {{gear_dist()}} function can give the center separation of
//    a ring gear and its mating spur gear.  Ring gears have additional complications that tend to arise when the number of
//    teeth is small or the teeth counts of the ring gear and spur gear are too close together.  The mating spur gear must
//    have few enough teeth so that the teeth don't interfere on the other side of the ring.  Very small spur gears can interfere
//    on the tips of the ring gear's teeth.  
// Figure(2D,Med,NoAxes,VPT=[-1.16111,0.0525612,0.495977],VPR=[0,0,0],VPD=213.382): The red regions show interference between the two gears: the 18 tooth spur gear does not fit inside the 20 tooth ring gear. 
//    teeth1=18;
//    teeth2=20;
//    ps1=undef;
//    ps2=auto_profile_shift(teeth=teeth1);
//    mod=3;
//    d = gear_dist(mod=mod, teeth1=teeth1, teeth2=teeth2,profile_shift1=ps1, profile_shift2=ps2,helical=0, internal2=true);
//    ang = 0;
//    color_overlaps(){
//      ring_gear2d(mod=mod, teeth=teeth2,profile_shift=ps2,helical=0,backing=4);
//      zrot(ang*360/teeth2)
//      fwd(d)
//         spur_gear2d(mod=mod, teeth=teeth1, profile_shift=ps1,gear_spin=-ang*360/teeth1,helical=0);
//    }
// Figure(2D,Big,NoAxes,VPT=[10.8821,-26.1226,-0.0685569],VPD=43.9335,VPR=[0,0,16.8]): Interference at teeth tips, shown in red, with a 5 tooth and 19 tooth gear.  
//    $fn=128;
//    teeth1=5;
//    teeth2=19;
//    ps1=0;
//    ps2=0;
//    mod=3;
//    d = gear_dist(mod=mod, teeth1=teeth1, teeth2=teeth2,profile_shift1=ps1, profile_shift2=ps2,helical=0, internal2=true);
//    ang = 1;
//    color_overlaps(){
//      ring_gear2d(mod=mod, teeth=teeth2,profile_shift=ps2,helical=0,backing=4);
//      zrot(ang*360/teeth2)
//      fwd(d)
//         spur_gear2d(mod=mod, teeth=teeth1, profile_shift=ps1,gear_spin=-ang*360/teeth1,helical=0);
//    }
// Continues:
//    The tooth tip interference can often be controlled using profile shifting of the ring gear, but another requirement is
//    that the profile shift of the ring gear must be at least as big as the profile shift of the mated spur gear.  In order
//    to ensure that this condition holds, you may need to use {{auto_profile_shift()}} to find the profile shift that is
//    automatically applied to the spur gear you want to use.
// Figure(2D,Med,VPT=[4.02885,-46.6334,1.23363],VPR=[0,0,6.3],VPD=75.2671,NoAxes): Ring gear without profile shifting doesn't have room for the fat profile shifted teeth of the 5-tooth spur gear, with overlaps shown in red.  
//    $fn=128;
//    teeth1=5;
//    teeth2=35;
//    ps1=undef;
//    ps2=0;
//    mod=3;
//    d=45-.7;
//    ang = .5;
//    color_overlaps(){
//      ring_gear2d(mod=mod, teeth=teeth2,profile_shift=ps2,helical=0,backing=4);
//      zrot(ang*360/teeth2)
//      fwd(d)
//         spur_gear2d(mod=mod, teeth=teeth1, profile_shift=ps1,gear_spin=-ang*360/teeth1,helical=0);
//    }
// Figure(2D,Med,VPT=[9.87969,-45.6706,0.60448],VPD=82.6686,VPR=[0,0,11],NoAxes): When the ring gear is profile shifted to match the spur gear, then the gears mesh without interference.  
//    $fn=128;
//    teeth1=5;
//    teeth2=35;
//    ps1=undef;
//    ps2=auto_profile_shift(teeth=teeth1);
//    mod=3;
//    d = gear_dist(mod=mod, teeth1=teeth1, teeth2=teeth2,profile_shift1=ps1, profile_shift2=ps2,helical=0, internal2=true);
//    ang = .5;
//    color_overlaps(){
//      ring_gear2d(mod=mod, teeth=teeth2,profile_shift=ps2,helical=0,backing=4);
//      zrot(ang*360/teeth2)
//      fwd(d)
//         spur_gear2d(mod=mod, teeth=teeth1, profile_shift=ps1,gear_spin=-ang*360/teeth1,helical=0);
//    }
// Figure(3D,Med,NoAxes,VPT=[2.48983,2.10149,0.658081],VPR=[70.4,0,123],VPD=237.091): A helical ring gear (yellow) mating with the compatible spur gear (blue)
//    $fn=128;
//    teeth1=18;
//    teeth2=30;
//    ps1=undef;
//    ps2=auto_profile_shift(teeth=teeth1);
//    mod=3;
//    d = gear_dist(mod=mod, teeth1=teeth1, teeth2=teeth2,profile_shift1=ps1, profile_shift2=ps2,helical=30, internal2=true);
//    ang = 0;
//      ring_gear(mod=mod, teeth=teeth2,profile_shift=ps2,backing=4,helical=30,thickness=15);
//      zrot(ang*360/teeth2)
//      color("lightblue")
//      fwd(d)
//         spur_gear(mod=mod, teeth=teeth1, profile_shift=ps1,gear_spin=-ang*360/teeth1,helical=-30,thickness=15);
// Subsection: Worm Drive
//   A worm drive is a gear system for connecting perpendicular offset shafts.  They offer higher load capacity compared to
//   crossed helical gears.  The assembly is driven by the "worm", which is a gear that resembles a screw.
//   Like a screw, it can have one or more starts.  These starts correspond to teeth on a helical gear;
//   in fact, the worm can be regarded as a type of helical gear at a very extreme angle, where the teeth wrap
//   around the gear.  The worm mates with the "worm gear" which is also called the "worm wheel".  The worm gear
//   superficially resembles a helical gear at a very slight angle, but it has a different tooth form.  
// Figure(3D,Med,NoAxes,VPT=[38.1941,-7.67869,7.95996],VPR=[56.4,0,25],VPD=361.364):  Worm drive assembly, with worm on the left and worm gear (worm wheel) on the right.  When the worm turns, its screwing action drives the worm gear.  
//   starts=2;
//   ps=0;
//   dist_ba=0;
//   gear_ba=0;
//     worm(
//          d=44, 
//          circ_pitch=3*PI,
//          starts=starts,orient=BACK,lead_in=6,gear_spin=90);
//   right(worm_dist(worm_diam=44,mod=3,teeth=30, worm_starts=starts,profile_shift=ps,backlash=dist_ba))
//    color("lightblue")
//       worm_gear(
//          circ_pitch=3*PI, 
//          teeth=30,
//          worm_diam=44,profile_shift=ps,
//          worm_starts=starts,backlash=gear_ba,gear_spin=90);
//   color("black"){
//      rot($vpr)left(45)back(25)text3d("worm",size=8);
//      rot($vpr)right(55)back(27)text3d("worm gear",size=8);  
//   }
// Continues:
//   A close look at the worm gear reveals that it differs significantly from a helical or spur gear.
//   This gear is an "enveloping" gear, which is designed to follow the curved profile of the worm,
//   resulting in much better contact between the teeth of the worm and the teeth of the worm gear.
//   The worm shown above is a cylindrical worm, which is the most common type.
//   It is possible to design the worm with an hourglass shape so it follows the curved shape of its mated gear, resulting
//   in an enveloping worm.  This configuration, where both gears envelope each other is called double enveloping
//   or "globoid".  This type of worm gear drive makes better contact between the gears 
//   but is less often used due to manufacturing complexity and consequent expense.  
// Figure(3D,Big,NoAxes,VPT=[0,0,0],VPR=[192,0,180],VPD=172.84): The cylindrical worm appears on the left in blue; it has straight sides.  The globoid (enveloping) worm appears on the right in green.  Its sides curve around its worm gear so that several teeth can mate with the worm gear, which requires a more complex tooth form.
//   tilt=20;
//   starts=1;
//   ps=0;
//   pa=27;
//   dist_ba=0;
//   gear_ba=0;
//   xdistribute(spacing=27){
//      zrot(180)yrot(-tilt)  
//      union(){
//       color("lightgreen")
//         xrot(90) 
//         zrot(-90)
//         globoid_worm(     teeth=60,$fn=128, l=50,
//             d=14, pressure_angle=pa,  mod=3/2,
//             starts=starts);
//        right(globoid_worm_dist(worm_diam=14,mod=3/2,teeth=60,worm_starts=starts))
//          zrot(360/30*.25)
//            globoid_worm_gear(
//             mod=3/2,pressure_angle=pa,
//             teeth=60,worm_length=50,
//             worm_diam=14,
//             worm_starts=starts,backlash=gear_ba);
//      }
//      yrot(-tilt)
//      union(){
//       color("lightblue")
//         xrot(90) 
//         zrot(-90)
//                                worm(l=50, $fn=128,
//             d=14, pressure_angle=20, left_handed=true,
//             mod=3/2,//circ_pitch=3*PI/2,
//             starts=starts);
//        right(worm_dist(worm_diam=14,mod=3/2,teeth=60, worm_starts=starts,profile_shift=ps,backlash=dist_ba,pressure_angle=pa))
//          zrot(360/30*.25)
//            worm_gear(
//             mod=3/2,pressure_angle=20,
//             teeth=60,crowning=0,left_handed=true,
//             worm_diam=14,profile_shift=ps,
//             worm_starts=starts,backlash=gear_ba);
//      }  
//   }
// Continues:
//   The worm and its worm gear must be designed together.  
//   As usual, a proper mesh requires that the pressure angles match
//   and the teeth on the mating gears are the same size. 
//   Additionally the worm gear must be constructed to match the
//   diameter of the worm and the number of starts on the worm.  The
//   number of starts on the worm changes the angle at of the teeth on
//   the worm, and hence requires a change to the angle of teeth on
//   the worm gear.
//   One worm revolution advances the worm gear by a tooth count equal to the worm's start count.
//   The reduction ratio is therefore `teeth/starts`: the worm gear rotates `starts/teeth` times the number of revolutions made by the worm.
//   .
//   For globoid pairs the worm gear design takes into account the length of the worm
//   in order to ensure that the teeth don't interfere anywhere along its length, and
//   the worm design obviously requires the diameter of the worm gear, which it computes from the tooth count.
//   You cannot use a globoid worm with a regular worm gear, even though the two worm gears look similar.  
//   .
//   To achieve proper mesh, as usual you must separate the gears by the correct distance.  
//   The {{worm_dist()}} and {{globoid_worm_dist()}} functions give the correct center spacing for the worm from its mating worm gear.  
//   .
//   Worm drives are often "self-locking", which means that torque transmission can occur only from the worm to the worm gear,
//   so they must be driven by the worm.  Self-locking results from the small lead angle of the worm threads, which produces
//   high frictional forces at contact.  A multi-start worm has a higher lead angle and as a result is less likely
//   to be self-locking, so a multi-start worm can be chosen to avoid self-locking.
//   Since self-locking is associated with friction, self-locking drives have lower efficiency,
//   usually less than 50%.  Worm drive efficiency can exceed 90% if self-locking is not required.  One consideration
//   with self-locking systems is that if the worm gear moves a large mass and the drive is suddenly shut off, the
//   worm gear is still trying to move due to inertia, which can create large loads that fracture the worm.
//   In such cases, the worm cannot be stopped abruptly but must be allowed to rotate a little further (called "over travel")
//   after switching off the drive.
//   .
//   Globoid worms have overhangs that may make them difficult to print.  The library supports asymmetric pressure
//   angle globoid worm drives, which can create a gear well suited to driving in one direction and with reduced overhang.
// Figure(3D,Big,NoAxes,VPR=[93.30,0.00,0.00],VPD=192.04,VPT=[0,0,0]): Asymmetric tooth globoid worms with their mating worm gears
//   ang=20;
//   tilt=20;
//   starts=1;
//   pa=[45,5];
//   xdistribute(spacing=27){
//      color_this("lightblue") worm($fn=128, l=50, d=14, pressure_angle=pa, mod=3/2, starts=starts)
//         attach_gear(160) worm_gear(teeth=60);
//      color_this("lightgreen") globoid_worm(teeth=60, $fn=128, l=50, d=14, pressure_angle=pa, mod=3/2, starts=starts)
//         attach_gear(20) globoid_worm_gear();
//   }
// Subsection: Bevel Gears
//   Bevel gearing is another way of dealing with intersecting gear shafts.  For bevel gears, the teeth centers lie on
//   the surface of an imaginary cone, which is the "pitch cone" of the bevel gear.  Two bevel gears can mesh when their pitch cone
//   apexes coincide and the cones touch along their length.  The teeth of bevel gears shrink as they get closer to the center of the gear.
//   Tooth dimensions and pitch diameter (the base of the pitch cone) are referenced to the outer end of the teeth.
//   The pitch radius, computed the same was as for other gears, gives the radius of the pitch cone's base.  
//   Bevel gears can be made with straight teeth, analogous to spur gears, and with the
//   same disadvantage of sudden full contact that is noisy.  Spiral teeth are analogous to helical
//   teeth on cylindrical gears: the teeth engage gradually and smoothly, transmitting motion more smoothly
//   and quietly.  Also like helical gears, they have the disadvantage of introducing axial forces, and
//   usually they can only operate in one rotation direction.  
//   A third type of tooth is the zerol tooth, which has curved teeth like the spiral teeth,
//   but with a zero angle.  These share advantages of straight teeth and spiral teeth: they are quiet like
//   straight teeth but they lack the axial thrust of spiral gears, and they can operate in both directions.
//   They are also reportedly stronger than either spiral or bevel gears.
// Figure(3D,Med,VPT=[-5.10228,-3.09311,3.06426],VPR=[67.6,0,131.9],VPD=237.091,NoAxes): Straight tooth bevel gear with 45° angled teeth.  To get a gear like this you must specify a spiral angle of zero and a cutter radius of zero.  This gear would mate with a copy of itself and would change direction of rotation without changing the rotation rate. 
//   bevel_gear(mod=3,teeth=35,mate_teeth=35,face_width=20,spiral=0,cutter_radius=0);
// Figure(3D,Med,VPT=[-5.10228,-3.09311,3.06426],VPR=[67.6,0,131.9],VPD=237.091,NoAxes): Straight tooth bevel gear with 45° angled teeth.  A gear like this has a positive spiral angle, which determines how sloped the teeth are and a positive cutter radius, which determines how curved the teeth are.  
//   bevel_gear(mod=3,teeth=35,mate_teeth=35,face_width=20,slices=12);
// Figure(3D,Med,VPT=[-5.10228,-3.09311,3.06426],VPR=[67.6,0,131.9],VPD=237.091,NoAxes): Zerol tooth bevel gear with 45° angled teeth.  A gear like this has a spiral angle of zero, but a positive cutter radius, which determines how curved the teeth are.  
//   bevel_gear(mod=3,teeth=35,mate_teeth=35,face_width=20,spiral=0,slices=12);
// Continues:
//   Bevel gears have demanding requirements for successful mating of two gears.  Of course the tooth size
//   and pressure angle must match.  But beyond that, their pitch cones have to meet at their points.
//   This means that if you specify the tooth counts
//   of two gears and the desired shaft angle, then that information completely determines the pitch cones, and hence
//   the geometry of the gear.  You cannot simply mate two arbitary gears that have the same tooth size
//   and pressure angle like you can with helical gears: the gears must be designed in pairs to work together.
//   .
//   It is most common to design bevel gears so operate with their shafts at 90° angles, but
//   this is not required, and you can design pairs of bevel gears for any desired shaft angle.
//   Note, however, that some shaft angles may result in extreme bevel gear configurations.  
// Figure(3D,Med,NoAxes,VPT=[-1.42254,-1.98925,13.5702],VPR=[76,0,145],VPD=263.435): Two zerol bevel gears mated with shafts at 90°.  
//   bevel_gear(mod=3,teeth=35,face_width=undef,spiral=0,mate_teeth=15,backing=3);
//   cyl(h=28,d=3,$fn=16,anchor=BOT);
//   color("lightblue")left(pitch_radius(mod=3,teeth=35))up(pitch_radius(mod=3,teeth=15))
//   yrot(90){zrot(360/15/2)bevel_gear(mod=3,teeth=15,face_width=undef,spiral=0,right_handed=true,mate_teeth=35);
//             cyl(h=57,d=3,$fn=16,anchor=BOT);}
// Figure(3D,Med,NoAxes,VPT=[2.01253,-0.673328,8.98056],VPD=263.435,VPR=[79.5,0,68.6]): Two zerol bevel gears mated with shafts at a 115.38 deg angle.  This is a planar bevel gear.  The axes intersect on the pitch base of the yellow gear.  If the blue gear is tipped slightly more its shaft will intersect the shaft of the yellow gear underneath that gear's pitch base, indicating an impossible angle for a normal bevel gear at this pair of teeth counts.
//   ang=acos(-15/35);
//   bevel_gear(mod=3,teeth=35,mate_teeth=15,shaft_angle=ang,spiral=0,face_width=undef,backing=5,anchor="apex")   
//     cyl(h=25,d=3,$fn=16,anchor=BOT);
//   color("lightblue")
//   xrot(ang)
//   bevel_gear(mod=3,teeth=15,mate_teeth=35,shaft_angle=ang,spiral=0,face_width=undef,right_handed=true,anchor="apex")
//     cyl(h=70,d=3,$fn=16,anchor=BOT);
// Continues:
//   In the above figure you can see a flat bevel gear.  Such a bevel gear is called a planar bevel gear or
//   sometimes also a crown gear.  The latter term may be confusing because it also refers to a similar looking
//   but very different type of gear that is described below.  A planar bevel gear can only mate with another
//   compatible bevel gear.  It has a degenerate cone with its apex on the gear itself, so the mating pinion gear cannot
//   mate at a 90° angle because if it did, its cone could not meet the center of the planar bevel gear.
//   If you request a larger shaft angle, the teeth of the bevel gear will tilt inward, producing an internal bevel gear.
//   Gears with this design are rarely used.  The mate of an interior gear is always an exterior gear.  
// Figure(Med,VPT=[-1.07698,0.67915,-2.25898],VPD=263.435,VPR=[69.7,0,49.3],NoAxes): Internal bevel gear (yellow) mated to an external bevel gear (blue) to achieve a 135° shaft angle.  
//   ang=135;
//   bevel_gear(mod=3,teeth=35,mate_teeth=15,shaft_angle=ang,spiral=0,cone_backing=false);
//      down(15)cyl(h=40,d=3,$fn=16,anchor=BOT);
//   color("lightblue")
//     back(pitch_radius(mod=3,teeth=35)+pitch_radius(mod=3,teeth=15))
//     xrot(ang,cp=[0,-pitch_radius(mod=3,teeth=15),0]){
//         bevel_gear(mod=3,teeth=15,mate_teeth=35,shaft_angle=ang,right_handed=true,spiral=0);
//               cyl(h=40,d=3,$fn=16,anchor=BOT);
//     }
// Subsection: Crown Gears (Face Gears)
//   Crown gears, sometimes called Face Crown Gears or just Face Gears, are gears with teeth pointing straight up so
//   the gear resembles a crown.  This type of gear is not the same as a bevel gear with vertical teeth, which would mate
//   to another bevel gear.  A crown gear mates to a spur gear at a ninety degree angle.  A feature of the crown gear assembly
//   is that the spur gear can shift along its axis without affecting the mesh.  
// Figure(Med,NoAxes,VPT=[-2.19006,-1.67419,-4.49379],VPR=[67.6,0,131.9],VPD=113.4): A Crown or Face gear with its mating spur gear in blue.  
//   crown_gear(mod=1, teeth=32, mate_teeth=9, backing=3, face_width=7);
//   color("lightblue")
//   back(pitch_radius(mod=1,teeth=32)+7/2)
//     up(gear_dist(mod=1,teeth1=0,teeth2=9))spur_gear(mod=1, teeth=9,orient=BACK,thickness=7,gear_spin=360/9/2);
// Continues:
//   A crown gear is constructed to mate with a non-helical spur gear with a specified number of teeth.  
//   You specify the pressure angle of the mating spur gear, but the teeth of a crown gear have pressure angle that varies
//   along the width of the tooth.  The vertical separation of the spur gear from the crown gear is given
//   by {{gear_dist()}} where you treat the crown gear as a rack.  The inner radius of the teeth on the
//   crown gear is the pitch radius determined by the gear's tooth size and number of teeth.  The face width
//   of a crown gear affects tooth height: toward the outer edge, min_tip may require shorter teeth.
//   A very wide face may add little useful contact area once the outer teeth have been shortened.
// Subsection: Worm Face Drive
//   A worm face drive combines a cylindrical worm with a worm face gear that looks similar to the crown face gear, except it has spiral teeth.
//   It meshes with a worm whose shaft is parallel to the face and offset to one side of the face gear axis.
//   As with a standard worm drive, one worm revolution advances the mated gear by one tooth per worm start,
//   so the reduction ratio is the face gear's tooth count divided by the worm start count.
//   Cylindrical worm face drives are often referred to by the trade name Helicon.  The Spiroid is a related
//   trade named gear form where a tapered worm engages a beveled gear.  [Comparison](https://www.spiroidgearing.com/products/spiroid/spiroid-and-helicon-comparison/).
// Figure(3D,Med,NoAxes): A cylindrical worm meshes with vertical spiral teeth on the face of an offset wheel.
//   worm_face_gear(mod=2, teeth=40, worm_diam=20, shaft_offset=35,
//                  face_width=8, backing=3, backlash=.15)
//       attach_gear(90) recolor("lightblue") worm(l=55);
// Continues:
//   The worm face drive can provide a more compact package than a regular worm drive.  Several teeth
//   can participate in the engagement and like worm drive, it can be self-locking or can permit back drive,
//   depending on the design parameters.  
//   Like other worm drives, the contact involves substantial sliding, so friction, lubrication, material
//   choice and wear matter. 
//   .
//   The shaft offset is the distance between the axis of the worm and the axis of the worm face gear.
//   If the tooth count and mating worm are fixed then the shaft offset and the worm face gear diameter
//   together determine the angle of the teeth.  If you choose only one of these values and let the library
//   select the other you will get an optimized tooth form.  Typically 
//   The face gear diameter will be larger when the shaft offset is smaller, as this requires teeth that are closer to the tangent direction on the gear face.  
// Figure(3D,Med,NoAxes,VPR=[0.00,0.00,0.00],VPD=755.52,VPT=[-22.66,0.81,-15.03]): These worm drives differ only in their shaft offset parameter:
//   xdistribute(spacing=205){
//      worm_face_gear(mod=2, teeth=40, worm_diam=20, shaft_offset=10,
//                     backing=3, backlash=.15,face_width=18)
//          attach_gear(90) recolor("lightblue") worm(l=55);
//      worm_face_gear(mod=2, teeth=40, worm_diam=20, shaft_offset=34,
//                     backing=3, backlash=.15,face_width=18)
//          attach_gear(90) recolor("lightblue") worm(l=68);
//   }
// Continues:
//   You can slide the worm along its axis without changing its engagement until you run out of worm length.
//   Its height above the worm face gear is provided by {{worm_face_dist()}}.  The library supports asymmetric pressure
//   angles. Helicon gears commonly use a small angle like 10° on the drive side and a large
//   angle like 35° on the coast side.
// Section: Backlash (Fitting Real Gears Together)
//   You may have noticed that the example gears shown fit together perfectly, making contact on both sides of
//   the teeth.  Real gears need space between the teeth to prevent the gears from jamming, to provide space
//   for lubricant, and to provide allowance for fabrication error.  This space is called backlash.  Excessive backlash
//   is undesirable, especially if the drive reverses frequently.
//   .
//   Backlash can be introduced in two ways.  One is to make the teeth narrower, so the gaps between the teeth are
//   larger than the teeth.  Alternatively, you can move the gears farther apart than their ideal spacing.
//   Backlash can be measured in several different ways.  The gear modules in this library accept a backlash
//   parameter which specifies backlash as a circular distance at the pitch circle.  The modules narrow
//   the teeth by the amount specified, which means the spaces between the teeth grow larger.  Of course, if you apply
//   backlash to both gears then the total backlash in the system is the combined amount from both gears.
//   Usually it is best to apply backlash symmetrically to both gears, but if one gear is very small it may
//   be better to place the backlash entirely on the larger gear to avoid weakening the teeth of the small gear.  
// Figure(2D,Big,VPT=[4.5244,64.112,0.0383045],VPR=[0,0,0],VPD=48.517,NoAxes): Backlash narrows the teeth by the specified length along the pitch circle.  Below the ideal gear appears in the lighter color and the darker color shows the same gear with a very large backlash, which appears with half of the backlash on either side of the tooth.  
//   teeth1=20;
//   mod=5;
//   r1 = pitch_radius(mod=mod,teeth=teeth1,helical=40);
//   bang=4/(2*PI*r1) * 360 ;
//   zrot(-180/teeth1*.5){
//   color("white")
//   dashed_stroke(arc(r=r1, n=30, angle=[80,110]), width=.05);
//     spur_gear2d(mod=mod, teeth=teeth1,backlash=0+.5*0,profile_shift="auto",gear_spin=180/teeth1*.5,helical=40);
//   %spur_gear2d(mod=mod, teeth=teeth1,backlash=4+.5*0,profile_shift="auto",gear_spin=180/teeth1*.5,helical=40);
//   color("black")stroke(arc(n=32,r=r1,angle=[90+bang/2,90]),width=.1,endcaps="arrow2");
//   }    
//   color("black")back(r1+.25)right(5.5)text("backlash/2",size=1);
// Figure(2D,Med,VPT=[0.532987,50.0891,0.0383045],VPR=[0,0,0],VPD=53.9078): Here two gears appear together with a more reasonable backlash applied to both gears. Again the lighter color shows the ideal gears and the darker shade shows the gear with backlash.  In this example, backlash is present on both of the meshing gears, so the total backlash of the system is the combined backlash from both gears.
//   teeth1=20;teeth2=33;
//   mod=5;
//   ha=0;
//   r1 = pitch_radius(mod=mod,teeth=teeth1,helical=ha);
//   r2=pitch_radius(mod=mod,teeth=teeth2,helical=ha);
//   bang=4/(2*PI*r1) * 360 ;
//   
//   back(r1+pitch_radius(mod=mod,teeth=teeth2,helical=ha)){
//      spur_gear2d(mod=mod, teeth=teeth2,backlash=.5*0,helical=ha,gear_spin=-180/teeth2/2);
//      %spur_gear2d(mod=mod, teeth=teeth2,backlash=1,helical=ha,gear_spin=-180/teeth2/2);
//      }
//   {
//     spur_gear2d(mod=mod, teeth=teeth1,backlash=0+.5*0,profile_shift=0,gear_spin=180/teeth1*.5,helical=ha);
//   %spur_gear2d(mod=mod, teeth=teeth1,backlash=1+.5*0,profile_shift=0,gear_spin=180/teeth1*.5,helical=ha);
//   *color("white"){
//     dashed_stroke(arc(r=r1, n=30, angle=[80,110]), width=.05);
//     back(r1+r2)
//        dashed_stroke(arc(r=r2, n=30, angle=[-80,-110]), width=.05);
//   }
//   //color("black")stroke(arc(n=32,r=r1,angle=[90+bang/2,90]),width=.1,endcaps="arrow2");
//   }
// Figure(2D,Med,VPT=[0.532987,50.0891,0.0383045],VPR=[0,0,0],VPD=53.9078): Here the same gears as in the previous figure appear with backlash applied using the `backlash` parameter to {{gear_dist()}} to shift them apart.  The original ideal gears are in the lighter shade and the darker colored gears have been separated to create the backlash.  
//   teeth1=20;teeth2=33;
//   mod=5;
//   ha=0;
//   r1 = pitch_radius(mod=mod,teeth=teeth1,helical=ha);
//   r2 = pitch_radius(mod=mod,teeth=teeth2,helical=ha);
//   bang=4/(2*PI*r1) * 360 ;
//   shift = 1 * cos(ha)/2/tan(20);
//   back(r1+pitch_radius(mod=mod,teeth=teeth2,helical=ha)){
//      zrot(-180/teeth2/2){
//      %back(shift)spur_gear2d(mod=mod, teeth=teeth2,backlash=0,helical=ha);
//      spur_gear2d(mod=mod, teeth=teeth2,backlash=0,helical=ha);
//      }
//      }
//   zrot(180/teeth1*.5){
//     %fwd(shift)spur_gear2d(mod=mod, teeth=teeth1,backlash=0+.5*0,profile_shift=0,helical=ha);     
//     spur_gear2d(mod=mod, teeth=teeth1,backlash=0,profile_shift=0,helical=ha);
//   }  
// Section: Gears
// Function&Module: spur_gear()
// Synopsis: Creates a spur gear, helical gear, or internal ring gear.
// SynTags: Geom, VNF
// Topics: Gears, Parts
// See Also: rack(), spur_gear(), spur_gear2d(), bevel_gear(), attach_gear()
// Usage: As a Function
//   vnf = spur_gear(mod=|circ_pitch=|diam_pitch=, teeth, [thickness], [helical=], [herringbone=], [pressure_angle=], [profile_shift=], [shorten=], [backlash=], [shaft_diam=], [hide=], [gear_spin=], [clearance=], [slices=], [internal=], [$gear_steps=], [atype=], [anchor=], [spin=], [orient=], [interior=]);
// Usage: As a Module
//   spur_gear(mod=|circ_pitch=|diam_pitch=, teeth, [thickness], [helical=], [herringbone=], [pressure_angle=], [profile_shift=], [shorten=], [backlash=], [shaft_diam=], [hide=], [gear_spin=], [clearance=], [slices=], [internal=], [$gear_steps=], [atype=], [anchor=], [spin=], [orient=], [interior=]) [ATTACHMENTS];
// Description:
//   Creates a involute spur gear, helical gear, herringbone gear, or a mask for an internal ring gear.
//   For more information about gears, see [A Quick Introduction to Gears](gears.scad#section-quick-introduction-to-gears).
//   Specify tooth size using `mod`, `circ_pitch`, or `diam_pitch`, or inherit it from a parent gear. 
//   Spur gears have straight teeth and
//   mesh together on parallel shafts without creating any axial thrust.  The teeth engage suddenly across their
//   entire width, creating stress and noise.  Helical gears have angled teeth and engage more gradually, so they
//   run more smoothly and quietly, however they do produce thrust along the gear axis.  This can be
//   circumvented using herringbone or double helical gears, which have no axial thrust and also self-align.
//   Helical gears can mesh along shafts that are not parallel, where the angle between the shafts is
//   the sum of the helical angles of the two gears.
//   .
//   The module creates the gear in the XY plane, centered on the origin, with one tooth centered on the positive Y axis.
//   In order for two gears to mesh they must have the same tooth size and `pressure_angle`, and
//   generally the helical angles should be of opposite sign.  
//   The pressure angle inherits from the parent when available; otherwise it defaults to 20°. Another common value is 14.5°.
//   Ideally the teeth count of two meshing gears will be relatively prime because this ensures that
//   every tooth on one gear will meet every tooth on the other, creating even wear.
//   .
//   The "pitch circle" of the gear is a reference circle where the circular pitch is defined that
//   is used to construct the gear.  It runs approximately through the centers of the teeth.  
//   Two basic gears will mesh when their pitch circles are tangent.  Anchoring for these gears is
//   done on the pitch circle by default, so basic gears can be meshed using anchoring.
//   However, when a gear has a small number of teeth, the basic gear form will result in undercutting,
//   which weakens the teeth.  To avoid this, profile shifting is automatically applied and in this
//   case, the distance between the gears is a complicated calculation and must be determined using {{gear_dist()}}.  
//   If you wish to override this correction, you can use `profile_shift=0`, or set it to a specific
//   value like 0.5.  Another complication with profile shifted gears is that the tips may be too long,
//   which can eat into the clearance space.  To address this problem you can use the `shorten` parameter,
//   which you can compute using {{gear_shorten()}}.
//   .
//   Helical gears can mesh with skew or crossed axes, a configuration sometimes called "screw gears".  
//   Without profile shifting, that angle is the  sum of the helical angles.
//   With profile shifting it is slightly different and is given by {{gear_skew_angle()}}.
//   These gears still mesh on the pitch circle when they are not profile shifted, but the correction to
//   gear separation for a proper mesh of profile shifted gears is different for skew gears and is
//   computed using {{gear_dist_skew()}}. 
//   .
//   To create space for gears to mesh in practice you will need to set a positive value for backlash, or
//   use the `backlash` argument to {{gear_dist()}}.  
//   .
//   You can position gears directly using {{gear_dist()}}, but it may be easier to use
//   {{attach_gear()}}, which positions the gears and aligns the teeth automatically.
//   When using {{attach_gear()}} for parallel axis gears only TOP, BOTTOM and CENTER anchors are permitted and they
//   align the corresponding gear faces or midpoints.  Skew pairs and helical herringbone gears only accept the CENTER anchor.
// Arguments:
//   teeth = Total number of teeth around the entire perimeter. Inherits mate_teeth from a crown parent.
//   thickness = Axial thickness. Default: inherited from the parent gear if available, 10 otherwise.
//   ---
//   mod = The module of the gear (pitch diameter / teeth)
//   diam_pitch = The diametral pitch, or number of teeth per inch of pitch diameter.  The diametral pitch is a completely different thing than the pitch diameter.
//   circ_pitch = Normal circular pitch.
//   helical = Teeth spiral around the gear at this angle, positive for left handed, negative for right handed. Inherits to mate with parent when omitted.  Default: 0
//   herringbone = If true, and helical is set, creates a herringbone gear.  Default: inherited from the parent gear if available, false otherwise.
//   pressure_angle = Normal pressure angle in degrees. Inherits from the parent when omitted. Default: 20.
//   profile_shift = Profile shift factor x. Inherits mate_profile_shift from a crown parent. Default: "auto"
//   shorten = Shorten gear tips by the module times this value.  Needed for large profile shifted gears.  Default: 0
//   backlash = Gap between two meshing teeth, in the direction along the circumference of the pitch circle.  Default: $backlash
//   shaft_diam = Diameter of the central hole. Default: 0 (no hole).
//   hide = Number of teeth to omit for a partial gear. Default: 0.
//   gear_spin = Rotates the gear around its center by the given number of degrees without affecting any children. Use {{gear_spin()}} to drive the gear and its children.  Default: 0
//   clearance = Clearance gap at the bottom of the inter-tooth valleys. Inherits mate_clearance from a crown parent. Default: mod/4 otherwise.
//   slices = Number of axial extrusion intervals. Calculated from twist and curve resolution when omitted or undef.
//   internal = If true, create an internal-tooth mask. Default: false.
//   $gear_steps = Number of points to sample gear profile.  Default: 16
//   atype = Set to "root", "tip" or "pitch" to determine anchoring circle.  Default: "pitch"
//   anchor = For a child of {{attach_gear()}} specify TOP, BOT or CENTER to align gear to parent.  Otherwise translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: `CENTER`
//   spin = Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
//   orient = Vector to rotate top toward, after spin.  See [orient](attachments.scad#subsection-orient).  Default: `UP`
//   interior = Deprecated alias for internal.
// Side Effects:
//   See {{attach_gear()}} for reference frames, units, and inheritance details.
//   If internal is true then the default tag is "remove"
//   Sets internal variables for gear inheritance.
//   `$gear_rotation` is set to the total gear rotation resulting from {{gear_spin()}} or {{gear_travel()}} applied to the gear chain root.
//   `$gear_angle_offset` is set to the angular tooth-alignment offset in degrees, including meshing alignment and local `gear_spin`.
//   `$gear_ratio` is set to signed angular gain: (output degrees)/(input degrees) for rotational input, or (output degrees)/(input travel) for travel input in model units.
//   `$gear_input` is set to "rotation" (degrees), "travel" (model units), or undef for an undriven chain.
//   `$gear_contact_dir` is set to the nominal engagement direction with the parent in the current child frame.
//   `$gear_contact_angle` is set to the corresponding engagement angle in degrees in the current child frame.
//   `$gear_chain_locs` is set to a list of gear center coordinates (pitch-line origins for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_chain_axes` is set to a list of shaft-axis unit vectors (`undef` for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_travel` is set to zero.
//   `$gear_travel_offset` is set to zero.
//   `$gear_travel_ratio` is set to zero.
// Anchor Types:
//   root = anchor on the root circle
//   pitch = anchor on the pitch circle (default)
//   tip = anchor on the tip circle
// Example: Spur Gear
//   spur_gear(circ_pitch=5, teeth=20, thickness=8, shaft_diam=5);
// Example: Metric Gear
//   spur_gear(mod=2, teeth=20, thickness=8, shaft_diam=5);
// Example: Helical Gear
//   spur_gear(
//       circ_pitch=5, teeth=20, thickness=10,
//       shaft_diam=5, helical=-30, slices=12,
//       $fa=1, $fs=1
//   );
// Example: Herringbone Gear
//   spur_gear(
//       circ_pitch=5, teeth=20, thickness=10, shaft_diam=5,
//       helical=30, herringbone=true, slices=5
//   );
// Example(Med,VPT=[-0.0213774,2.42972,-0.2709],VPR=[36.1,0,20.1],VPD=74.3596): Effects of Profile Shifting.
//   circ_pitch=5; teeth=7; thick=10; shaft=5; strokewidth=0.2;
//   pr = pitch_radius(circ_pitch=circ_pitch, teeth=teeth);
//   left(10) {
//       profile_shift = 0;
//       d = gear_dist(circ_pitch=circ_pitch,teeth1=teeth,teeth2=0,profile_shift1=profile_shift);
//       back(d) spur_gear(circ_pitch=circ_pitch, teeth=teeth, thickness=thick, shaft_diam=shaft, profile_shift=profile_shift);
//       rack(circ_pitch=circ_pitch, teeth=3, thickness=thick, orient=BACK);
//       color("black") up(thick/2) linear_extrude(height=0.1) {
//           back(d) dashed_stroke(circle(r=pr), width=strokewidth, closed=true);
//           dashed_stroke([[-7.5,0],[7.5,0]], width=strokewidth);
//       }
//   }
//   right(10) {
//       profile_shift = 0.59;
//       d = gear_dist(circ_pitch=circ_pitch,teeth1=teeth,teeth2=0,profile_shift1=profile_shift);
//       back(d) spur_gear(circ_pitch=circ_pitch, teeth=teeth, thickness=thick, shaft_diam=shaft, profile_shift=profile_shift);
//       rack(circ_pitch=circ_pitch, teeth=3, thickness=thick, orient=BACK);
//       color("black") up(thick/2) linear_extrude(height=0.1) {
//           back(d)
//               dashed_stroke(circle(r=pr), width=strokewidth, closed=true);
//           dashed_stroke([[-7.5,0],[7.5,0]], width=strokewidth);
//       }
//   }
// Example(Anim,Med,NoAxes,Frames=8,VPT=[0,30,0],VPR=[0,0,0],VPD=300): Assembly of Gears
//   motion = (1-cos(360*$t))/2;  // Move one tooth pitch out and back.
//   $fn=12;
//   n1 = 11; //red gear number of teeth
//   n2 = 20; //green gear
//   n3 = 6;  //blue gear
//   n4 = 16; //orange gear
//   n5 = 9;  //gray rack
//   circ_pitch = 9; //all meshing gears need the same `circ_pitch` (and the same `pressure_angle`)
//   thickness    = 6;
//   hole         = 3;
//   rack_base    = 12;
//   d12 = gear_dist(circ_pitch=circ_pitch,teeth1=n1,teeth2=n2);
//   d13 = gear_dist(circ_pitch=circ_pitch,teeth1=n1,teeth2=n3);
//   d14 = gear_dist(circ_pitch=circ_pitch,teeth1=n1,teeth2=n4);
//   d1r = gear_dist(circ_pitch=circ_pitch,teeth1=n1,teeth2=0);
//   a1 =  motion * 360 / n1;
//   a2 = -motion * 360 / n2 + 180/n2;
//   a3 = -motion * 360 / n3 - 3*90/n3;
//   a4 = -motion * 360 / n4 - 3.5*180/n4;
//   color("#f77")              zrot(a1) spur_gear(circ_pitch=circ_pitch,teeth=n1,thickness=thickness,shaft_diam=hole);
//   color("#7f7") back(d12)  zrot(a2) spur_gear(circ_pitch=circ_pitch,teeth=n2,thickness=thickness,shaft_diam=hole);
//   color("#77f") right(d13) zrot(a3) spur_gear(circ_pitch=circ_pitch,teeth=n3,thickness=thickness,shaft_diam=hole);
//   color("#fc7") left(d14)  zrot(a4) spur_gear(circ_pitch=circ_pitch,teeth=n4,thickness=thickness,shaft_diam=hole,hide=n4-3);
//   color("#ccc") fwd(d1r) right(circ_pitch*motion)
//       rack(circ_pitch=circ_pitch,teeth=n5,thickness=thickness,width=rack_base,anchor=CENTER,orient=BACK);
// Example(NoAxes,VPT=[1.13489,-4.48517,1.04995],VPR=[55,0,25],VPD=139.921): Helical gears meshing with non-parallel shafts
//   ang1 = 30;
//   ang2 = 10;
//   circ_pitch = 5;
//   n = 20;
//   dist = gear_dist_skew(
//      circ_pitch=circ_pitch,
//      teeth1=n, teeth2=n,
//      helical1=ang1, helical2=ang2);
//   left(dist/2) spur_gear(
//          circ_pitch=circ_pitch, teeth=n, thickness=10,
//          shaft_diam=5, helical=ang1, slices=12,
//          gear_spin=-90
//      );
//   right(dist/2)
//   xrot(ang1+ang2)
//   spur_gear(
//          circ_pitch=circ_pitch, teeth=n, thickness=10,
//          shaft_diam=5, helical=ang2, slices=12,
//          gear_spin=90-180/n
//      );
// Example(Big,NoAxes,VPT=[0,0,0],VPR=[55,0,25],VPD=220): Planetary Gear Assembly. Animated planetary gearing examples appear under {{planetary_gears()}}.
//   carrier_angle=20;
//   $fn=128;
//   rteeth=56; pteeth=16; cteeth=24;
//   circ_pitch=5; thick=10; pa=20;
//   gd = gear_dist(circ_pitch=circ_pitch, teeth1=cteeth, teeth2=pteeth);
//   ring_gear(
//       circ_pitch=circ_pitch,
//       teeth=rteeth,
//       thickness=thick,
//       pressure_angle=pa);
//   for (a=[0:3]) {
//       zrot(carrier_angle+a*90) back(gd) {
//           color("green")
//           spur_gear(
//               circ_pitch=circ_pitch,
//               teeth=pteeth,
//               thickness=thick,
//               shaft_diam=5,
//               pressure_angle=pa,
//               spin=-carrier_angle*rteeth/pteeth);
//       }
//   }
//   color("orange")
//   zrot(carrier_angle*rteeth/cteeth+carrier_angle+180/cteeth)
//   spur_gear(
//       circ_pitch=circ_pitch,
//       teeth=cteeth,
//       thickness=thick,
//       shaft_diam=5,
//       pressure_angle=pa);
function spur_gear(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _p2="__gear_legacy_omitted__",
    _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    teeth, thickness, _named, mod, circ_pitch, diam_pitch, helical, herringbone, pressure_angle,
    profile_shift, shorten, backlash, shaft_diam, hide, gear_spin, clearance, slices, internal, atype,
    anchor, spin, orient, interior
) =
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "spur_gear()", [_p0,_p1,_p2], _extra,
        ["circ_pitch", "teeth", "thickness"], ["teeth", "thickness"],
        [teeth,thickness], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], teeth=_gear_args[1], thickness=_gear_args[2])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 2 are accepted)")
    let(
        teeth=_crown_spur_value(teeth,1), clearance=_crown_spur_value(clearance,3),
        shaft_diam=is_undef(shaft_diam)?0:shaft_diam, hide=is_undef(hide)?0:hide,
        backlash=_gear_backlash(backlash),
        profile_shift=_crown_spur_value(profile_shift,2,"auto"),
        herringbone=default(herringbone,default($parent_gear_herringbone,false)), shorten=is_undef(shorten)?0:shorten,
        atype=is_undef(atype)?"pitch":atype, gear_spin=is_undef(gear_spin)?0:gear_spin,
        anchor=is_undef(anchor)?CENTER:anchor, spin=is_undef(spin)?0:spin,
        orient=is_undef(orient)?UP:orient
    )
    let(  
        dummy = !is_undef(interior) ? echo("In spur_gear(), the argument 'interior=' has been deprecated, and may be removed in the future.  Please use 'internal=' instead."):0,
        internal = first_defined([internal,interior,false]),
        circ_pitch = _inherit_gear_pitch(fname="spur_gear()", circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod),
        PA = _inherit_gear_pa(pressure_angle=pressure_angle),
        helical = _inherit_gear_helical(helical=helical, invert=true),
        thickness = _inherit_gear_thickness(thickness=thickness)
    )
    assert(is_integer(teeth) && teeth>=4, str("\nteeth must be an integer at least 4; got ",teeth))
    assert(is_finite(thickness) && thickness>0, "\nthickness must be greater than zero and finite")
    assert(is_finite(shaft_diam) && shaft_diam>=0, "\nshaft_diam must be nonnegative and finite")
    assert(is_integer(hide) && hide>=0 && hide<teeth, str("\nhide must be an integer from 0 to ",teeth-1,"; got ",hide))
    assert(is_finite(PA) && PA>=0 && PA<90, str("\npressure_angle must be finite and in [0,90) degrees; got ",PA))
    assert(clearance==undef || (is_finite(clearance) && clearance>=0), "\nclearance must be nonnegative and finite")
    assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
    assert(is_finite(helical) && abs(helical)<90, str("\nhelical must be finite and strictly between -90 and 90 degrees; got ",helical))
    assert(is_bool(herringbone), "\nherringbone must be boolean")
    assert(slices==undef || (is_integer(slices) && slices>0), "\nslices must be a positive integer or undef for automatic sampling")
    assert(is_finite(gear_spin), "\ngear_spin must be finite")
    let(
        profile_shift = auto_profile_shift(teeth=teeth,pressure_angle=PA,helical=helical,profile_shift=profile_shift),
        pr = pitch_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical),
        or = outer_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical, profile_shift=profile_shift, internal=internal,shorten=shorten),
        rr = root_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical,
                         clearance=clearance, profile_shift=profile_shift, internal=internal,
                         pressure_angle=PA, backlash=backlash),
        anchor_rad = atype=="pitch" ? pr
                   : atype=="tip" ? or
                   : atype=="root" ? rr
                   : assert(false,"\natype must be one of \"root\", \"tip\" or \"pitch\""),
        circum = 2 * PI * pr,
        twist = 360*thickness*tan(helical)/circum,
        slices = default(slices, ceil(abs(twist)/360*segs(pr)+1)),
        rgn = spur_gear2d(
                circ_pitch = circ_pitch,
                teeth = teeth,
                pressure_angle = PA,
                hide = hide,
                helical = helical,
                clearance = clearance,
                backlash = backlash,
                internal = internal,
                shorten = shorten,
                profile_shift = profile_shift,
                shaft_diam = shaft_diam
            ),
        rvnf = herringbone
          ? let(
                wall_vnf = linear_sweep(rgn, height=thickness/2, twist=twist/2, slices=ceil(slices/2), center=false, caps=false),
                cap_vnf = vnf_from_region(rgn, transform=up(thickness/2)*zrot(twist/2))
            )
            vnf_join([
                wall_vnf, zflip(p=wall_vnf),
                cap_vnf,  zflip(p=cap_vnf),
            ])
          : zrot(twist/2, p=linear_sweep(rgn, height=thickness, twist=twist, slices=slices, center=true)),
        vnf = zrot(gear_spin, p=rvnf)
    ) reorient(anchor,spin,orient, h=thickness, r=anchor_rad, p=vnf);
module spur_gear(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _p2="__gear_legacy_omitted__",
    _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    teeth, thickness, _named, mod, circ_pitch, diam_pitch, helical, herringbone, pressure_angle,
    profile_shift, shorten, backlash, shaft_diam, hide, gear_spin, clearance, slices, internal, atype,
    anchor, spin, orient, interior
)
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "spur_gear()", [_p0,_p1,_p2], _extra,
        ["circ_pitch", "teeth", "thickness"], ["teeth", "thickness"],
        [teeth,thickness], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], teeth=_gear_args[1], thickness=_gear_args[2])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 2 are accepted)")
 
    let(
        teeth=_crown_spur_value(teeth,1), clearance=_crown_spur_value(clearance,3),
        shaft_diam=is_undef(shaft_diam)?0:shaft_diam, hide=is_undef(hide)?0:hide,
        backlash=_gear_backlash(backlash),
        profile_shift=_crown_spur_value(profile_shift,2,"auto"),
        _profile_auto=is_undef(profile_shift)||profile_shift=="auto",
        herringbone=default(herringbone,default($parent_gear_herringbone,false)), shorten=is_undef(shorten)?0:shorten,
        atype=is_undef(atype)?"pitch":atype, gear_spin=is_undef(gear_spin)?0:gear_spin,
        anchor=is_undef(anchor)?CENTER:anchor, spin=is_undef(spin)?0:spin,
        orient=is_undef(orient)?UP:orient
    )
{
    dummy = !is_undef(interior) ? echo("In spur_gear(), the argument 'interior=' has been deprecated, and may be removed in the future.  Please use 'internal=' instead."):0;
    internal = first_defined([internal,interior,false]);
    circ_pitch = _inherit_gear_pitch(fname="spur_gear()", circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod);
    PA = _inherit_gear_pa(pressure_angle=pressure_angle);
    helical = _inherit_gear_helical(helical=helical, invert=true);
    thickness = _inherit_gear_thickness(thickness=thickness);
    checks =
        assert(is_integer(teeth) && teeth>=4, str("\nteeth must be an integer at least 4; got ",teeth))
        assert(is_finite(thickness) && thickness>0, "\nthickness must be greater than zero and finite")
        assert(is_finite(shaft_diam) && shaft_diam>=0, "\nshaft_diam must be nonnegative and finite")
        assert(is_integer(hide) && hide>=0 && hide<teeth, str("\nhide must be an integer from 0 to ",teeth-1,"; got ",hide))
        assert(is_finite(PA) && PA>=0 && PA<90, str("\npressure_angle must be finite and in [0,90) degrees; got ",PA))
        assert(clearance==undef || (is_finite(clearance) && clearance>=0), "\nclearance must be nonnegative and finite")
        assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
        assert(is_finite(helical) && abs(helical)<90, str("\nhelical must be finite and strictly between -90 and 90 degrees; got ",helical))
        assert(is_bool(herringbone), "\nherringbone must be boolean")
        assert(slices==undef || (is_integer(slices) && slices>0), "\nslices must be a positive integer or undef for automatic sampling")
        assert(is_finite(gear_spin), "\ngear_spin must be finite");
    profile_shift = auto_profile_shift(teeth=teeth,pressure_angle=PA,helical=helical,profile_shift=profile_shift);
    pr = pitch_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical);
    or = outer_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical, profile_shift=profile_shift, internal=internal,shorten=shorten);
    rr = root_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical, clearance=clearance, internal=internal,
                     profile_shift=profile_shift, pressure_angle=PA,  backlash=backlash);
    convexity = ceil(2 * teeth * hyp_adj_to_ang(or,rr)/180);
    anchor_rad = atype=="pitch" ? pr
               : atype=="tip" ? or
               : atype=="root" ? rr
               : assert(false,"\natype must be one of \"root\", \"tip\" or \"pitch\"");
    circum = 2 * PI * pr;
    twist = 360*thickness*tan(helical)/circum;
    slices = default(slices, ceil(abs(twist)/360*segs(pr)+1));
    _spec = _gear_spec("spur",circ_pitch/PI,teeth,PA,helical,thickness=thickness,
                           shift=profile_shift,clearance=default(clearance,circ_pitch/PI/4),
                           internal=internal,herringbone=herringbone,two_d=false,shift_auto=_profile_auto);
    _geom = attach_geom(r=anchor_rad, l=thickness);
    _pose = _gear_pose(_spec, gear_spin, anchor, spin, orient,geom=_geom);
    default_tag("remove", internal) {
        _gear_place(_pose)
    attachable(anchor,spin,orient,geom=_geom) {
            zrot(_pose[1])
            if (herringbone) {
                zflip_copy()
                linear_extrude(
                    height=thickness/2, center=false,
                    twist=twist/2, slices=ceil(slices/2),
                    convexity=convexity
                ) {
                    spur_gear2d(
                        circ_pitch = circ_pitch,
                        teeth = teeth,
                        pressure_angle = PA,
                        hide = hide,
                        helical = helical,
                        clearance = clearance,
                        backlash = backlash,
                        internal = internal,
                        shorten = shorten, 
                        profile_shift = profile_shift,
                        shaft_diam = shaft_diam
                    );
                }
            } else {
                zrot(twist/2)
                linear_extrude(
                    height=thickness, center=true,
                    twist=twist, slices=slices,
                    convexity=convexity
                ) {
                    spur_gear2d(
                        circ_pitch = circ_pitch,
                        teeth = teeth,
                        pressure_angle = PA,
                        hide = hide,
                        helical = helical,
                        clearance = clearance,
                        backlash = backlash,
                        internal = internal,
                        shorten = shorten,
                        profile_shift = profile_shift,
                        shaft_diam = shaft_diam
                    );
                }
            }
        _gear_publish(_spec,_pose) children();
        }
    }
}
// Function&Module: spur_gear2d()
// Synopsis: Creates a 2D spur gear or internal ring gear.
// SynTags: Geom, Region
// Topics: Gears, Parts
// See Also: rack(), spur_gear(), spur_gear2d(), bevel_gear(), attach_gear()
// Usage: As a Function
//   value = spur_gear2d(mod=|circ_pitch=|diam_pitch=, teeth, [pressure_angle=], [profile_shift=], [shorten=], [backlash=], [helical=], [hide=], [gear_spin=], [clearance=], [internal=], [$gear_steps=], [shaft_diam=], [atype=], [anchor=], [spin=], [interior=]);
// Usage: As a Module
//   spur_gear2d(mod=|circ_pitch=|diam_pitch=, teeth, [pressure_angle=], [profile_shift=], [shorten=], [backlash=], [helical=], [hide=], [gear_spin=], [clearance=], [internal=], [$gear_steps=], [shaft_diam=], [atype=], [anchor=], [spin=], [interior=]) [ATTACHMENTS];
// Description:
//   Creates a 2D involute spur gear, or a mask for an internal ring gear.
//   For more information about gears, see [A Quick Introduction to Gears](gears.scad#section-quick-introduction-to-gears).
//   Specify tooth size using `mod`, `circ_pitch`, or `diam_pitch`, or inherit it from a parent gear.
//   .
//   The module creates the gear in centered on the origin, with one tooth centered on the positive Y axis.
//   In order for two gears to mesh they must have the same tooth size and `pressure_angle`
//   The pressure angle inherits from the parent when available; otherwise it defaults to 20°. Another common value is 14.5°.
//   Ideally the teeth count of two meshing gears will be relatively prime because this ensures that
//   every tooth on one gear will meet every tooth on the other, creating even wear.
//   .
//   The "pitch circle" of the gear is a reference circle where the circular pitch is defined that
//   is used to construct the gear.  It runs approximately through the centers of the teeth.  
//   Two basic gears will mesh when their pitch circles are tangent.  Anchoring for these gears is
//   done on the pitch circle by default, so basic gears can be meshed using anchoring.
//   However, when a gear has a small number of teeth, the basic gear form will result in undercutting,
//   which weakens the teeth.  To avoid this, profile shifting is automatically applied and in this
//   case, the distance between the gears is a complicated calculation and must be determined using {{gear_dist()}}.  
//   If you wish to override this correction, you can use `profile_shift=0`, or set it to a specific
//   value like 0.5.  Another complication with profile shifted gears is that the tips may be too long,
//   which can eat into the clearance space.  To address this problem you can use the `shorten` parameter,
//   which you can compute using {{gear_shorten()}}.
//   .
//   To create space for gears to mesh in practice you will need to set a positive value for backlash, or
//   use the `backlash` argument to {{gear_dist()}}.  
//   .
//   You can position gears directly using {{gear_dist()}}, but it may be easier to use
//   {{attach_gear()}}, which positions the gears and aligns the teeth automatically.
// Arguments:
//   teeth = Total number of teeth around the spur gear.
//   ---
//   mod = The module of the gear (pitch diameter / teeth)
//   diam_pitch = The diametral pitch, or number of teeth per inch of pitch diameter.  The diametral pitch is a completely different thing than the pitch diameter.
//   circ_pitch = Normal circular pitch.
//   pressure_angle = Normal pressure angle in degrees. Inherits from the parent when omitted. Default: 20.
//   profile_shift = Profile shift factor x.  Profile shift is not inherited. Default: "auto"
//   shorten = Shorten gear tips by the module times this value.  Needed for large profile shifted gears.  Default: 0
//   backlash = Gap between two meshing teeth, in the direction along the circumference of the pitch circle.  Default: $backlash
//   helical = Cross-section of teeth spiraling at this angle, positive for left handed, negative for right handed. Inherits to mate with parent when omitted.  Default: 0
//   hide = Number of teeth to omit for a partial gear. Default: 0.
//   gear_spin = Rotates the gear around its center by the given number of degrees without affecting any children. Use {{gear_spin()}} to drive the gear and its children.  Default: 0
//   clearance = Gap between top of a tooth on one gear and bottom of valley on a meshing gear.  Default: mod/4
//   internal = If true, create an internal-tooth mask. Default: false.
//   $gear_steps = Number of points to sample gear profile.  Default: 16
//   shaft_diam = Diameter of the central hole. Default: 0 (no hole).
//   atype = Set to "root", "tip" or "pitch" to determine anchoring circle.  Default: "pitch"
//   anchor = For a child of {{attach_gear()}} must be CENTER.  Otherwise translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: `CENTER`
//   spin = Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
//   interior = Deprecated alias for internal.
// Side Effects:
//   See {{attach_gear()}} for reference frames, units, and inheritance details.
//   If internal is true then the default tag is "remove"
//   Sets internal variables for gear inheritance.
//   `$gear_rotation` is set to the total gear rotation resulting from {{gear_spin()}} or {{gear_travel()}} applied to the gear chain root.
//   `$gear_angle_offset` is set to the angular tooth-alignment offset in degrees, including meshing alignment and local `gear_spin`.
//   `$gear_ratio` is set to signed angular gain: (output degrees)/(input degrees) for rotational input, or (output degrees)/(input travel) for travel input in model units.
//   `$gear_input` is set to "rotation" (degrees), "travel" (model units), or undef for an undriven chain.
//   `$gear_contact_dir` is set to the nominal engagement direction with the parent in the current child frame.
//   `$gear_contact_angle` is set to the corresponding engagement angle in degrees in the current child frame.
//   `$gear_chain_locs` is set to a list of gear center coordinates (pitch-line origins for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_chain_axes` is set to a list of shaft-axis unit vectors (`undef` for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_travel` is set to zero.
//   `$gear_travel_offset` is set to zero.
//   `$gear_travel_ratio` is set to zero.
// Anchor Types:
//   root = anchor on the root circle
//   pitch = anchor on the pitch circle (default)
//   tip = anchor on the tip circle
// Example(2D): Typical Gear Shape
//   spur_gear2d(circ_pitch=5, teeth=20, shaft_diam=5);
// Example(2D): By Metric Module
//   spur_gear2d(mod=2, teeth=20, shaft_diam=5);
// Example(2D): By Imperial Gear Pitch
//   spur_gear2d(diam_pitch=10, teeth=20, shaft_diam=5);
// Example(2D): Lower Pressure Angle
//   spur_gear2d(circ_pitch=5, teeth=20, pressure_angle=14);
// Example(2D): Partial Gear
//   spur_gear2d(circ_pitch=5, teeth=20, hide=15, pressure_angle=20);
// Example(2D,Med,VPT=[0.151988,3.93719,1.04995],VPR=[0,0,0],VPD=74.3596): Effects of Profile Shifting.
//   circ_pitch=5; teeth=7; shaft=5; strokewidth=0.2;
//   module the_gear(profile_shift=0) {
//       $fn=72;
//       pr = pitch_radius(circ_pitch=circ_pitch,teeth=teeth);
//       mr = gear_dist(circ_pitch=circ_pitch,teeth1=teeth,profile_shift1=profile_shift,teeth2=0);
//       back(mr) {
//           spur_gear2d(circ_pitch=circ_pitch, teeth=teeth, shaft_diam=shaft, profile_shift=profile_shift);
//           up(0.1) color("black")
//               dashed_stroke(circle(r=pr), width=strokewidth, closed=true);
//       }
//   }
//   module the_rack() {
//       $fn=72;
//       rack2d(circ_pitch=circ_pitch, teeth=3);
//       up(0.1) color("black")
//           dashed_stroke([[-7.5,0],[7.5,0]], width=strokewidth);
//   }
//   left(10) { the_gear(0); the_rack(); }
//   right(10) { the_gear(0.59); the_rack(); }
// Example(2D,NoAxes,Med): Planetary Gear Assembly.  Animated planetary assembles appear under {{planetary_gears()}}.
//   rteeth=56; pteeth=16; cteeth=24;
//   circ_pitch=5; pa=20;
//   gd = gear_dist(circ_pitch=circ_pitch, teeth1=cteeth,teeth2=pteeth);
//   ring_gear2d(
//       circ_pitch=circ_pitch,
//       teeth=rteeth,
//       pressure_angle=pa);
//   for (a=[0:3]) {
//       zrot(a*90) back(gd) {
//           color("green")
//           spur_gear2d(
//               circ_pitch=circ_pitch,
//               teeth=pteeth,
//               pressure_angle=pa);
//       }
//   }
//   color("orange")
//     zrot(180/cteeth)
//       spur_gear2d(
//           circ_pitch=circ_pitch,
//           teeth=cteeth,
//           pressure_angle=pa);
// Example(2D): Called as a Function
//   rgn = spur_gear2d(circ_pitch=8, teeth=16, shaft_diam=5);
//   region(rgn);
function spur_gear2d(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    teeth, _named, mod, circ_pitch, diam_pitch, pressure_angle, profile_shift, shorten, backlash,
    helical, hide, gear_spin, clearance, internal, shaft_diam, atype, anchor, spin, interior
) =
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "spur_gear2d()", [_p0,_p1], _extra,
        ["circ_pitch", "teeth"], ["teeth"],
        [teeth], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], teeth=_gear_args[1])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 1 is accepted)")
    let(
        hide=is_undef(hide)?0:hide, backlash=_gear_backlash(backlash),
        profile_shift=is_undef(profile_shift)?"auto":profile_shift,
        shorten=is_undef(shorten)?0:shorten, shaft_diam=is_undef(shaft_diam)?0:shaft_diam,
        gear_spin=is_undef(gear_spin)?0:gear_spin, atype=is_undef(atype)?"pitch":atype,
        anchor=is_undef(anchor)?CENTER:anchor, spin=is_undef(spin)?0:spin
    )
 let(
        dummy = !is_undef(interior) ? echo("In spur_gear2d(), the argument 'interior=' has been deprecated, and may be removed in the future.  Please use 'internal=' instead."):0,
        internal = first_defined([internal,interior,false]),
        circ_pitch = _inherit_gear_pitch(fname="spur_gear2d()", circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod),
        PA = _inherit_gear_pa(pressure_angle=pressure_angle),
        helical = _inherit_gear_helical(helical=helical, invert=true)
    )
    assert(is_integer(teeth) && teeth>=4, str("\nteeth must be an integer at least 4; got ",teeth))
    assert(is_finite(shaft_diam) && shaft_diam>=0, "\nshaft_diam must be nonnegative and finite")
    assert(is_integer(hide) && hide>=0 && hide<teeth, str("\nhide must be an integer from 0 to ",teeth-1,"; got ",hide))
    assert(is_finite(PA) && PA>=0 && PA<90, str("\npressure_angle must be finite and in [0,90) degrees; got ",PA))
    assert(clearance==undef || is_finite(clearance), "\nclearance must be nonnegative and finite")
    assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
    assert(is_finite(helical) && abs(helical)<90, str("\nhelical must be finite and strictly between -90 and 90 degrees; got ",helical))
    assert(is_finite(gear_spin), "\ngear_spin must be finite")
    let(
        profile_shift = auto_profile_shift(teeth=teeth,pressure_angle=PA,helical=helical,profile_shift=profile_shift),
        pr = pitch_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical),
        or = outer_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical, profile_shift=profile_shift, internal=internal,shorten=shorten),
        rr = root_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical,
                         clearance=clearance, profile_shift=profile_shift, internal=internal,
                         pressure_angle=PA, backlash=backlash),
        anchor_rad = atype=="pitch" ? pr
                   : atype=="tip" ? or
                   : atype=="root" ? rr
                   : assert(false,"\natype must be one of \"root\", \"tip\" or \"pitch\""),
        tooth = _gear_tooth_profile(
                circ_pitch=circ_pitch,
                teeth=teeth,
                pressure_angle=PA,
                clearance=clearance,
                backlash=backlash,
                profile_shift=profile_shift,
                helical=helical,
                shorten=shorten,
                internal=internal
            ),
        perim = [
            for (i = [0:1:teeth-1-hide])
                each zrot(-i*360/teeth+gear_spin, p=tooth),
            if (hide>0) [0,0],
        ],
        rgn = [
            list_unwrap(deduplicate(perim)),
            if (shaft_diam>0 && !hide)
                reverse(circle(d=shaft_diam, $fn=max(16,segs(shaft_diam/2)))),
        ]
    ) reorient(anchor,spin, two_d=true, r=anchor_rad, p=rgn);
module spur_gear2d(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    teeth, _named, mod, circ_pitch, diam_pitch, pressure_angle, profile_shift, shorten, backlash,
    helical, hide, gear_spin, clearance, internal, shaft_diam, atype, anchor, spin, interior
)
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "spur_gear2d()", [_p0,_p1], _extra,
        ["circ_pitch", "teeth"], ["teeth"],
        [teeth], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], teeth=_gear_args[1])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 1 is accepted)")
 
    let(
        hide=is_undef(hide)?0:hide, backlash=_gear_backlash(backlash),
        profile_shift=is_undef(profile_shift)?"auto":profile_shift,
        _profile_auto=is_undef(profile_shift)||profile_shift=="auto",
        shorten=is_undef(shorten)?0:shorten, shaft_diam=is_undef(shaft_diam)?0:shaft_diam,
        gear_spin=is_undef(gear_spin)?0:gear_spin, atype=is_undef(atype)?"pitch":atype,
        anchor=is_undef(anchor)?CENTER:anchor, spin=is_undef(spin)?0:spin
    )
{
    dummy = !is_undef(interior) ? echo("In spur_gear2d(), the argument 'interior=' has been deprecated, and may be removed in the future.  Please use 'internal=' instead."):0;
    internal = first_defined([internal,interior,false]);
    circ_pitch = _inherit_gear_pitch(fname="spur_gear2d()", circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod);
    PA = _inherit_gear_pa(pressure_angle=pressure_angle);
    helical = _inherit_gear_helical(helical=helical, invert=true);
    checks =
        assert(is_integer(teeth) && teeth>=4, str("\nteeth must be an integer at least 4; got ",teeth))
        assert(is_finite(shaft_diam) && shaft_diam>=0, "\nshaft_diam must be nonnegative and finite")
        assert(is_integer(hide) && hide>=0 && hide<teeth, str("\nhide must be an integer from 0 to ",teeth-1,"; got ",hide))
        assert(is_finite(PA) && PA>=0 && PA<90, str("\npressure_angle must be finite and in [0,90) degrees; got ",PA))
        assert(clearance==undef || is_finite(clearance), "\nclearance must be nonnegative and finite")
        assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
        assert(is_finite(helical) && abs(helical)<90, str("\nhelical must be finite and strictly between -90 and 90 degrees; got ",helical))
        assert(is_finite(gear_spin), "\ngear_spin must be finite");
    profile_shift = auto_profile_shift(teeth=teeth,pressure_angle=PA,helical=helical,profile_shift=profile_shift);
    rgn = spur_gear2d(
        circ_pitch = circ_pitch,
        teeth = teeth,
        hide = hide,
        pressure_angle = PA,
        clearance = clearance,
        helical = helical,
        backlash = backlash,
        profile_shift = profile_shift,
        internal = internal,
        shorten = shorten, 
        shaft_diam = shaft_diam
    );
    pr = pitch_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical);
    or = outer_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical, profile_shift=profile_shift, internal=internal,shorten=shorten);
    rr = root_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical, clearance=clearance, internal=internal,
                     profile_shift=profile_shift, pressure_angle=PA,  backlash=backlash);
    anchor_rad = atype=="pitch" ? pr
               : atype=="tip" ? or
               : atype=="root" ? rr
               : assert(false,"\natype must be one of \"root\", \"tip\" or \"pitch\"");
    _spec = _gear_spec("spur2D",circ_pitch/PI,teeth,PA,helical,thickness=0,
                           shift=profile_shift,clearance=default(clearance,circ_pitch/PI/4),
                           internal=internal,herringbone=false,two_d=true,shift_auto=_profile_auto);
    _geom = attach_geom(two_d=true, r=anchor_rad);
    _pose = _gear_pose(_spec, gear_spin, anchor, spin, UP,geom=_geom);
    _gear_place(_pose)
    attachable(anchor,spin,geom=_geom) {
        zrot(_pose[1]) region(rgn);
        _gear_publish(_spec,_pose) children();
    }
}
// Module: ring_gear()
// Synopsis: Creates a 3D ring gear.
// SynTags: Geom
// Topics: Gears, Parts
// See Also: rack(), ring_gear2d(), spur_gear(), spur_gear2d(), bevel_gear(), attach_gear()
// Usage: As a Module
//   ring_gear(mod=|circ_pitch=|diam_pitch=, teeth, [thickness], [backing], [$gear_steps=], [od=], [or=], [width=], [pressure_angle=], [helical=], [herringbone=], [profile_shift=], [clearance=], [backlash=], [anchor=], [spin=], [orient=], [atype=], [gear_spin=], [slices=]) [ATTACHMENTS];
// Description:
//   Creates a 3D involute ring gear.
//   Meshing gears must have the same tooth size, pressure angle and helical angle as usual.
//   Additionally, you must have more teeth on an internal gear than its mating external gear, and
//   the profile shift on the ring gear must be at least as big as the profile shift on the mating gear.
//   Specify tooth size using `mod`, `circ_pitch`, or `diam_pitch`, or inherit it from a parent gear. 
//   The ring gear's `profile_shift` defaults to zero, even when the mating spur gear may automatically profile shift.
//   You may need to use {{auto_profile_shift()}} to find the profile shift of a mating spur gear if it has a small number of teeth
//   and you use the default "auto" profile shift.  The gear spacing is given by {{gear_dist()}}.  
//   .
//   You can position gears directly using {{gear_dist()}}, but it may be easier to use
//   {{attach_gear()}}, which positions the gears and aligns the teeth automatically.
//   When using {{attach_gear()}} only TOP, BOTTOM and CENTER anchors are permitted and they
//   control the alignment of the gear to its parent, aligning to the same anchor on the parent.
//   So for example, a TOP anchor will line up the two top faces of the parent and child. 
// Arguments:
//   teeth = Total number of teeth around the ring gear.
//   thickness = Axial thickness. Default: inherited from the parent gear if available, 10 otherwise.
//   backing = The width of the ring gear backing.  Default: height of teeth
//   ---
//   mod = The module of the gear (pitch diameter / teeth)
//   diam_pitch = The diametral pitch, or number of teeth per inch of pitch diameter.  The diametral pitch is a completely different thing than the pitch diameter.
//   circ_pitch = Normal circular pitch.
//   od = outer diameter of the ring
//   or = outer radius of the ring
//   width = width of the ring, measuring from tips of teeth to outside of ring.  
//   pressure_angle = Normal pressure angle in degrees. Inherits from the parent when omitted. Default: 20.
//   helical = Teeth spiral around the gear at this angle, positive for left handed, negative for right handed. Inherits to mate with parent when omitted.  Default: 0
//   herringbone = Make a herringbone gear when true and helical is nonzero. Default: inherited from the parent gear if available, false otherwise.
//   profile_shift = Profile shift factor for tooth profile.  Must be at least as big as profile shift of the mating gear.  Profile shift is not inherited. Default: 0
//   clearance = Tooth-root clearance. Default: module/4.
//   backlash = Tooth-thinning backlash at the pitch circle. Default: $backlash.
//   $gear_steps = Number of points to sample gear profile.  Default: 16
//   anchor = For a child of {{attach_gear()}} specify TOP, BOT or CENTER to align gear to parent.  Otherwise translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: `CENTER`
//   spin = Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
//   orient = Vector to rotate top toward, after spin.  See [orient](attachments.scad#subsection-orient).  Default: `UP`
//   atype = Anchoring radius: "pitch" or "outside". Default: "pitch"
//   gear_spin = Rotates the gear around its center by the given number of degrees without affecting any children. Use {{gear_spin()}} to drive the gear and its children.  Default: 0
//   slices = Axial slices used by the extrusion; calculated from twist when omitted or undef.
// Side Effects:
//   See {{attach_gear()}} for reference frames, units, and inheritance details.
//   Sets internal variables for gear inheritance.
//   `$gear_rotation` is set to the total gear rotation resulting from {{gear_spin()}} or {{gear_travel()}} applied to the gear chain root.
//   `$gear_angle_offset` is set to the angular tooth-alignment offset in degrees, including meshing alignment and local `gear_spin`.
//   `$gear_ratio` is set to signed angular gain: (output degrees)/(input degrees) for rotational input, or (output degrees)/(input travel) for travel input in model units.
//   `$gear_input` is set to "rotation" (degrees), "travel" (model units), or undef for an undriven chain.
//   `$gear_contact_dir` is set to the nominal engagement direction with the parent in the current child frame.
//   `$gear_contact_angle` is set to the corresponding engagement angle in degrees in the current child frame.
//   `$gear_chain_locs` is set to a list of gear center coordinates (pitch-line origins for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_chain_axes` is set to a list of shaft-axis unit vectors (`undef` for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_travel` is set to zero.
//   `$gear_travel_offset` is set to zero.
//   `$gear_travel_ratio` is set to zero.
// Example:
//   ring_gear(circ_pitch=5, teeth=48, thickness=10);
// Example: Adjusting Backing
//   ring_gear(circ_pitch=5, teeth=48, thickness=10, backing=30);
// Example(Med): Adjusting Pressure Angle
//   ring_gear(circ_pitch=5, teeth=48, thickness=10, pressure_angle=28);
// Example(Med): Tooth Profile Shifting
//   ring_gear(circ_pitch=5, teeth=48, thickness=10, profile_shift=0.5);
// Example(Med): Helical Ring Gear
//   ring_gear(circ_pitch=5, teeth=48, thickness=15, helical=30);
// Example(Med): Herringbone Ring Gear
//   ring_gear(circ_pitch=5, teeth=48, thickness=30, helical=30, herringbone=true);
module ring_gear(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _p2="__gear_legacy_omitted__",
    _p3="__gear_legacy_omitted__", _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    teeth, thickness, backing, _named, mod, circ_pitch, diam_pitch, od, or, width, pressure_angle,
    helical, herringbone, profile_shift, clearance, backlash, anchor, spin, orient, atype, gear_spin,
    slices
)
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "ring_gear()", [_p0,_p1,_p2,_p3], _extra,
        ["circ_pitch", "teeth", "thickness", "backing"], ["teeth", "thickness", "backing"],
        [teeth,thickness,backing], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], teeth=_gear_args[1], thickness=_gear_args[2], backing=_gear_args[3])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 3 are accepted)")
 
    let(
        herringbone=default(herringbone,default($parent_gear_herringbone,false)),
        profile_shift=is_undef(profile_shift)?0:profile_shift,
        backlash=_gear_backlash(backlash), gear_spin=is_undef(gear_spin)?0:gear_spin,
        anchor=is_undef(anchor)?CENTER:anchor, atype=is_undef(atype)?"pitch":atype,
        spin=is_undef(spin)?0:spin, orient=is_undef(orient)?UP:orient
    )
{
    circ_pitch = _inherit_gear_pitch(fname="ring_gear()",circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod);
    PA = _inherit_gear_pa(pressure_angle=pressure_angle);
    helical = _inherit_gear_helical(helical=helical,invert=true);       // Maybe broken???
    thickness = _inherit_gear_thickness(thickness=thickness);
    checks =
        assert(in_list(atype,["outside","pitch"]), str("\natype must be \"outside\" or \"pitch\"; got ",atype))
        assert(is_finite(profile_shift), "\nProfile shift for ring gears must be numerical")
        assert(is_integer(teeth) && teeth>=4, str("\nteeth must be an integer at least 4; got ",teeth))
        assert(is_finite(thickness) && thickness>0, "\nthickness must be greater than zero and finite")
        assert(is_finite(PA) && PA>=0 && PA<90, str("\npressure_angle must be finite and in [0,90) degrees; got ",PA))
        assert(is_finite(helical) && abs(helical)<90, str("\nhelical must be finite and strictly between -90 and 90 degrees; got ",helical))
        assert(is_bool(herringbone), "\nherringbone must be boolean")
        assert(clearance==undef || (is_finite(clearance) && clearance>=0), "\nclearance must be nonnegative and finite")
        assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
        assert(slices==undef || (is_integer(slices) && slices>0), "\nslices must be a positive integer or undef for automatic sampling")
        assert(num_defined([backing,or,od,width])<=1, "\nCannot define more than one of backing, or, od and width")
        assert(is_finite(gear_spin), "\ngear_spin must be finite");
    pr = pitch_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical);
    ar = outer_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical, profile_shift=profile_shift, internal=true);
    //rr=_root_radius_basic(circ_pitch, teeth, clearance, profile_shift=profile_shift, internal=true, helical=helical);
    rr = root_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical, clearance=clearance, internal=true,
                     profile_shift=profile_shift, pressure_angle=PA, backlash=backlash);
    or = _ring_gear_outer_radius(ar,rr,backing,or,od,width);
    circum = 2 * PI * pr;
    twist = 360*thickness*tan(-helical)/circum;
    slices = default(slices, ceil(abs(twist)/360*segs(pr)+1));
    _spec = _gear_spec("ring",circ_pitch/PI,teeth,PA,helical,thickness=thickness,
                           shift=profile_shift,clearance=default(clearance,circ_pitch/PI/4),
                           internal=true,herringbone=herringbone,two_d=false);
    _geom = attach_geom(h=thickness, r=atype=="outside"?or:pr);
    _pose = _gear_pose(_spec, gear_spin, anchor, spin, orient,geom=_geom);
    _gear_place(_pose)
    attachable(anchor,spin,orient,geom=_geom) {
        zrot(_pose[1])
        if (herringbone) {
            zflip_copy()
            linear_extrude(height=thickness/2, center=false, twist=twist/2, slices=ceil(slices/2), convexity=12) {
                difference() {
                    circle(r=or);
                    spur_gear2d(
                        circ_pitch = circ_pitch,
                        teeth = teeth,
                        pressure_angle = PA,
                        helical = helical,
                        clearance = clearance,
                        backlash = backlash,
                        profile_shift = profile_shift,
                        internal = true
                    );
                }
            }
        } else {
            zrot(twist/2)
            linear_extrude(height=thickness,center=true, twist=twist, slices=slices, convexity=12) {
                difference() {
                    circle(r=or);
                    spur_gear2d(
                        circ_pitch = circ_pitch,
                        teeth = teeth,
                        pressure_angle = PA,
                        helical = helical,
                        clearance = clearance,
                        backlash = backlash,
                        profile_shift = profile_shift,
                        internal = true
                    );
                }
            }
        }
        _gear_publish(_spec,_pose) children();
    }
}
// Module: ring_gear2d()
// Synopsis: Creates a 2D ring gear.
// SynTags: Geom
// Topics: Gears, Parts
// See Also: rack(), spur_gear(), spur_gear2d(), bevel_gear(), attach_gear()
// Usage: As a Module
//   ring_gear2d(mod=|circ_pitch=|diam_pitch=, teeth, [backing], [$gear_steps=], [od=], [or=], [width=], [helical=], [pressure_angle=], [profile_shift=], [clearance=], [backlash=], [anchor=], [spin=], [atype=], [gear_spin=], [shorten=]) [ATTACHMENTS];
// Description:
//   Creates a 2D involute ring gear.
//   Meshing gears must have the same tooth size, pressure angle and helical angle as usual.
//   Additionally, you must have more teeth on an internal gear than its mating external gear, and
//   the profile shift on the ring gear must be at least as big as the profile shift on the mating gear.
//   Specify tooth size using `mod`, `circ_pitch`, or `diam_pitch`, or inherit it from a parent gear. 
//   .
//   The ring gear's `profile_shift` defaults to zero, even when the mating spur gear may automatically profile shift.
//   You may need to use {{auto_profile_shift()}} to find the profile shift of a mating spur gear if it has a small number of teeth
//   and you use the default "auto" profile shift.  The gear spacing is given by {{gear_dist()}}.  
//   .
//   You can position gears directly using {{gear_dist()}}, but it may be easier to use
//   {{attach_gear()}}, which positions the gears and aligns the teeth automatically.
// Arguments:
//   teeth = Total number of teeth around the ring gear.
//   backing = The width of the ring gear backing.  Default: height of teeth
//   ---
//   mod = The module of the gear (pitch diameter / teeth)
//   diam_pitch = The diametral pitch, or number of teeth per inch of pitch diameter.  The diametral pitch is a completely different thing than the pitch diameter.
//   circ_pitch = Normal circular pitch.
//   od = outer diameter of the ring
//   or = outer radius of the ring
//   width = width of the ring, measuring from tips of teeth to outside of ring.  
//   helical = Cross-section of teeth spiraling at this angle, positive for left handed, negative for right handed. Inherits to mate with parent when omitted.  Default: 0
//   pressure_angle = Normal pressure angle in degrees. Inherits from the parent when omitted. Default: 20.
//   profile_shift = Profile shift factor for tooth profile.  Must be at least as big as profile shift of the mating gear.  Profile shift is not inherited. Default: 0
//   clearance = Tooth-root clearance. Default: module/4.
//   backlash = Tooth-thinning backlash at the pitch circle. Default: $backlash.
//   $gear_steps = Number of points to sample gear profile.  Default: 16
//   anchor = For a child of {{attach_gear()}} must be CENTER.  Otherwise translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: `CENTER`
//   spin = Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
//   atype = Anchoring radius: "pitch" or "outside". Default: "pitch"
//   gear_spin = Rotates the gear around its center by the given number of degrees without affecting any children. Use {{gear_spin()}} to drive the gear and its children.  Default: 0
//   shorten = Shorten tips by this factor times the module. Default: 0
// Side Effects:
//   See {{attach_gear()}} for reference frames, units, and inheritance details.
//   Sets internal variables for gear inheritance.
//   `$gear_rotation` is set to the total gear rotation resulting from {{gear_spin()}} or {{gear_travel()}} applied to the gear chain root.
//   `$gear_angle_offset` is set to the angular tooth-alignment offset in degrees, including meshing alignment and local `gear_spin`.
//   `$gear_ratio` is set to signed angular gain: (output degrees)/(input degrees) for rotational input, or (output degrees)/(input travel) for travel input in model units.
//   `$gear_input` is set to "rotation" (degrees), "travel" (model units), or undef for an undriven chain.
//   `$gear_contact_dir` is set to the nominal engagement direction with the parent in the current child frame.
//   `$gear_contact_angle` is set to the corresponding engagement angle in degrees in the current child frame.
//   `$gear_chain_locs` is set to a list of gear center coordinates (pitch-line origins for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_chain_axes` is set to a list of shaft-axis unit vectors (`undef` for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_travel` is set to zero.
//   `$gear_travel_offset` is set to zero.
//   `$gear_travel_ratio` is set to zero.
// Anchor Types:
//   pitch = anchor on the pitch circle (default)
//   outside = outside edge of the gear
// Example(2D,Big):  Meshing a ring gear with a spur gear
//   circ_pitch=5; teeth1=50; teeth2=18;
//   dist = gear_dist(circ_pitch=circ_pitch, teeth1=teeth1, teeth2=teeth2, internal1=true);
//   ring_gear2d(circ_pitch=circ_pitch, teeth=teeth1);
//   color("lightblue")back(dist)
//     spur_gear2d(circ_pitch=circ_pitch, teeth=teeth2);
// Example(2D,Med,VPT=[-0.117844,-0.439102,-0.372203],VPR=[0,0,0],VPD=192.044): Meshing a ring gear with an auto-profile-shifted spur gear:
//   teeth1=7;    teeth2=15;
//   ps1=undef;     // Allow auto profile shifting for first gear
//   ps2=auto_profile_shift(teeth=teeth1);
//   mod=3;
//   d = gear_dist(mod=mod, teeth1=teeth1, teeth2=teeth2, profile_shift1=ps1, profile_shift2=ps2, internal2=true);
//   ring_gear2d(mod=mod, teeth=teeth2,profile_shift=ps2);
//   color("lightblue") fwd(d)
//      spur_gear2d(mod=mod, teeth=teeth1, profile_shift=ps1);
module ring_gear2d(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _p2="__gear_legacy_omitted__",
    _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    teeth, backing, _named, mod, circ_pitch, diam_pitch, od, or, width, helical, pressure_angle,
    profile_shift, clearance, backlash, anchor, spin, atype, gear_spin, shorten
)
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "ring_gear2d()", [_p0,_p1,_p2], _extra,
        ["circ_pitch", "teeth", "backing"], ["teeth", "backing"],
        [teeth,backing], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], teeth=_gear_args[1], backing=_gear_args[2])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 2 are accepted)")
 
    let(
        profile_shift=is_undef(profile_shift)?0:profile_shift,
        backlash=_gear_backlash(backlash), atype=is_undef(atype)?"pitch":atype,
        gear_spin=is_undef(gear_spin)?0:gear_spin, shorten=is_undef(shorten)?0:shorten,
        anchor=is_undef(anchor)?CENTER:anchor, spin=is_undef(spin)?0:spin
    )
{
    
    circ_pitch = _inherit_gear_pitch(fname="ring_gear2d()",circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod);
    PA = _inherit_gear_pa(pressure_angle=pressure_angle);
    helical = _inherit_gear_helical(helical=helical,invert=true);
    checks =
        assert(in_list(atype,["outside","pitch"]), str("\natype must be \"outside\" or \"pitch\"; got ",atype))
        assert(is_finite(profile_shift), "\nProfile shift for ring gears must be numerical")
        assert(is_integer(teeth) && teeth>=4, str("\nteeth must be an integer at least 4; got ",teeth))
        assert(num_defined([backing,or,od,width])<=1, "\nCannot define more than one of backing, or, od and width")
        assert(is_finite(PA) && PA>=0 && PA<90, str("\npressure_angle must be finite and in [0,90) degrees; got ",PA))
        assert(is_finite(helical) && abs(helical)<90, str("\nhelical must be finite and strictly between -90 and 90 degrees; got ",helical))
        assert(clearance==undef || (is_finite(clearance) && clearance>=0), "\nclearance must be nonnegative and finite")
        assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
        assert(is_finite(gear_spin), "\ngear_spin must be finite");
    pr = pitch_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical);
    ar = outer_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical, profile_shift=profile_shift, internal=true);
    //rr=_root_radius_basic(circ_pitch, teeth, clearance, profile_shift=profile_shift, internal=true);
    rr = root_radius(circ_pitch=circ_pitch, teeth=teeth, helical=helical, clearance=clearance, internal=true,
                     profile_shift=profile_shift, pressure_angle=PA, backlash=backlash);
    or = _ring_gear_outer_radius(ar,rr,backing,or,od,width);
    _spec = _gear_spec("ring2D",circ_pitch/PI,teeth,PA,helical,thickness=0,
                           shift=profile_shift,clearance=default(clearance,circ_pitch/PI/4),
                           internal=true,herringbone=false,two_d=true);
    _geom = attach_geom(two_d=true, r=atype=="pitch"?pr:or);
    _pose = _gear_pose(_spec, gear_spin, anchor, spin, UP,geom=_geom);
    _gear_place(_pose)
    attachable(anchor,spin,geom=_geom) {
        zrot(_pose[1])
        difference() {
            circle(r=or);
            spur_gear2d(
                circ_pitch = circ_pitch,
                teeth = teeth,
                pressure_angle = PA,
                helical = helical,
                clearance = clearance,
                backlash = backlash,shorten=shorten,
                profile_shift = profile_shift,
                internal = true 
            );
        }
        _gear_publish(_spec,_pose) children();
    }
}
// Shared outside radius for ring constructors and assembly sizing.
// ar is the outside tooth-root envelope; rr is the inner tooth-tip radius.
function _ring_gear_outer_radius(ar,rr,backing,or,od,width) =
    is_def(or) ?
            assert(is_finite(or) && or>ar, str("\nor must exceed ",ar," for this ring; got ",or))
            or
       : is_def(od) ?
            assert(is_finite(od) && od>2*ar, str("\nod must exceed ",2*ar," for this ring; got ",od))
            od/2
       : is_def(width) ?
            assert(is_finite(width) && width>ar-rr, str("\nwidth must be greater than ",ar-rr,"; got ",width))
            rr+width
       : is_def(backing) ?
            assert(all_positive([backing]), "\nbacking must be a positive value")
            ar+backing
       : 2*ar - rr;

// Function&Module: rack()
// Synopsis: Creates a straight or helical gear rack.
// SynTags: Geom, VNF
// Topics: Gears, Parts
// See Also: rack2d(), spur_gear(), spur_gear2d(), bevel_gear(), attach_gear()
// Usage: As a Module
//   rack(pitch=|mod=|circ_pitch=|diam_pitch=, teeth, [thickness], [backing], [bottom=], [width=], [helical=], [herringbone=], [profile_shift=], [pressure_angle=], [backlash=], [clearance=], [anchor=], [spin=], [orient=], [gear_travel=]) [ATTACHMENTS];
// Usage: As a Function
//   vnf = rack(pitch=|mod=|circ_pitch=|diam_pitch=, teeth, [thickness], [backing], [bottom=], [width=], [helical=], [herringbone=], [profile_shift=], [pressure_angle=], [backlash=], [clearance=], [anchor=], [spin=], [orient=], [gear_travel=]);
// Description:
//   This is used to create a 3D rack, which is a linear bar with teeth that a gear can roll along.
//   A rack meshes with an external spur or helical pinion using the same normal tooth size and pressure angle.
//   The helical angle of the mating gear must be the negative of the rack's helical angle for the usual planar engagement.
//   Other angles angles require engagement at a skew angle determined by the sum of the  helical angles of the two gears. 
//   When called as a function, returns a 3D [VNF](vnf.scad) for the rack.
//   When called as a module, creates a 3D rack shape.
//   .
//   Specify tooth size using `pitch`, `mod`, `circ_pitch`, or `diam_pitch`, or inherit it from a parent spur gear. 
//   For a rack, `pitch=` specifies normal tooth pitch, perpendicular to the tooth lines, and `circ_pitch=` is permitted
//   as a synonym for consistency and compatibility with other gears.
//   By default the rack has a backing whose height is equal to the height of the teeth.  You can specify a different backing size
//   or you can specify the total width of the rack (from the bottom of the rack to tooth tips) or the
//   bottom point of the rack, which is the distance from the pitch line to the bottom of the rack.
//   .
//   The rack appears oriented with
//   its teeth pointed UP, so to mesh with gears in the XY plane, use `orient=BACK` or `orient=FWD` and apply any desired rotation.  
//   The pitch line of the rack is aligned with the x axis, the TOP anchors are at the tips of the teeth and the BOTTOM anchors at
//   the bottom of the backing.  Note that for helical racks the corner anchors still point at 45° angles.
//   .
//   You can position gears directly using {{gear_dist()}}, but it may be easier to use
//   {{attach_gear()}}, which positions the gears and aligns the teeth automatically.
//   When using {{attach_gear()}} with parallel engagement the FWD, BACK and CENTER anchors align the rack
//   with the TOP, BOTTOM and CENTER of the parent respectively.  For consistency with other
//   gears you can also use TOP and BOTTOM instead of FWD and BACK.  For skew engagement only CENTER is permitted.
//   In either the parallel or skew case you can add LEFT or RIGHT components to your anchor to select which end of the RACK
//   aligns with the parent gear.
// Arguments:
//   teeth = Total number of teeth along the rack. Required.
//   thickness = Axial thickness. Default: inherited from the parent gear if available, 10 otherwise.
//   backing = Distance from bottom of rack to the roots of the rack's teeth.  (Alternative to bottom or width.)  Default: height of rack teeth
//   ---
//   mod = The module of the gear (pitch diameter / teeth)
//   diam_pitch = The diametral pitch, or number of teeth per inch of pitch diameter.  The diametral pitch is a completely different thing than the pitch diameter.
//   pitch/circ_pitch = Tooth pitch perpendicular to the tooth lines.
//   bottom = Distance from rack's pitch line (the x-axis) to the bottom of the rack.  (Alternative to backing or width)
//   width = Distance from base of rack to tips of teeth (alternative to bottom and backing).
//   helical = Angle of the rack teeth away from perpendicular to its length. Inherits to mate with parent when omitted.  Default: 0
//   herringbone = Make a herringbone rack when true and helical is nonzero. Default: inherited from the parent gear if available, false otherwise.
//   profile_shift = Profile shift factor x.  Profile shift is not inherited. Default: 0
//   pressure_angle = Normal pressure angle in degrees. Inherits from the parent when omitted. Default: 20.
//   backlash = Gap between two meshing teeth, in the direction along the circumference of the pitch circle.  Default: $backlash
//   clearance = Clearance gap at the bottom of the inter-tooth valleys.  Default: module/4
//   anchor = As a child of {{attach_gear()}} specifies face and end alignment of the rack to the parent.  Otherwise translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: `CENTER`
//   spin = Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
//   orient = Vector to rotate top toward, after spin.  See [orient](attachments.scad#subsection-orient).  Default: `UP`
//   gear_travel = Translate the rack along its length without moving its anchors or children.  Use {{gear_travel()}} to drive the rack and its children. Default: 0
// Side Effects:
//   See {{attach_gear()}} for reference frames, units, and inheritance details.
//   Sets internal variables for gear inheritance.
//   `$gear_travel` is set to the displacement in model units of the rack resulting from {{gear_spin()}} or {{gear_travel()}} applied to the gear chain root. 
//   `$gear_travel_offset` is set to the local `gear_travel` offset in model units.
//   `$gear_travel_ratio` is set to signed linear gain: (output travel)/(input rotation) for rotational input, or (output travel)/(input travel) for travel input. 
//   `$gear_input` is set to "rotation" (degrees), "travel" (model units), or undef for an undriven chain.
//   `$gear_contact_dir` is set to the engagement direction with the parent in the current child frame, which is always UP for 3D racks engaged with a parent.
//   `$gear_contact_angle` is set to the corresponding engagement angle, which is always 90° for racks.
//   `$gear_chain_locs` is set to a list of gear center coordinates (pitch-line origins for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_chain_axes` is set to a list of shaft-axis unit vectors (`undef` for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_rotation` is set to zero.
//   `$gear_angle_offset` is set to zero.
//   `$gear_ratio` is set to zero.
// Named Anchors:
//   "root" = At the base of the teeth, at the center of rack.
//   "root-left" = At the base of the teeth, at the left end of the rack.
//   "root-right" = At the base of the teeth, at the right end of the rack.
//   "root-back" = At the base of the teeth, at the back of the rack.
//   "root-front" = At the base of the teeth, at the front of the rack.
// Example(NoScales,VPR=[60,0,325],VPD=130):
//   rack(pitch=5, 10, 5);
// Example(NoScales,VPT=[0.317577,3.42688,7.83665],VPR=[27.7,0,359.8],VPD=139.921): Rack for Helical Gear
//   rack(circ_pitch=5, teeth=10, thickness=5, backing=5, helical=30);
// Example(NoScales): Metric Rack, oriented BACK to align with a gear in default orientation.  With profile shifting set to zero the gears mesh at their pitch circles.  
//   rack(mod=2, teeth=10, thickness=5, bottom=5, pressure_angle=14.5,orient=BACK);
//   color("red") spur_gear(mod=2, teeth=18, thickness=5, pressure_angle=14.5,anchor=FRONT,profile_shift=0);
// Example(NoScales): Orienting the rack to the right using {zrot()}.  In this case the gear has automatic profile shifting so we must use {{gear_dist()}} to correctly position the gear.  
//   zrot(-90)rack(mod=2, teeth=6, thickness=5, bottom=5, pressure_angle=14.5,orient=BACK);
//   color("red")
//    right(gear_dist(mod=2,teeth1=0,teeth2=12,pressure_angle=14.5))
//      spur_gear(mod=2, teeth=12, thickness=5, pressure_angle=14.5);
// Example(NoScales,Anim,VPT=[0,0,12],VPD=100,Frames=18): Rack and Pinion with helical teeth
//   teeth1 = 16; teeth2 = 16;
//   pitch = 5; thick = 5; helical = 30;
//   pr = pitch_radius(circ_pitch=pitch, teeth=teeth2, helical=helical);
//   pos = 3*(1-2*abs($t-1/2))-1.5;
//   right(pr*2*PI/teeth2*pos)
//       rack(circ_pitch=pitch, teeth=teeth1, thickness=thick, helical=helical);
//   up(pr)
//       spur_gear(
//           circ_pitch=pitch, teeth=teeth2,
//           thickness = thick,
//           helical = -helical,
//           shaft_diam = 5,
//           orient = BACK,
//           gear_spin = 180-pos*360/teeth2);
// Example(NoAxes,VPT=[-7.10396,-9.70691,3.50121],VPR=[60.2,0,325],VPD=213.262): Skew axis helical gear and rack engagement.
//    mod=5; teeth=8; helical1=17.5; helical2=22.5;
//    d = gear_dist_skew(mod=mod, teeth1=teeth, teeth2=0, helical1=helical1,helical2=helical2);
//    rack(mod=mod, teeth=5, thickness=30, helical=helical2, orient=FWD);
//    color("lightblue")
//      yrot(-helical1-helical2) fwd(d)
//      spur_gear(mod=mod, teeth=teeth, helical=helical1, gear_spin=180/teeth, thickness=30);
module rack(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _p2="__gear_legacy_omitted__",
    _p3="__gear_legacy_omitted__", _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    teeth, thickness, backing, _named, mod, diam_pitch, circ_pitch, pitch, bottom, width, helical,
    herringbone, profile_shift, pressure_angle, backlash, clearance, anchor, spin, orient, gear_travel
)
    let(circ_pitch=_rack_circ_pitch("rack()",pitch,circ_pitch,mod,diam_pitch))
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "rack()", [_p0,_p1,_p2,_p3], _extra,
        ["circ_pitch", "teeth", "thickness", "backing"], ["teeth", "thickness", "backing"],
        [teeth,thickness,backing], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], teeth=_gear_args[1], thickness=_gear_args[2], backing=_gear_args[3])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 3 are accepted)")
 
    let(
        backlash=_gear_backlash(backlash), herringbone=default(herringbone,default($parent_gear_herringbone,false)),
        profile_shift=is_undef(profile_shift)?0:profile_shift,
        gear_travel=is_undef(gear_travel)?0:gear_travel,
        anchor=is_undef($_gear_attach_request) ? default(anchor,CENTER) :
               _gear_rack_anchor(default(anchor,CENTER)),
        spin=is_undef(spin)?0:spin, orient=is_undef(orient)?UP:orient
    )
{
    pitch = _inherit_gear_pitch(fname="rack()",circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod);
    PA = _inherit_gear_pa(pressure_angle=pressure_angle);
    helical = _inherit_gear_helical(helical=helical,invert=true,rack=true);
    thickness = _inherit_gear_thickness(thickness=thickness);
    checks=
        assert(num_defined([backing,bottom,width])<=1,
               "\nspecify only one of backing, bottom, or width")
        assert(is_integer(teeth) && teeth>=1, str("\nteeth must be a positive integer; got ",teeth))
        assert(is_finite(thickness) && thickness>0, "\nthickness must be greater than zero and finite")
        assert(is_finite(PA) && PA>=0 && PA<90, str("\npressure_angle must be finite and in [0,90) degrees; got ",PA))
        assert(clearance==undef || (is_finite(clearance) && clearance>=0), "\nclearance must be nonnegative and finite")
        assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
        assert(is_finite(helical) && abs(helical)<90, str("\nhelical must be finite and strictly between -90 and 90 degrees; got ",helical))
        assert(is_bool(herringbone), "\nherringbone must be boolean")
        assert(is_finite(profile_shift), "\nprofile_shift must be finite")
        assert(is_finite(gear_travel), "\ngear_travel must be finite");
    trans_pitch = pitch / cos(helical);
    a = _adendum(circ_pitch=pitch, profile_shift=profile_shift);
    d = _dedendum(circ_pitch=pitch, clearance=clearance, profile_shift=profile_shift);
    bottom = is_def(bottom) ?
                 assert(is_finite(bottom) && bottom>d, str("\nbottom must be greater than ",d,"; got ",bottom))
                 bottom
           : is_def(width) ?
                 assert(is_finite(width) && width>a+d, str("\nwidth must be greater than ",a+d,"; got ",width))
                 width - a
           : is_def(backing) ?
                 assert(all_positive([backing]), "\nbacking must be a positive value")
                 backing+d
           : 2*d+a;  // default case
    l = teeth * trans_pitch;
    anchors = [
        named_anchor("root",        [0,0,-d],            BACK),
        named_anchor("root-left",   [-l/2,0,-d],         LEFT),
        named_anchor("root-right",  [ l/2,0,-d],         RIGHT),
        named_anchor("root-front",  [0,-thickness/2,-d], FWD),
        named_anchor("root-back",   [0, thickness/2,-d], BACK),
    ];
    endfix = sin(helical)*thickness/2;
    override = function(anchor)
        anchor.z==1 ? [ [anchor.x*l/2-endfix*anchor.y,anchor.y*thickness/2,a], undef, undef]
      : anchor.x!=0 ? [ [anchor.x*l/2-endfix*anchor.y,anchor.y*thickness/2,anchor.z*bottom], undef,undef]
      :               undef;
    size = [l, thickness, 2*bottom];
    _spec = _gear_spec("rack",pitch/PI,teeth,PA,helical,thickness=thickness,
                           shift=profile_shift,clearance=default(clearance,pitch/PI/4),
                           herringbone=herringbone,two_d=false,family_data=[l]);
    _geom = attach_geom(size=size, anchors=anchors, override=override);
    _pose = _gear_pose(_spec,0,anchor,spin,orient,travel=gear_travel,geom=_geom);
    _gear_place(_pose)
    attachable(anchor,spin,orient,geom=_geom) {
        zrot(_pose[1]) right(_pose[12])
        xrot(90) {
            if (herringbone) {
                zflip_copy()
                skew(axz=-helical) 
                linear_extrude(height=thickness/2, center=false, convexity=teeth*2) {
                    rack2d(
                        circ_pitch = pitch,
                        teeth = teeth,
                        bottom = bottom,
                        pressure_angle = PA,
                        backlash = backlash,
                        clearance = clearance,
                        helical = helical,
                        profile_shift = profile_shift
                    );
                }
            } else {
                skew(axz=helical)
                linear_extrude(height=thickness, center=true, convexity=teeth*2) {
                    rack2d(
                        circ_pitch = pitch,
                        teeth = teeth,
                        bottom = bottom,
                        pressure_angle = PA,
                        backlash = backlash,
                        clearance = clearance,
                        helical = helical,
                        profile_shift = profile_shift
                    );
                }
            }
        }
        _gear_publish(_spec,_pose) children();
    }
}
function rack(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _p2="__gear_legacy_omitted__",
    _p3="__gear_legacy_omitted__", _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    teeth, thickness, backing, _named, mod, diam_pitch, circ_pitch, pitch, bottom, width, helical,
    herringbone, profile_shift, pressure_angle, backlash, clearance, anchor, spin, orient, gear_travel
) =
    let(circ_pitch=_rack_circ_pitch("rack()",pitch,circ_pitch,mod,diam_pitch))
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "rack()", [_p0,_p1,_p2,_p3], _extra,
        ["circ_pitch", "teeth", "thickness", "backing"], ["teeth", "thickness", "backing"],
        [teeth,thickness,backing], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], teeth=_gear_args[1], thickness=_gear_args[2], backing=_gear_args[3])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 3 are accepted)")
    let(
        backlash=_gear_backlash(backlash), herringbone=default(herringbone,default($parent_gear_herringbone,false)),
        profile_shift=is_undef(profile_shift)?0:profile_shift,
        gear_travel=is_undef(gear_travel)?0:gear_travel, anchor=is_undef(anchor)?CENTER:anchor,
        spin=is_undef(spin)?0:spin, orient=is_undef(orient)?UP:orient
    )
    let(
        pitch = _inherit_gear_pitch(fname="rack()",circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod),
        PA = _inherit_gear_pa(pressure_angle=pressure_angle),
        helical = _inherit_gear_helical(helical=helical,invert=true,rack=true),
        thickness = _inherit_gear_thickness(thickness=thickness)
    )
    assert(num_defined([backing,bottom,width])<=1,
               "\nspecify only one of backing, bottom, or width")
        assert(is_integer(teeth) && teeth>=1, str("\nteeth must be a positive integer; got ",teeth))
    assert(is_finite(thickness) && thickness>0, "\nthickness must be greater than zero and finite")
    assert(is_finite(PA) && PA>=0 && PA<90, str("\npressure_angle must be finite and in [0,90) degrees; got ",PA))
    assert(clearance==undef || (is_finite(clearance) && clearance>=0), "\nclearance must be nonnegative and finite")
    assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
    assert(is_finite(helical) && abs(helical)<90, str("\nhelical must be finite and strictly between -90 and 90 degrees; got ",helical))
    assert(is_bool(herringbone), "\nherringbone must be boolean")
    assert(is_finite(profile_shift), "\nprofile_shift must be finite")
    assert(is_finite(gear_travel), "\ngear_travel must be finite")
    let(
        trans_pitch = pitch / cos(helical),
        a = _adendum(circ_pitch=pitch, profile_shift=profile_shift),
        d = _dedendum(circ_pitch=pitch, clearance=clearance, profile_shift=profile_shift),
        bottom = is_def(bottom) ?
                     assert(is_finite(bottom) && bottom>d, str("\nbottom must be greater than ",d,"; got ",bottom))
                     bottom
               : is_def(width) ?
                     assert(is_finite(width) && width>a+d, str("\nwidth must be greater than ",a+d,"; got ",width))
                     width - a
               : is_def(backing) ?
                     assert(all_positive([backing]), "\nbacking must be a positive value")
                     backing+d
               : 2*d+a,  // default case
        l = teeth * trans_pitch,
        path = rack2d(
            circ_pitch = pitch,
            teeth = teeth,
            bottom = bottom,
            pressure_angle = PA,
            backlash = backlash,
            clearance = clearance,
            helical = helical,
            profile_shift = profile_shift
        ),
        vnf = herringbone
          ? sweep(path, [
                left(adj_ang_to_opp(thickness/2,helical)) *
                    back(thickness/2) * xrot(90),
                xrot(90),
                left(adj_ang_to_opp(thickness/2,helical)) *
                    fwd(thickness/2) * xrot(90),
            ], style="alt")
          : skew(axy=-helical, p=linear_sweep(path, height=thickness, anchor="origin", orient=FWD)),
        out = right(gear_travel, p=vnf),
        size = [l, thickness, 2*bottom],
        anchors = [
            named_anchor("tip",         [0,0,a],             BACK),
            named_anchor("tip-left",    [-l/2,0,a],          LEFT),
            named_anchor("tip-right",   [ l/2,0,a],          RIGHT),
            named_anchor("tip-front",   [0,-thickness/2,a],  DOWN),
            named_anchor("tip-back",    [0, thickness/2,a],  UP),
            named_anchor("root",        [0,0,-d],            BACK),
            named_anchor("root-left",   [-l/2,0,-d],         LEFT),
            named_anchor("root-right",  [ l/2,0,-d],         RIGHT),
            named_anchor("root-front",  [0,-thickness/2,-d], DOWN),
            named_anchor("root-back",   [0, thickness/2,-d], UP),
        ]
    ) reorient(anchor,spin,orient, size=size, anchors=anchors, p=out);


// Function&Module: rack2d()
// Synopsis: Creates a 2D gear rack.
// SynTags: Geom, Path
// Topics: Gears, Parts
// See Also: rack(), spur_gear(), spur_gear2d(), bevel_gear(), attach_gear()
// Usage: As a Function
//   path = rack2d(pitch=|mod=|circ_pitch=|diam_pitch=, teeth, [backing], [bottom=], [width=], [helical=], [pressure_angle=], [profile_shift=], [backlash=], [clearance=], [gear_travel=], [rounding=], [anchor=], [spin=]);
// Usage: As a Module
//   rack2d(pitch=|mod=|circ_pitch=|diam_pitch=, teeth, [backing], [bottom=], [width=], [helical=], [pressure_angle=], [profile_shift=], [backlash=], [clearance=], [gear_travel=], [rounding=], [anchor=], [spin=]) [ATTACHMENTS];
// Description:
//   Create a 2D rack, a linear bar with teeth that a gear can roll along.
//   A rack can mesh with any spur gear or helical gear that has the same `circ_pitch` and `pressure_angle`.  
//   When called as a function, returns a 2D path for the outline of the rack.
//   When called as a module, creates a 2D rack shape.
//   .
//   Specify tooth size using `pitch`, `mod`, `circ_pitch`, or `diam_pitch`, or inherit it from a parent spur gear.  
//   For a rack, `pitch=` specifies normal tooth pitch, perpendicular to the tooth lines, and `circ_pitch=` is permitted
//   for consistency and compatibility with other gears.
//   By default the rack has a backing whose height is equal to the height of the teeth.  You can specify a different backing size
//   or you can specify the total width of the rack (from the bottom of the rack to tooth tips) or the
//   bottom point of the rack, which is the distance from the pitch line to the bottom of the rack.
//   .
//   The rack appears with its pitch line on top of the x axis.  The BACK anchor refers to the tips of the teeth and the FRONT
//   anchor refers to the front of the backing.  You can use named anchors to access the roots of the teeth.
//   .
//   You can position gears directly using {{gear_dist()}}, but it may be easier to use
//   {{attach_gear()}}, which positions the gears and aligns the teeth automatically.
//   When using {{attach_gear()}} the only anchors permitted are LEFT, CENTER and RIGHT, which
//   control which end of the rack aligns to the parent gear.  
// Arguments:
//   teeth = Total number of teeth along the rack
//   backing = Distance from bottom of rack to the roots of the rack's teeth.  (Alternative to bottom or width.)  Default: height of rack teeth
//   ---
//   mod = The module of the gear (pitch diameter / teeth)
//   diam_pitch = The diametral pitch, or number of teeth per inch of pitch diameter.  The diametral pitch is a completely different thing than the pitch diameter.
//   pitch/circ_pitch = Tooth pitch perpendicular to the tooth lines.
//   bottom = Distance from rack's pitch line (the x-axis) to the bottom of the rack.  (Alternative to backing or width)
//   width = Distance from base of rack to tips of teeth (alternative to bottom and backing).
//   helical = Angle of the rack teeth away from perpendicular to its length. Inherits to mate with parent when omitted.  Default: 0
//   pressure_angle = Normal pressure angle in degrees. Inherits from the parent when omitted. Default: 20.
//   profile_shift = Profile shift factor for tooth shape.  Profile shift is not inherited. Default: 0
//   backlash = Tooth-thinning backlash along the rack pitch line. Default: $backlash.
//   clearance = Tooth-root clearance. Default: module/4.
//   gear_travel = Translate the rack along its length without moving its anchors or children.  Use {{gear_travel()}} to drive the rack and its children. Default: 0
//   rounding = If true, rack tips and valleys are slightly rounded.  Default: true
//   anchor = As a child of {{attach_gear()}} use LEFT, RIGHT or CENTER to specify end alignment.  Otherwise translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: `CENTER`
//   spin = Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
// Side Effects:
//   See {{attach_gear()}} for reference frames, units, and inheritance details.
//   Sets internal variables for gear inheritance.
//   `$gear_travel` is set to the displacement in model units of the rack resulting from {{gear_spin()}} or {{gear_travel()}} applied to the gear chain root. 
//   `$gear_travel_offset` is set to the local `gear_travel` offset in model units.
//   `$gear_travel_ratio` is set to signed linear gain: (output travel)/(input rotation) for rotational input, or (output travel)/(input travel) for travel input. 
//   `$gear_input` is set to "rotation" (degrees), "travel" (model units), or undef for an undriven chain.
//   `$gear_contact_dir` is set to the engagement direction with the parent in the current child frame, which is always BACK for 2D racks engaged to a parent.
//   `$gear_contact_angle` is set to the corresponding engagement angle, which is always 90° for racks.
//   `$gear_chain_locs` is set to a list of gear center coordinates (pitch-line origins for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_chain_axes` is set to a list of shaft-axis unit vectors (`undef` for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_rotation` is set to zero.
//   `$gear_angle_offset` is set to zero.
//   `$gear_ratio` is set to zero.
// Named Anchors:
//   "root" = At the height of the teeth, at the center of rack.
//   "root-left" = At the height of the teeth, at the left end of the rack.
//   "root-right" = At the height of the teeth, at the right end of the rack.
// Example(2D):
//   rack2d(pitch=5, 10);
// Example(2D): Called as a Function
//   path = rack2d(circ_pitch=8, teeth=8, pressure_angle=25);
//   polygon(path);
function rack2d(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _p2="__gear_legacy_omitted__",
    _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    teeth, backing, _named, mod, diam_pitch, circ_pitch, pitch, bottom, width, helical, pressure_angle,
    profile_shift, backlash, clearance, gear_travel, rounding, anchor, spin
) =
    let(circ_pitch=_rack_circ_pitch("rack2d()",pitch,circ_pitch,mod,diam_pitch))
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "rack2d()", [_p0,_p1,_p2], _extra,
        ["circ_pitch", "teeth", "backing"], ["teeth", "backing"],
        [teeth,backing], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], teeth=_gear_args[1], backing=_gear_args[2])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 2 are accepted)")
    let(
        backlash=_gear_backlash(backlash), profile_shift=is_undef(profile_shift)?0:profile_shift,
        gear_travel=is_undef(gear_travel)?0:gear_travel, rounding=is_undef(rounding)?true:rounding,
        anchor=is_undef(anchor)?CENTER:anchor, spin=is_undef(spin)?0:spin
    )
 let(
        pitch = _inherit_gear_pitch(fname="rack2d()",circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod),
        PA = _inherit_gear_pa(pressure_angle=pressure_angle),
        helical = _inherit_gear_helical(helical=helical,invert=true,rack=true),
        mod = module_value(circ_pitch=pitch)
    )
    assert(is_integer(teeth) && teeth>=1, str("\nteeth must be a positive integer; got ",teeth))
    assert(is_finite(PA) && PA>=0 && PA<90, str("\npressure_angle must be finite and in [0,90) degrees; got ",PA))
    assert(clearance==undef || (is_finite(clearance) && clearance>=0), "\nclearance must be nonnegative and finite")
    assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
    assert(is_finite(helical) && abs(helical)<90, str("\nhelical must be finite and strictly between -90 and 90 degrees; got ",helical))
    assert(is_finite(gear_travel), "\ngear_travel must be finite")
    assert(num_defined([width,backing,bottom])<=1, "\nCan define only one of width, backing and bottom")
    let(
        adendum = _adendum(circ_pitch=pitch, profile_shift=profile_shift),
        dedendum = _dedendum(circ_pitch=pitch, clearance=clearance, profile_shift=profile_shift),
        clear = default(clearance, 0.25 * mod),
        bottom = is_def(bottom) ?
                     assert(is_finite(bottom) && bottom>dedendum, str("\nbottom must be greater than ",dedendum,"; got ",bottom))
                     bottom
               : is_def(width) ?
                     assert(is_finite(width) && width>adendum+dedendum, str("\nwidth must be greater than ",adendum+dedendum,"; got ",width))
                     width - adendum
               : is_def(backing) ?
                     assert(all_positive([backing]), "\nbacking must be a positive value")
                     backing+dedendum
               : 2*dedendum+adendum  // default case
    )
    let(
        trans_pitch = pitch / cos(helical),
        trans_pa = atan(tan(PA)/cos(helical)),
        tthick = trans_pitch/PI * (PI/2 + 2*profile_shift * tan(PA)) - backlash,
        l = teeth * trans_pitch,
        ax = ang_adj_to_opp(trans_pa, adendum),
        dx = dedendum*tan(trans_pa),
        poff = tthick/2,
        tooth = [
            [-trans_pitch/2, -dedendum],
            if (rounding) each arc(n=4, r=clear, corner=[
                [-trans_pitch/2, -dedendum],
                [-poff-dx, -dedendum],
                [-poff+ax, +adendum],
            ]) else [-poff-dx, -dedendum],
            if (rounding) each arc(n=4, r=trans_pitch/16, corner=[
                [-poff-dx, -dedendum],
                [-poff+ax, +adendum],
                [+poff-ax, +adendum],
            ]) else [-poff+ax, +adendum],
            if (rounding) each arc(n=4, r=trans_pitch/16, corner=[
                [-poff+ax, +adendum],
                [+poff-ax, +adendum],
                [+poff+dx, -dedendum],
            ]) else [+poff-ax, +adendum],
            if (rounding) each arc(n=4, r=clear, corner=[
                [+poff-ax, +adendum],
                [+poff+dx, -dedendum],
                [+trans_pitch/2, -dedendum],
            ]) else [+poff+dx, -dedendum],
            [+trans_pitch/2, -dedendum],
        ],
        path2 = [
            for(m = xcopies(trans_pitch,n=teeth))
                each apply(m,tooth)
        ],
        path = right(gear_travel, p=[
            [path2[0].x, -bottom],
            each path2,
            [last(path2).x, -bottom],
        ]),
        size=[l,2*bottom],
        anchors = [
            named_anchor("root",        [   0,-dedendum,0],  BACK),
            named_anchor("root-left",   [-l/2,-dedendum,0],  LEFT),
            named_anchor("root-right",  [ l/2,-dedendum,0],  RIGHT),
        ],
        override = [
           [[0,1] , [[0,adendum]]],
           [[1,1] , [[l/2,adendum]]],
           [[-1,1] , [[-l/2,adendum]]],
        ]
    ) reorient(anchor,spin, two_d=true, size=size, anchors=anchors, override=override, p=path);
module rack2d(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _p2="__gear_legacy_omitted__",
    _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    teeth, backing, _named, mod, diam_pitch, circ_pitch, pitch, bottom, width, helical, pressure_angle,
    profile_shift, backlash, clearance, gear_travel, rounding, anchor, spin
)
    let(circ_pitch=_rack_circ_pitch("rack2d()",pitch,circ_pitch,mod,diam_pitch))
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "rack2d()", [_p0,_p1,_p2], _extra,
        ["circ_pitch", "teeth", "backing"], ["teeth", "backing"],
        [teeth,backing], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], teeth=_gear_args[1], backing=_gear_args[2])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 2 are accepted)")
 
    let(
        backlash=_gear_backlash(backlash), profile_shift=is_undef(profile_shift)?0:profile_shift,
        gear_travel=is_undef(gear_travel)?0:gear_travel, rounding=is_undef(rounding)?true:rounding,
        anchor=is_undef(anchor)?CENTER:anchor, spin=is_undef(spin)?0:spin
    )
{
    pitch = _inherit_gear_pitch(fname="rack2d()",circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod);
    PA = _inherit_gear_pa(pressure_angle=pressure_angle);
    helical = _inherit_gear_helical(helical=helical,invert=true);
    checks =
        assert(is_integer(teeth) && teeth>=1, str("\nteeth must be a positive integer; got ",teeth))
        assert(is_finite(PA) && PA>=0 && PA<90, str("\npressure_angle must be finite and in [0,90) degrees; got ",PA))
        assert(clearance==undef || (is_finite(clearance) && clearance>=0), "\nclearance must be nonnegative and finite")
        assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
        assert(is_finite(helical) && abs(helical)<90, str("\nhelical must be finite and strictly between -90 and 90 degrees; got ",helical))
        assert(is_finite(gear_travel), "\ngear_travel must be finite")
        assert(num_defined([width,backing,bottom])<=1, "\nCan define only one of width, backing and bottom");
    trans_pitch = pitch / cos(helical);
    a = _adendum(circ_pitch=pitch, profile_shift=profile_shift);
    d = _dedendum(circ_pitch=pitch, clearance=clearance, profile_shift=profile_shift);
    bottom = is_def(bottom) ?
                 assert(is_finite(bottom) && bottom>d, str("\nbottom must be greater than ",d,"; got ",bottom))
                 bottom
           : is_def(width) ?
                 assert(is_finite(width) && width>a+d, str("\nwidth must be greater than ",a+d,"; got ",width))
                 width - a
           : is_def(backing) ?
                 assert(all_positive([backing]), "\nbacking must be a positive value")
                 backing+d
           : 2*d+a;  // default case
    l = teeth * trans_pitch;
    path = rack2d(
        circ_pitch = pitch,
        teeth = teeth,
        bottom=bottom, 
        pressure_angle = PA,
        backlash = backlash,
        clearance = clearance,
        helical = helical,
        rounding=rounding, 
        profile_shift= profile_shift
    );
    size = [l, 2*bottom];
    anchors = [
        named_anchor("root",        [   0,-d,0],  BACK),
        named_anchor("root-left",   [-l/2,-d,0],  LEFT),
        named_anchor("root-right",  [ l/2,-d,0],  RIGHT),
    ];
    override = [
       [[0,1] , [[0,a]]],
       [[1,1] , [[l/2,a]]],
       [[-1,1] , [[-l/2,a]]],
    ];
    _spec = _gear_spec("rack2D",pitch/PI,teeth,PA,helical,thickness=0,
                           shift=profile_shift,clearance=default(clearance,pitch/PI/4),
                           herringbone=false,two_d=true,family_data=[l]);
    _geom = attach_geom(two_d=true, size=size, anchors=anchors, override=override);
    _pose = _gear_pose(_spec,0,anchor,spin,UP,travel=gear_travel,geom=_geom);
    _gear_place(_pose)
    attachable(anchor,spin,geom=_geom) {
        zrot(_pose[1]) right(_pose[12]) polygon(path);
        _gear_publish(_spec,_pose) children();
    }
}
/// Each cutter segment stores [radius0, point0, vector, squared_length,
/// dot(point0,vector), cross(point0,point1), half_angle0, radius1, half_angle1].
/// The tooth is the same sampled
/// profile used by spur_gear(), with a radial extension for crown root clearance.
function _crown_tool(m,np,pa,xp,clearance,extra) =
    let(tooth=_gear_tooth_profile(mod=m,teeth=np,pressure_angle=pa,
                profile_shift=xp,clearance=clearance,backlash=0,helical=0),
        raw=sort([for(p=tooth)if(p.x<=1e-10*m)[norm(p),p]],idx=0),
        half=[for(i=idx(raw))if(i==0 || raw[i][0]>raw[i-1][0]+1e-10*m)raw[i]],
        last=last(half),ra=m*(np/2+1+xp)+extra,
        points=ra>last[0]+1e-10*m?concat(half,[[ra,last[1]*ra/last[0]]]):half)
    assert(len(half)>=2,"\nThe generating pinion has no usable tooth flank; revise mate_teeth or mate_profile_shift")
    [for(i=[0:1:len(points)-2])let(a=points[i][1],b=points[i+1][1],v=b-a)
        [points[i][0],a,v,v*v,a*v,cross(a,b),atan2(-a.x,a.y),points[i+1][0],atan2(-b.x,b.y)]];

function _crown_segment(v,r,lo=0,hi) =
    let(hi=is_undef(hi)?len(v):hi,j=floor((lo+hi)/2))
    hi-lo<=1?lo:r<v[j][0]?_crown_segment(v,r,lo,j):_crown_segment(v,r,j,hi);

/// Half-angle of the actual cutter polygon at radius r and its derivative.
/// Intersect the circle with the segment; angular interpolation would change
/// the pinion profile and can leave interference even with a finely sampled loft.
function _crown_width(r,P) =
    let(v=P[5])
    r<v[0][0]?[180/P[2],0]:
    let(s=v[_crown_segment(v,r)],D=max(0,s[4]*s[4]+s[3]*(r*r-s[1]*s[1])),
        t=constrain((-s[4]+sqrt(D))/s[3],0,1),p=s[1]+t*s[2])
    [atan2(-p.x,p.y),s[5]/(r*max(1e-12*P[0]*P[0],sqrt(D)))];

/// At world polar angle t from Y+, the pinion cross-section is
/// [r*sin(t), axis_height-z]. Eliminate its rotation using the tooth-count ratio.
/// The exposed swept tooth-space boundary is the maximum over the whole orbit.
/// Work on positive orbit angles, evaluating both mirrored candidates. Within
/// each interval the cutter segment is fixed, so derivative searches need no
/// profile lookup or angle calculation. Cutter corners remain explicit probes.
/// Walk the already ordered cutter segments. Subdivide at the same uniform
/// orbit stations as before, without sorting or searching for their segments.
function _crown_cut_terms(t,r,h,k,s) =
    let(st=sin(t),ct=cos(t),rho2=h*h+r*r*st*st,
        root=is_undef(s)?1:sqrt(max(0,s[4]*s[4]+s[3]*(rho2-s[1]*s[1]))))
    [1-r*h*ct/(k*rho2),is_undef(s)?0:
        s[5]*r*r*st*ct/(k*rho2*max(1e-30,root))];

/// Derivative and its rate of change per radian for a safeguarded Newton step.
function _crown_cut_slope_pair(t,r,h,k,s,side) =
    let(st=sin(t),ct=cos(t),rr=r*r,sc=st*ct,y=h*h+rr*st*st,
        b=1-r*h*ct/(k*y),db=r*h*st/(k*y)*(1+2*rr*ct*ct/y),
        g=is_undef(s)?1:max(1e-30,s[4]*s[4]+s[3]*(y-s[1]*s[1])),
        f=is_undef(s)?0:s[5]*rr/(k*y*sqrt(g)))
    [side*b+f*sc,
     side*db+f*(ct*ct-st*st-2*rr*sc*sc/y-(is_undef(s)?0:s[3]*rr*sc*sc/g))];

function _crown_cut_stationary(lo,hi,r,h,k,s,side,n=40,t) =
    let(t=is_undef(t)?(lo+hi)/2:t,d=_crown_cut_slope_pair(t,r,h,k,s,side))
    n==0 || hi-lo<1e-10 || abs(d[0])<1e-12?t:
    let(a=d[0]>0?t:lo,b=d[0]>0?hi:t,
        candidate=d[1]==0?undef:t-d[0]/d[1]*180/PI,
        next=is_finite(candidate) && candidate>a && candidate<b?candidate:(a+b)/2)
    _crown_cut_stationary(a,b,r,h,k,s,side,n-1,next);

function _crown_segment_angle(rho,s,np) =
    is_undef(s)?180/np:
    let(D=max(0,s[4]*s[4]+s[3]*(rho*rho-s[1]*s[1])),
        u=constrain((-s[4]+sqrt(D))/s[3],0,1),p=s[1]+u*s[2])
    atan2(-p.x,p.y);

function _crown_cut_candidate(t,r,h,k,P,s,side=0) =
    let(x=r*sin(t),w=_crown_segment_angle(sqrt(h*h+x*x),s,P[2])/k,
        phase=t-atan2(x,h)/k)
    // side=0 evaluates the larger of the positive/negative orbit candidates.
    w+(side==0?abs(phase):side*phase);

function _crown_cut_piece(lo,hi,r,h,k,P,s,step) =
    let(first=floor(lo/step)+1,last=ceil(hi/step)-1,
        ts=[lo,for(j=[first:1:last])if(j*step>lo+1e-10 && j*step<hi-1e-10)j*step,hi],
        vals=[for(i=[0:len(ts)-1])
            // The segment endpoints already store their half angles.
            let(t=ts[i],corner=is_def(s) && ((i==0 && s[0]>h) || i==len(ts)-1),
                rho=corner?(i==0?s[0]:s[7]):sqrt(h*h+pow(r*sin(t),2)),
                x=sqrt(max(0,rho*rho-h*h)),
                w=corner?(i==0?s[6]:s[8]):_crown_segment_angle(rho,s,P[2]))
            w/k+abs(t-atan2(x,h)/k)],
        roots=[for(i=[0:1:len(ts)-2])
            let(eps=min(1e-8,(ts[i+1]-ts[i])/4),a=ts[i]+eps,b=ts[i+1]-eps,
                left=_crown_cut_terms(a,r,h,k,s),right=_crown_cut_terms(b,r,h,k,s))
            for(side=[-1,1])
            if(b>a && side*left[0]+left[1]>0 && side*right[0]+right[1]<0)
                _crown_cut_candidate(_crown_cut_stationary(a,b,r,h,k,s,side),r,h,k,P,s,side)])
    max(concat(vals,roots));

/// Balanced radial bounds for the fixed cutter profile. A node stores
/// [radius0, radius1, maximum_half_angle, segment_index] at a leaf, or
/// [radius0, radius1, maximum_half_angle, left_child, right_child].
function _crown_cut_tree(v,lo=0,hi) =
    let(hi=is_undef(hi)?len(v):hi)
    hi-lo==1?[v[lo][0],v[lo][7],max(v[lo][6],v[lo][8]),lo]:
    let(mid=floor((lo+hi)/2),a=_crown_cut_tree(v,lo,mid),b=_crown_cut_tree(v,mid,hi))
    [a[0],b[1],max(a[2],b[2]),a,b];

function _crown_cut_search(node,best,r,h,k,P,step,tc,ac) =
    node[1]<=h?best:
    let(xa=sqrt(max(0,node[0]*node[0]-h*h)),xb=sqrt(max(0,node[1]*node[1]-h*h)),
        a=node[0]<=h?0:asin(xa/r),b=asin(xb/r),
        aa=a==0?0:abs(a-atan2(xa,h)/k),ab=abs(b-atan2(xb,h)/k),
        bound=node[2]/k+max(aa,ab,tc>a && tc<b?ac:0))
    bound<best-1e-12 || b<=a?best:
    len(node)==4?max(best,_crown_cut_piece(a,b,r,h,k,P,P[5][node[3]],step)):
    let(left=_crown_cut_search(node[3],best,r,h,k,P,step,tc,ac))
    _crown_cut_search(node[4],left,r,h,k,P,step,tc,ac);

function _crown_cut(r,z,P,ns) =
    let(h=P[3]-z,k=P[1]/P[2],tmax=asin(sqrt(max(0,P[4]*P[4]-h*h))/r),
        // Only explicit backlash changes the nominal flank position.
        allowance=P[10],v=P[5])
    tmax<1e-9?last(v)[8]/k+allowance:
    let(step=tmax/ceil(ns/2),
        // A(t)=t-atan(r*sin(t)/h)/k is convex on the positive orbit.
        // Its only possible interior extremum is this minimum. The cutter
        // angle on a straight segment lies between its endpoint angles.
        // Together these give an upper bound for each segment's contribution.
        tc=r<=k*h?0:acos(constrain(2*k*(h*h+r*r)/(r*(h+sqrt(h*h+4*k*k*(h*h+r*r)))),0,1)),
        ac=abs(tc-atan2(r*sin(tc),h)/k),
        endphase=abs(tmax-atan2(r*sin(tmax),h)/k),
        seed=max(_crown_width(h,P)[0]/k,last(v)[8]/k+endphase,
                 tc>0 && tc<tmax?_crown_width(sqrt(h*h+pow(r*sin(tc),2)),P)[0]/k+ac:0),
        best=h<v[0][0]?max(seed,_crown_cut_piece(0,asin(sqrt(v[0][0]*v[0][0]-h*h)/r),r,h,k,P,undef,step)):seed)
    _crown_cut_search(P[18],best,r,h,k,P,step,tc,ac)+allowance;


function _crown_land(r,z,P,ns) = 2*r*sin(180/P[1]-_crown_cut(r,z,P,ns));
function _crown_tip(r,P,ns,lo,hi,n=32) =
    n==0 || hi-lo<1e-7*P[0]?lo:
    let(mid=(lo+hi)/2)
    _crown_land(r,mid,P,ns)>=P[16]
      ?_crown_tip(r,P,ns,mid,hi,n-1):_crown_tip(r,P,ns,lo,mid,n-1);

/// P = [module, crown_teeth, mate_teeth, axis_height, cutter_radius, segments,
///      inner_radius, outer_radius, root_z, nominal_tip_z, backlash_half_angle,
///      pressure_angle, profile_shift, mate_profile_shift, clearance,
///      mate_clearance, min_tip, mesh_tol, cutter_bounds].
function _crown_arguments(teeth,mate_teeth,face_width,pressure_angle,profile_shift,
                          mate_profile_shift,clearance,mate_clearance,backlash,min_tip,
                          mesh_tol,mod,circ_pitch,diam_pitch) =
    let(m=_inherit_gear_pitch("crown_gear()",circ_pitch,diam_pitch,mod)/PI,
        parent=_gear_is_circular(default($parent_gear_type,"")),
        np=default(mate_teeth,parent?$parent_gear_teeth:undef),
        pa=_inherit_gear_pa(pressure_angle),x=default(profile_shift,0),
        xp=default(mate_profile_shift,parent?$parent_gear_profile_shift:"auto"),
        cp=default(mate_clearance,parent?default($parent_gear_clearance,m/4):m/4),
        c=default(clearance,m/4),fw=default(face_width,parent?default($parent_gear_thickness,10):10),
        ba=_gear_backlash(backlash),nt=default(min_tip,.4*m),tol=default(mesh_tol,m/100))
    assert(is_int(teeth) && teeth>=4,"\nteeth must be an integer at least 4")
    assert(is_int(np) && np>=4,"\nSupply mate_teeth (an integer at least 4), or inherit it from a spur parent")
    assert(is_finite(pa) && pa>=0 && pa<90,"\npressure_angle must be at least zero and less than 90")
    assert(is_finite(x),"\nprofile_shift must be finite")
    assert(is_finite(c) && c>=0 && is_finite(cp) && cp>=0,
           "\nclearance and mate_clearance must be nonnegative and finite")
    assert(is_finite(fw) && fw>0,"\nface_width must be positive and finite")
    assert(is_finite(nt) && nt>0,"\nmin_tip must be positive and finite")
    assert(is_finite(tol) && tol>0 && tol<=m/4,"\nmesh_tol must be positive and no greater than module/4")
    assert(is_undef($gear_steps) || (is_int($gear_steps) && $gear_steps>=4),
           "\n$gear_steps must be an integer at least 4")
    let(xp=auto_profile_shift(teeth=np,pressure_angle=pa,profile_shift=xp),
        h=m*(np/2+x+xp),ra=m*(np/2+1+xp)+c,ri=m*teeth/2,
        root=m*(x-1)-c,top=m*(1+x))
    assert(1+x>0 && 1+c/m-x>0,"\nprofile_shift must leave positive addendum and dedendum")
    assert(h>0 && h-top>0,"\nThe pinion is too small for these profile shifts")
    assert(ri>sqrt(max(0,ra*ra-pow(h-top,2))),
           "\nThe generating pinion reaches across the crown axis; increase teeth or reduce mate_teeth")
    let(tool=_crown_tool(m,np,pa,xp,cp,c))
    [m,teeth,np,h,ra,tool,ri,ri+fw,root,top,
     ba/(2*ri)*180/PI,pa,x,xp,c,cp,nt,tol,_crown_cut_tree(tool)];

/// The nominal flank and minimum-tip height do not depend on mesh_tol.
/// A frame stores [radius, tip_height, ascending_flank_points, transition_height].
/// Shared radial rows and profile parameters keep the mesh indexed without merging.
/// Each profile follows the pinion-tip transition; quadratic spacing resolves the root.
function _crown_height(r,P,ns) =
    assert(_crown_land(r,P[8],P,ns)>P[16],
           "\nmin_tip leaves no tooth at the root; reduce min_tip or backlash, or revise the gear dimensions")
    let(top=_crown_land(r,P[9],P,ns)>=P[16]?P[9]:_crown_tip(r,P,ns,P[8],P[9]))
    assert(top>P[8]+1e-6*P[0],"\nmin_tip leaves no usable tooth height; reduce face_width or min_tip")
    top;

/// The extended pinion tip traces the root branch of the generated envelope.
function _crown_root_cut(r,z,P) =
    let(h=P[3]-z,k=P[1]/P[2],x=sqrt(max(0,P[4]*P[4]-h*h)),t=asin(x/r))
    last(P[5])[8]/k+abs(t-atan2(x,h)/k)+P[10];

/// Locate where the rest of the envelope overtakes the pinion-tip trace.
/// Following this moving boundary avoids a staircase of height subdivisions.
/// This is a sampling landmark, so locating it to a small fraction of mesh_tol
/// is sufficient; every generated point still uses the full nominal envelope.
function _crown_transition(r,top,P,ns,lo,hi,n=28) =
    is_undef(lo)?(_crown_cut(r,top,P,ns)<=_crown_root_cut(r,top,P)+1e-10?top:
                  _crown_transition(r,top,P,ns,P[8],top,n)):
    n==0 || hi-lo<P[17]/64?(lo+hi)/2:
    let(mid=(lo+hi)/2)
    _crown_cut(r,mid,P,ns)>_crown_root_cut(r,mid,P)+1e-10?
        _crown_transition(r,top,P,ns,lo,mid,n-1):
        _crown_transition(r,top,P,ns,mid,hi,n-1);

function _crown_sample_z(u,root,top,transition) =
    // Keep both sampling bands nonzero when the landmark reaches the tip.
    // This only selects vertex heights; it does not move the nominal surface.
    let(transition=min(transition,top-(top-root)/1024))
    u<=.5?lerp(root,transition,4*u*u):lerp(transition,top,2*u-1);

function _crown_point(r,u,top,P,ns,transition) =
    let(transition=is_undef(transition)?_crown_transition(r,top,P,ns):transition,
        z=_crown_sample_z(u,P[8],top,transition))
    cylindrical_to_xyz(r,90-180/P[1]+_crown_cut(r,z,P,ns),z);

function _crown_frame(r,us,P,ns) =
    let(top=_crown_height(r,P,ns),transition=_crown_transition(r,top,P,ns))
    [r,top,[for(u=us)_crown_point(r,u,top,P,ns,transition)],transition];

function _crown_interleave(v) =
    [for(i=idx(v))each [v[i],if(i<len(v)-1)(v[i]+v[i+1])/2]];

/// Reuse every existing vertex and tip height when probing a finer grid.
function _crown_probe_index(values,x,lo=0,hi) =
    let(hi=is_undef(hi)?len(values):hi,j=floor((lo+hi)/2))
    hi-lo<=1 ? (values[lo]==x?lo:-1) :
    x<values[j]?_crown_probe_index(values,x,lo,j):_crown_probe_index(values,x,j,hi);

function _crown_probe_grid(frames,us,P,ns,cache,cache_us) =
    let(uu=_crown_interleave(us),rr=_crown_interleave(column(frames,0)),
        cr=column(cache,0),ir=[for(r=rr)_crown_probe_index(cr,r)],
        iu=[for(u=uu)_crown_probe_index(cache_us,u)])
    [for(i=idx(rr))let(top=ir[i]<0?_crown_height(rr[i],P,ns):cache[ir[i]][1],
        transition=ir[i]<0?_crown_transition(rr[i],top,P,ns):cache[ir[i]][3])
        [rr[i],top,[for(j=idx(uu))ir[i]>=0 && iu[j]>=0?cache[ir[i]][2][iu[j]]:
                           _crown_point(rr[i],uu[j],top,P,ns,transition)],transition]];

/// The same diagonal is used for both mirrored flanks and for their probes.
/// Corners a,b,c,d run from (r0,u0) to (r1,u0), (r1,u1), (r0,u1).
function _crown_short_diagonal(a,b,c,d) = norm(d-b)<norm(a-c)+_EPSILON;

/// Measure geometric distance, rather than motion along the parameterization.
/// Near the root a flank can turn almost horizontal; comparing corresponding
/// parameter positions would over-refine a nearly straight segment there.
function _crown_edge_distance(p,a,b) =
    let(v=b-a,q=v*v)
    norm(p-(q==0?a:a+constrain((p-a)*v/q,0,1)*v));

function _crown_triangle_distance(p,a,b,c) =
    let(n=cross(b-a,c-a),nn=n*n,
        inside=nn>0 && cross(b-a,p-a)*n>=-1e-12*nn &&
                       cross(c-b,p-b)*n>=-1e-12*nn && cross(a-c,p-c)*n>=-1e-12*nn)
    inside?abs((p-a)*n)/sqrt(nn):
        min(_crown_edge_distance(p,a,b),_crown_edge_distance(p,b,c),_crown_edge_distance(p,c,a));

function _crown_patch_distance(p,a,b,c,d,short) =
    short?min(_crown_triangle_distance(p,a,b,d),_crown_triangle_distance(p,b,c,d)):
          min(_crown_triangle_distance(p,a,b,c),_crown_triangle_distance(p,a,c,d));

/// Reuse a patch's error only when both radial and height interval endpoints
/// are identical. Boundary curves and the selected triangles then also agree.
function _crown_mid_errors(fine,us,cache) =
    let(nu=len(us),
        ri=is_undef(cache)?[]:[for(i=[0:1:(len(fine)-3)/2])
            let(j=_crown_probe_index(cache[0],fine[2*i][0]))
            j>=0 && j+1<len(cache[0]) && cache[0][j+1]==fine[2*i+2][0]?j:-1],
        ui=is_undef(cache)?[]:[for(i=[0:1:nu-2])
            let(j=_crown_probe_index(cache[1],us[i]))
            j>=0 && j+1<len(cache[1]) && cache[1][j+1]==us[i+1]?j:-1])
    [for(i=[0:1:(len(fine)-3)/2])
        [for(j=[0:1:nu-2])
            is_def(cache) && ri[i]>=0 && ui[j]>=0?cache[2][ri[i]][ui[j]]:
            let(a=fine[2*i][2][2*j],b=fine[2*i+2][2][2*j],
                c=fine[2*i+2][2][2*j+2],d=fine[2*i][2][2*j+2],
                short=_crown_short_diagonal(a,b,c,d),
                r0=fine[2*i+1][2][2*j],r1=fine[2*i+1][2][2*j+2],
                u0=fine[2*i][2][2*j+1],u1=fine[2*i+2][2][2*j+1],
                // The root, tip and two radial boundaries are feature curves.
                // Interior grid lines only need to approximate the surface.
                rerr=max(j==0?_crown_edge_distance(r0,a,b):_crown_patch_distance(r0,a,b,c,d,short),
                         j==nu-2?_crown_edge_distance(r1,c,d):_crown_patch_distance(r1,a,b,c,d,short)),
                uerr=max(i==0?_crown_edge_distance(u0,a,d):_crown_patch_distance(u0,a,b,c,d,short),
                         i==(len(fine)-3)/2?_crown_edge_distance(u1,b,c):_crown_patch_distance(u1,a,b,c,d,short)),
                p=fine[2*i+1][2][2*j+1],
                center=_crown_patch_distance(p,a,b,c,d,short))
            [rerr,uerr,center]]];

/// Edge probes alone can miss curvature inside a triangle. Check both triangle
/// centroids as well. At each centroid use its height and the corresponding
/// radius on the generated flank, avoiding any dependence on parameter speed.
function _crown_center_errors(frames,us,P,ns) =
    [for(i=[0:1:len(frames)-2])
        let(f=frames[i],g=frames[i+1],rr=[lerp(f[0],g[0],1/3),lerp(f[0],g[0],2/3)])
        [for(j=[0:1:len(us)-2])
            let(a=f[2][j],b=g[2][j],c=g[2][j+1],d=f[2][j+1],
                short=_crown_short_diagonal(a,b,c,d),
                p=(short?(a+b+d):(a+c+d))/3,q=(short?(b+c+d):(a+b+c))/3,
                pp=cylindrical_to_xyz(rr[0],90-180/P[1]+_crown_cut(rr[0],p.z,P,ns),p.z),
                qq=cylindrical_to_xyz(rr[1],90-180/P[1]+_crown_cut(rr[1],q.z,P,ns),q.z))
            short?max(_crown_triangle_distance(pp,a,b,d),_crown_triangle_distance(qq,b,c,d)):
                  max(_crown_triangle_distance(pp,a,c,d),_crown_triangle_distance(qq,a,b,c))]];

/// mesh_tol is a sampled approximation target, not a certified global bound.
/// Split whole rows/columns to avoid cracks and T junctions, retaining probes
/// selected as new vertices. Refine the two directions independently when the
/// edge errors identify the direction responsible for a bad diagonal probe.
function _crown_refine(frames,us,P,ns,n=0,cache,cache_us,error_cache) =
    let(cache=is_undef(cache)?frames:cache,cache_us=is_undef(cache_us)?us:cache_us,
        fine=_crown_probe_grid(frames,us,P,ns,cache,cache_us),
        errors=_crown_mid_errors(fine,us,error_cache),tol=P[17],
        mids_ok=max([for(row=errors,e=row)max(e)])<=tol,
        centers=mids_ok?_crown_center_errors(frames,us,P,ns):[],
        center_ok=mids_ok && max(flatten(centers))<=tol,
        split_r=[for(i=idx(errors))any([for(j=idx(errors[i]))
            let(e=errors[i][j]) e[0]>tol || (e[2]>tol && e[0]>=e[1]) || (mids_ok && centers[i][j]>tol)])],
        split_u=[for(j=idx(errors[0]))any([for(i=idx(errors))
            let(e=errors[i][j]) e[1]>tol || (e[2]>tol && e[1]>=e[0]) || (mids_ok && centers[i][j]>tol)])])
    center_ok ? [frames,us,max(concat([for(row=errors,e=row)max(e)],flatten(centers))),n] :
    assert(n<12,"\nCrown mesh refinement did not converge; increase mesh_tol or report the parameter set")
    let(ir=[for(i=idx(frames))each [2*i,if(i<len(frames)-1 && split_r[i])2*i+1]],
        iu=[for(j=idx(us))each [2*j,if(j<len(us)-1 && split_u[j])2*j+1]],
        uu=_crown_interleave(us),
        next=[for(i=ir)[fine[i][0],fine[i][1],[for(j=iu)fine[i][2][j]],fine[i][3]]])
    assert(len(ir)*len(iu)<100000,"\nCrown mesh refinement is too large; increase mesh_tol")
    _crown_refine(next,[for(j=iu)uu[j]],P,ns,n+1,fine,uu,[column(frames,0),us,errors]);

function _crown_section(frame,P,na,ns) =
    let(v=frame[2],np=len(v)-1,period=360/P[1],
        b=atan2(v[0].y,v[0].x)-(90-period/2),
        refz=min(frame[1],P[12]*P[0]),refwidth=_crown_land(frame[0],refz,P,ns))
    assert(all([for(p=v)p.z>=refz || 2*p.x+1e-6*P[0]>=refwidth]),
           str("\nGenerated crown tooth has an undercut neck at radius ",frame[0],
               ". Increase teeth, reduce mate_teeth, or revise mate_profile_shift."))
    [[each v,for(p=reverse(v))[-p.x,p.y,p.z],
      for(j=[1:na-1])cylindrical_to_xyz(frame[0],90+period/2-b+2*b*j/na,P[8])],frame[1]];

/// Explicit flank connectivity makes the tested triangles and delivered mesh
/// agree exactly, including the mirror on the descending flank.
function _crown_skin(rows,N,np,nr) =
    let(nc=len(rows[0]),vertices=flatten(rows),
        toothfaces=[for(i=[0:1:len(rows)-2],j=[0:1:nr-1])each
            let(k=j%nr,a=i*nc+j,b=(i+1)*nc+j,
                c=(i+1)*nc+(j+1)%nc,d=i*nc+(j+1)%nc,
                // Mirroring reverses the order of the flank's columns.
                short=k>=np+1 && k<=2*np ?
                    !_crown_short_diagonal(vertices[d],vertices[c],vertices[b],vertices[a]) :
                    _crown_short_diagonal(vertices[a],vertices[b],vertices[c],vertices[d]))
            short?[[a,d,b],[b,d,c]]:[[a,c,b],[a,d,c]]],
        faces=[for(k=[0:N-1],f=toothfaces)[for(v=f)v+k*nr-(v%nc+k*nr>=nc?nc:0)]])
    [vertices,faces];

function _crown_build(P,slices,nsearch) =
    assert(is_int(slices) && slices>=2,"\nslices must be an integer at least 2")
    assert(is_int(nsearch) && nsearch>=8,"\nsearch_steps must be an integer at least 8")
    let(us=lerpn(0,1,9),frames=[for(r=lerpn(P[6],P[7],slices))_crown_frame(r,us,P,nsearch)],
        refined=_crown_refine(frames,us,P,nsearch),np=len(refined[1])-1,
        N=P[1],na=max(2,ceil(360/N/(2*acos(max(-1,1-P[17]/P[7]))))),
        sections=[for(f=refined[0])_crown_section(f,P,na,nsearch)],
        rotations=[for(k=[0:N-1])[cos(360*k/N),sin(360*k/N)]],
        rows=[for(s=sections)[for(q=rotations,p=s[0])
            [q.x*p.x-q.y*p.y,q.y*p.x+q.x*p.y,p.z]]],
        nr=len(sections[0][0]),nc=N*nr,
        roots=[for(k=[0:N-1])each [k*nr,k*nr+2*np+1,for(j=[2*np+2:nr-1])k*nr+j]],
        skin=_crown_skin(rows,N,np,nr))
    [skin,_wfg_tooth_cap(N,np,nr,0,true),_wfg_tooth_cap(N,np,nr,(len(rows)-1)*nc),roots,sections,
     [len(rows),np,refined[2],refined[3]]];


function _crown_body(P,data,backing,bottom,thickness) =
    let(top=max([for(s=data[4])s[1]]),root=P[8],
        bot=num_defined([backing,bottom,thickness])==0?2*root-P[9]:
            is_def(backing)?root-backing:is_def(bottom)?-bottom:top-thickness)
    assert(num_defined([backing,bottom,thickness])<=1,"\nSpecify only one of backing, bottom or thickness")
    assert(is_finite(bot) && bot<root,"\nBacking must leave positive material below the tooth roots")
    [_gear_face_body(data,root,bot),bot,top];

function _crown_geom(P,body) =
    attach_geom(r=P[7],h=body[2]-body[1],cp=[0,0,(body[1]+body[2])/2],
        override=[[CENTER,[[0,0,0],undef,undef]]],
        anchors=[named_anchor("pitchplane",[0,0,0]),named_anchor("root",[0,0,P[8]])]);


// Function&Module: crown_gear()
// Synopsis: Creates a crown gear that can mesh with a spur gear.
// SynTags: Geom, VNF
// Topics: Gears, Parts
// See Also: rack(), rack2d(), spur_gear(), spur_gear2d(), bevel_pitch_angle(), bevel_gear(), attach_gear()
// Usage: As a Module
//   crown_gear(mod=|circ_pitch=|diam_pitch=, teeth, [mate_teeth], [face_width], [backing=], [bottom=], [thickness=], [mate_profile_shift=], [mate_clearance=], [min_tip=], [mesh_tol=], [search_steps=], [pressure_angle=], [clearance=], [backlash=], [profile_shift=], [slices=], [anchor=], [spin=], [orient=], [gear_spin=]) [ATTACHMENTS];
// Usage: As a Function
//   vnf = crown_gear(mod=|circ_pitch=|diam_pitch=, teeth, [mate_teeth], [face_width], [backing=], [bottom=], [thickness=], [mate_profile_shift=], [mate_clearance=], [min_tip=], [mesh_tol=], [search_steps=], [pressure_angle=], [clearance=], [backlash=], [profile_shift=], [slices=], [anchor=], [spin=], [orient=], [gear_spin=]);
// Description:
//   Creates a crown gear, a face gear designed to mate with a (non-helical) spur gear with a specific number of teeth.
//   Specify tooth size using `mod`, `circ_pitch`, or `diam_pitch`, or inherit it from a parent gear. 
//   Supply `mate_teeth=`, or inherit it from a spur gear parent. The pinion's profile shift and root clearance
//   must match `mate_profile_shift` and `mate_clearance`. These values inherit from a spur gear parent if you don't specify them.
//   .
//   The `min_tip=` parameter sets the minimum tooth tip width to avoid sharp teeth, and
//   `mesh_tol=`, which defaults to `mod/100`, controls the mesh quality, with smaller values giving a finer mesh.
//   The `slices=` parameter sets a minimum number of radial slices, and `$gear_steps` 
//   controls the generating tooth profile.  The `search_steps` parameter controls the number of search steps used for internal
//   estimation and should usually be left at its default unless you suspect convergence issues. Normally leave `slices` and `$gear_steps` at their defaults and adjust only `mesh_tol` to adjust
//   the mesh refinement.  
//   .
//   The module `crown_gear()` gives a crown gear in the XY plane, centered on the origin, with one tooth
//   centered on the positive Y axis.  The crown gear will have the pitch circle of the teeth at Z=0 by default.
//   The inner radius of the crown teeth can be calculated with the `pitch_radius()` function, and the outer
//   radius of the teeth is `face_width=` more than that.
//   .
//   You can position gears directly using {{gear_dist()}} (treating the crown as a rack), but it may be easier to use
//   {{attach_gear()}}, which positions the gears and aligns the teeth automatically.
// Arguments:
//   teeth = Number of teeth.
//   mate_teeth = Number of teeth on the matching spur gear.  Inherits from parent if available.
//   face_width = Radial width of the toothed surface. Default: inherited from thickness of spur parent if available, 10 otherwise.
//   ---
//   mod = The module of the gear (pitch diameter / teeth)
//   diam_pitch = The diametral pitch, or number of teeth per inch of pitch diameter.  The diametral pitch is a completely different thing than the pitch diameter.
//   circ_pitch = Normal circular pitch.
//   backing = Distance from the bottom to the tooth roots; alternative to bottom or thickness. If none is given, the backing equals the full tooth height.
//   bottom = Distance from crown's pitch plane (Z=0) to the bottom of the crown gear.  (Alternative to backing or thickness)
//   thickness = Distance from base of crown gear to tips of teeth (alternative to bottom and backing).
//   pressure_angle = Normal pressure angle in degrees. Inherits from the parent when omitted. Default: 20.
//   clearance = Clearance gap at the bottom of the inter-tooth valleys.  Default: module/4
//   backlash = Gap between two meshing teeth, in the direction along the circumference of the pitch circle.  Default: $backlash
//   profile_shift = Profile shift factor x. Profile shift is not inherited. Default: 0
//   slices = Minimum number of radial sections.  Default: 10.
//   mate_profile_shift = Matching pinion profile shift, or "auto". Default: inherited from a spur parent, otherwise automatic as in spur_gear().
//   mate_clearance = Matching pinion root clearance. Default: inherited from a spur parent, otherwise module/4.
//   min_tip = Minimum width of tooth tips.  Default: 0.4*module.
//   mesh_tol = Mesh tolerance in model units.  Default: module/100
//   $gear_steps = Resolution of the generating spur gear.  Default: 16
//   search_steps = Number of search intervals used internally, at least 8. Adjust only when investigating numerical issues.  Default: 16.
//   anchor = Translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: `CENTER`
//   spin = Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
//   orient = Vector to rotate top toward, after spin.  See [orient](attachments.scad#subsection-orient).  Default: `UP`
//   gear_spin = Rotates the gear around its center by the given number of degrees without affecting any children. Use {{gear_spin()}} to drive the gear and its children.  Default: 0
// Side Effects:
//   See {{attach_gear()}} for reference frames, units, and inheritance details.
//   Sets internal variables for gear inheritance.
//   `$gear_rotation` is set to the total gear rotation resulting from {{gear_spin()}} or {{gear_travel()}} applied to a gear chain root.
//   `$gear_angle_offset` is set to the angular tooth-alignment offset in degrees, including meshing alignment and local `gear_spin`.
//   `$gear_ratio` is set to signed angular gain: (output degrees)/(input degrees) for rotational input, or (output degrees)/(input travel) for travel input in model units.
//   `$gear_input` is set to "rotation" (degrees), "travel" (model units), or undef for an undriven chain.
//   `$gear_contact_dir` is set to the nominal engagement direction with the parent in the current child frame.
//   `$gear_contact_angle` is set to the corresponding engagement angle in degrees in the current child frame.
//   `$gear_chain_locs` is set to a list of gear center coordinates (pitch-line origins for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_chain_axes` is set to a list of shaft-axis unit vectors (`undef` for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_travel` is set to zero.
//   `$gear_travel_offset` is set to zero.
//   `$gear_travel_ratio` is set to zero.
// Example:
//    crown_gear(mod=1, teeth=40, mate_teeth=17, backing=3, face_width=5, pressure_angle=20);
// Example:
//   mod=1; cteeth=40; pteeth=17; backing=3; PA=20; face=5;
//   cpr = pitch_radius(mod=mod, teeth=cteeth);
//   ppr = pitch_radius(mod=mod, teeth=pteeth);
//   crown_gear(mod=mod, teeth=cteeth, mate_teeth=pteeth, mate_profile_shift=0, backing=backing,
//             face_width=face, pressure_angle=PA);
//   back(cpr+face/2)
//     up(ppr)
//       spur_gear(mod=mod, teeth=pteeth,
//           pressure_angle=PA, thickness=face,
//           orient=BACK, gear_spin=180/pteeth,
//           profile_shift=0);
function crown_gear(
    teeth, mate_teeth, face_width, _named, mod, circ_pitch, diam_pitch,
    backing, bottom, thickness, pressure_angle, clearance, backlash, profile_shift,
    slices, anchor, spin, orient, gear_spin, mate_profile_shift, mate_clearance,
    min_tip, mesh_tol, search_steps
) =
    assert(is_undef(_named), "\nToo many positional arguments (only 3 are accepted)")
    let(P=_crown_arguments(teeth,mate_teeth,face_width,pressure_angle,profile_shift,
                          mate_profile_shift,clearance,mate_clearance,backlash,min_tip,
                          mesh_tol,mod,circ_pitch,diam_pitch),
        data=_crown_build(P,default(slices,10),default(search_steps,16)),
        body=_crown_body(P,data,backing,bottom,thickness),
        phase=default(gear_spin,0))
    assert(is_finite(phase),"\ngear_spin must be finite")
    reorient(default(anchor,CENTER),default(spin,0),default(orient,UP),geom=_crown_geom(P,body),
             p=zrot(phase,p=body[0]));
module crown_gear(
    teeth, mate_teeth, face_width, _named, mod, circ_pitch, diam_pitch,
    backing, bottom, thickness, pressure_angle, clearance, backlash, profile_shift,
    slices, anchor, spin, orient, gear_spin, mate_profile_shift, mate_clearance,
    min_tip, mesh_tol, search_steps
)
    assert(is_undef(_named), "\nToo many positional arguments (only 3 are accepted)")
    let(anchor=default(anchor,CENTER),spin=default(spin,0),orient=default(orient,UP),gear_spin=default(gear_spin,0))
{
    P=_crown_arguments(teeth,mate_teeth,face_width,pressure_angle,profile_shift,
                       mate_profile_shift,clearance,mate_clearance,backlash,min_tip,
                       mesh_tol,mod,circ_pitch,diam_pitch);
    data=_crown_build(P,default(slices,10),default(search_steps,16));
    body=_crown_body(P,data,backing,bottom,thickness);
    _geom=_crown_geom(P,body);
    _spec=_gear_spec("crown",P[0],P[1],P[11],thickness=body[2]-body[1],shift=P[12],
                     clearance=P[14],family_data=[P[7]-P[6],P[2],P[13],P[15],body[1],body[2]]);
    _pose=_gear_pose(_spec,gear_spin,anchor,spin,orient,geom=_geom);
    assert(is_finite(gear_spin),"\ngear_spin must be finite");
    _gear_place(_pose)
    attachable(anchor,spin,orient,geom=_geom) {
        zrot(_pose[1])vnf_polyhedron(body[0],convexity=12);
        _gear_publish(_spec,_pose)children();
    }
}


/// The current bevel loft uses the actual-count planar spur profile, not a
/// virtual back-cone profile. Its shift estimate must use that same count.
/// Keep automatic selection independent of per-member backlash, clearance,
/// backing and tessellation so separately constructed mates agree exactly.
function _bevel_min_profile_shift(teeth,pa) = 1-teeth*pow(sin(pa),2)/2;
/// Full-height nominal tip chord in units of module, before backlash.
/// A negative result means the involute flanks have crossed below the tip.
function _bevel_tip_land(teeth,pa,x) =
    let(r=teeth/2, rb=r*cos(pa), ra=r+1+x)
    ra<=rb || ra<=0 ? -1 :
    let(aa=acos(rb/ra), half=(PI/2+2*x*tan(pa))/(2*r)+_invol(pa)-_invol(aa))
    2*ra*sin(half*180/PI);
/// Preserve a pre-existing narrow tip at zero shift; correction must not
/// worsen it. Otherwise retain at least 0.2 module of nominal top land.
function _bevel_shift_tip_ok(teeth,pa,x) =
    _bevel_tip_land(teeth,pa,x)>=min(0.2,max(0,_bevel_tip_land(teeth,pa,0)))-1e-12;
function _bevel_pair_tip_ok(small,large,pa,x) =
    _bevel_shift_tip_ok(small,pa,x) && _bevel_shift_tip_ok(large,pa,-x);
/// The admissible positive correction starts at zero. Search its first
/// tip-width boundary only after the undercut allowance has bounded it.
function _bevel_tip_shift_limit(small,large,pa,lo,hi,n=40) =
    n==0 ? lo :
    let(mid=(lo+hi)/2)
    _bevel_pair_tip_ok(small,large,pa,mid)
      ? _bevel_tip_shift_limit(small,large,pa,mid,hi,n-1)
      : _bevel_tip_shift_limit(small,large,pa,lo,mid,n-1);
function _bevel_auto_profile_shift(teeth,mate_teeth,pa) =
    teeth==mate_teeth ? 0 :
    let(small=min(teeth,mate_teeth),large=max(teeth,mate_teeth),
        need=max(0,_bevel_min_profile_shift(small,pa)),
        room=max(0,-_bevel_min_profile_shift(large,pa)),
        requested=min(need,room),
        amount=requested==0 || !_bevel_pair_tip_ok(small,large,pa,0) ? 0 :
               _bevel_pair_tip_ok(small,large,pa,requested) ? requested :
               _bevel_tip_shift_limit(small,large,pa,0,requested))
    teeth<mate_teeth ? amount : -amount;
function _bevel_resolve_profile_shift(teeth,mate_teeth,pa,profile_shift) =
    assert(all_integer([teeth,mate_teeth]) && min(teeth,mate_teeth)>=3,
           "\nBevel teeth and mate_teeth must be integers at least 3")
    assert(is_finite(pa) && pa>=0 && pa<90,
           "\nBevel pressure_angle must be at least zero and less than 90 degrees")
    assert(is_undef(profile_shift) || profile_shift=="auto" || is_finite(profile_shift),
           "\nBevel profile_shift must be a finite number or \"auto\"")
    let(parent=$parent_gear_type=="bevel" && !is_undef($_gear_parent_spec),
        selected=is_undef(profile_shift) && parent ? -$_gear_parent_spec[6] : default(profile_shift,"auto"))
    selected=="auto" ? _bevel_auto_profile_shift(teeth,mate_teeth,pa) : selected;
function _bevel_check_profile_shift(teeth,pa,x,m,clearance,backlash) =
    assert(is_finite(clearance) && clearance>=0,"\nBevel clearance must be nonnegative and finite")
    assert(is_finite(backlash) && backlash>=0,"\nBevel backlash must be nonnegative and finite")
    assert(1+x>0 && 1-x+clearance/m>0 && teeth/2-1+x-clearance/m>0,
           "\nBevel profile_shift/clearance must leave positive addendum, dedendum and root radius")
    assert(PI/2+2*x*tan(pa)-backlash/m>0 && PI/2-2*x*tan(pa)>0,
           "\nBevel profile_shift/backlash removes a tooth or closes its pitch-circle space")
    assert(x==0 || _bevel_shift_tip_ok(teeth,pa,x),
           "\nBevel profile_shift leaves insufficient nominal tip land; reduce the correction")
    true;


// Function&Module: bevel_gear()
// Synopsis: Creates a straight, zerol, or spiral bevel gear.
// SynTags: Geom, VNF
// Topics: Gears, Parts
// See Also: rack(), rack2d(), spur_gear(), spur_gear2d(), bevel_pitch_angle(), bevel_gear(), attach_gear()
// Usage: As a Module
//    bevel_gear([mod=|circ_pitch=|diam_pitch=], teeth, mate_teeth, [shaft_angle|drive_angle=], [backing=], [bottom=], [thickness=], [cone_backing=], [face_width=], [shaft_diam=], [pressure_angle=], [clearance=], [profile_shift=], [backlash=], [spiral=], [cutter_radius=], [slices=], [gear_spin=], [anchor=], [spin=], [orient=], [left_handed=|right_handed=]) [ATTACHMENTS];
// Usage: As a Function
//    vnf = bevel_gear([mod=|circ_pitch=|diam_pitch=], teeth, mate_teeth, [shaft_angle|drive_angle=], [backing=], [bottom=], [thickness=], [cone_backing=], [face_width=], [pressure_angle=], [clearance=], [profile_shift=], [backlash=], [spiral=], [cutter_radius=], [slices=], [gear_spin=], [anchor=], [spin=], [orient=], [left_handed=|right_handed=]);
// Description:
//   Creates a spiral, zerol, or straight bevel gear.  In straight bevel gear sets, when each tooth
//   engages it impacts the corresponding tooth.  The abrupt tooth engagement causes impact stress
//   which makes them more prone to breakage.  Spiral bevel gears have teeth formed along spirals so
//   they engage more gradually, resulting in a less abrupt transfer of force, so they are quieter
//   in operation and less likely to break.
//   .
//   Bevel gears are designed as mated pairs to work together at a chosen shaft angle.  You therefore
//   must specify both the number of teeth on the gear and the number of teeth on its mating gear.
//   Additional requirements for bevel gears to mesh are that they share the same
//   tooth size and the same pressure angle and they must be of opposite handedness.
//   Specify tooth size using `mod`, `circ_pitch`, or `diam_pitch`, or inherit it from a parent bevel gear. 
//   The pressure angle controls how much the teeth bulge at their
//   sides and is almost always 20° for standard bevel gears.  The ratio of `teeth` for two meshing gears
//   gives how many times one will make a full
//   revolution when the other makes one full revolution.  If the two numbers are coprime (i.e.
//   are not both divisible by the same number greater than 1), then every tooth on one gear will meet
//   every tooth on the other, for more even wear.  So relatively prime numbers of teeth are good.
//   .
//   The gear appears centered on the origin, with one tooth
//   centered on the Y+ axis.  The base of the pitch cone (the "pitchbase") will lie in the XY plane.
//   To manually mate two gears you must position them so that their pitch bases are tangent, they are rotated
//   to the specified shaft angle, and the apexes of the pitch cones coincide.  The "apex" anchor
//   can make it easier to align two gears.  
//   . 
//   By default backing will be added to ensure
//   that the center of the gear (where there are no teeth) is at least half the face width in thickness.
//   You can change this using the `backing`, `thickness` or `bottom` parameters.  The backing appears with
//   a conical shape, extended the sloped edges of the teeth.  You can set `cone_backing=false` if your application
//   requires cylindrical backing.
//   .
//   By default profile shifting applies automatically to reduce the undercut of small gears.
//   The smaller gear receives a positive shift and its mate the opposite shift, which leave the
//   mounting geometry unchanged.  If both gears are small then the profile shift is limited
//   to avoid introducing undercut in the mating gear.  
//   Set `profile_shift=0` to disable automatic shifting, or specify your own shift value  
//   for manual adjustment.  In this case, be sure to give the mating gear the matching negative
//   shift.
//   .
//   You can position bevel gears directly by aligning their pitch-cone apexes, but it may be easier
//   to use {{attach_gear()}}, which positions the gears and aligns the teeth automatically.
//   A bevel gear child inherits a mating design: teeth and mate_teeth are interchanged, handedness
//   is reversed, the profile shift is negated, and shaft angle, face width, spiral, and cutter settings are shared.
// Arguments:
//   teeth = Number of teeth on this gear. When omitted, inherits mate_teeth from a bevel parent. 
//   mate_teeth = Design tooth count of the matching gear. When omitted, inherits teeth from a bevel parent.
//   shaft_angle/drive_angle = Angle between the shafts of the two gears. Default: inherited from a bevel parent if available, 90 otherwise.
//   ---
//   mod = The module of the gear (pitch diameter / teeth)
//   diam_pitch = The diametral pitch, or number of teeth per inch of pitch diameter.  The diametral pitch is a completely different thing than the pitch diameter.
//   circ_pitch = Normal circular pitch.
//   backing = Distance from bottom of bevel gear to bottom corner of teeth (alternative to bottom or thickness). When none is specified, add enough backing to make the center at least half the face width thick, or use zero if already thick enough.
//   bottom = Distance from bevel gear's pitch base to the bottom of the bevel gear.  (Alternative to backing or thickness)
//   thickness = Thickness of bevel gear at the center, where there are no teeth.  (Alternative to backing or bottom). 
//   cone_backing = If true backing extends conical shape of the gear; otherwise backing is an attached cylinder.  Default: true
//   face_width = Width of teeth along the cone. Inherits face_width from a bevel parent, otherwise parent thickness when available. Default: the smaller of one third the cone distance and 10*module.
//   shaft_diam = Diameter of the hole in the center, or zero for no hole.  (Module only.)  Default: 0
//   pressure_angle = Normal pressure angle in degrees. Inherits from the parent when omitted. Default: 20.
//   clearance = Clearance gap at the bottom of the inter-tooth valleys.  Default: module/4
//   profile_shift = Signed profile shift coefficient for this gear, or "auto". An omitted value inherits the negative of a bevel parent's shift. Default: "auto".
//   backlash = Gap between two meshing teeth, in the direction along the circumference of the pitch circle.  Default: $backlash
//   spiral = The base angle for spiral teeth. If zero the teeth will be zerol or straight. Default: inherited from a bevel parent if available, 35 otherwise.
//   cutter_radius = Radius of the spiral arc. Zero selects the straight-tooth approximation. Default: inherited from a bevel parent if available, 2*face_width/cos(spiral) otherwise.
//   right_handed = Select right-hand teeth when true, or left handed when false.  Default: reverse the parent's handedness, or left-handed if no parent bevel gear exists.
//   left_handed = Select left-hand teeth when true and right-hand teeth when false. Default: reverse the parent's handedness, or left-handed if no parent bevel gear exists.
//   slices = Number of vertical layers to divide gear into.  Useful for refining gears with `spiral`.  Default: 5
//   gear_spin = Rotates the gear around its center by the given number of degrees without affecting any children. Use {{gear_spin()}} to drive the gear and its children.  Default: 0
//   anchor = For a child of {{attach_gear()}} must be set to the default value.  Otherwise, translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: "pitchbase"
//   spin = Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
//   orient = Vector to rotate top toward, after spin.  See [orient](attachments.scad#subsection-orient).  Default: `UP`
// Side Effects:
//   See {{attach_gear()}} for reference frames, units, and inheritance details.
//   Sets internal variables for gear inheritance.
//   `$gear_rotation` is set to the total gear rotation resulting from {{gear_spin()}} or {{gear_travel()}} applied to the gear chain root.
//   `$gear_angle_offset` is set to the angular tooth-alignment offset in degrees, including meshing alignment and local `gear_spin`.
//   `$gear_ratio` is set to signed angular gain: (output degrees)/(input degrees) for rotational input, or (output degrees)/(input travel) for travel input in model units.
//   `$gear_input` is set to "rotation" (degrees), "travel" (model units), or undef for an undriven chain.
//   `$gear_contact_dir` is set to the nominal engagement direction with the parent in the current child frame.
//   `$gear_contact_angle` is set to the corresponding engagement angle in degrees in the current child frame.
//   `$gear_chain_locs` is set to a list of gear center coordinates (pitch-line origins for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_chain_axes` is set to a list of shaft-axis unit vectors (`undef` for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_travel` is set to zero.
//   `$gear_travel_offset` is set to zero.
//   `$gear_travel_ratio` is set to zero.
// Named Anchors:
//   "pitchbase" = With the base of the pitch cone in the XY plane, centered at the origin.  This is the natural height for the gear, and the default anchor.
//   "apex" = At the pitch cone apex for the bevel gear.
//   "flattop" = At the top of the flat top of the bevel gear.
// Example(NoAxes): Bevel Gear with zerol teeth
//   bevel_gear(
//       circ_pitch=5, teeth=36, mate_teeth=36,
//       shaft_diam=5, spiral=0
//   );
// Example(NoAxes): Spiral Beveled Gear and Pinion.  Conical backing added to the yellow gear to prevents it from being thin.
//   t1 = 16; t2 = 28;
//   color("lightblue")bevel_gear(
//       circ_pitch=5, teeth=t1, mate_teeth=t2,
//       slices=12, anchor="apex", orient=FWD
//   );
//   bevel_gear(
//       circ_pitch=5, teeth=t2, mate_teeth=t1, right_handed=true,
//       slices=12, anchor="apex", backing=3, spin=180/t2
//   );
// Example(Anim,Med,Frames=8,FrameMS=30,VPR=[64.00,0.00,26.50],VPD=125.55,VPT=[1.49,2.80,-2.57],NoAxes): Manual Spacing of Pinion and Gear.  Here conical backing has been turned off.  
//   $fn=56;
//   t1 = 14; t2 = 28; circ_pitch=5;
//   color("lightblue")back(pitch_radius(circ_pitch=circ_pitch, teeth=t2)) {
//     yrot($t*360/t1)
//     bevel_gear(
//       circ_pitch=circ_pitch, teeth=t1, mate_teeth=t2, shaft_diam=5,
//       slices=12, orient=FWD
//     );
//   }
//   down(pitch_radius(circ_pitch=circ_pitch, teeth=t1)) {
//     zrot($t*360/t2)
//     bevel_gear(
//       circ_pitch=circ_pitch, teeth=t2, mate_teeth=t1, right_handed=true,
//       shaft_diam=5, slices=12, backing=3, spin=180/t2, cone_backing=false
//     );
//   }
// Example(NoAxes,VPT=[-12.7062,12.914,17.7517],VPR=[71.1,0,35.5],VPD=213.382): Placing bevel gears onto a frame using the `bottom=` parameter to get the correct position, and with holes cut in the frame for the shafts.  
//   t1=17; t2=29; mod=2; bot=4; wall=2; shaft=5;
//   r1 = pitch_radius(mod=mod, teeth=t1);
//   r2 = pitch_radius(mod=mod, teeth=t2);
//   difference(){
//     move([0,bot,-bot]){
//        cuboid([60,40,wall], anchor=TOP+BACK);
//        down(wall)cuboid([60,wall,70], anchor=BOT+FWD);
//     }
//     up(r2) ycyl(d=shaft, l=100);
//     fwd(r1) zcyl(d=shaft, l=100);
//   }  
//   fwd(r1) color("lightblue")
//     bevel_gear(mod=mod, teeth=t1,mate_teeth=t2, bottom=bot, shaft_diam=shaft, slices=12);
//   up(r2) color("orange")
//     bevel_gear(mod=mod, teeth=t2,mate_teeth=t1, bottom=bot, right_handed=true, orient=FWD, shaft_diam=shaft, slices=12);
// Example(NoAxes,VPT=[24.4306,-9.20912,-29.3331],VPD=292.705,VPR=[71.8,0,62.5]): Bevel gears at a non right angle, positioned by aligning the pitch cone apexes.  
//   ang=65;
//   bevel_gear(mod=3,teeth=35,mate_teeth=15,shaft_angle=ang,spiral=0,backing=5,anchor="apex")   
//     cyl(h=48,d=3,$fn=16,anchor=BOT);
//   color("lightblue")
//   xrot(ang)
//     bevel_gear(mod=3,teeth=15,mate_teeth=35,shaft_angle=ang,spiral=0,right_handed=true,anchor="apex")
//       cyl(h=65,d=3,$fn=16,anchor=BOT);
// Example(NoAxes,VPT=[-6.28233,3.60349,15.6594],VPR=[71.1,0,52.1],VPD=213.382): Non-right angled bevel gear pair positioned in a frame, with holes cut in the frame for the shafts.  When rotating a gear to its appropriate angle, you must rotate around an axis tangent to the gear's pitch base, **not** the gear center.  This is accomplished by shifting the gear by its pitch radius before applying the rotation.    
//   angle = 60;
//   t1=17; t2=29; mod=2; bot=4; wall=2; shaft=5;
//   r1 = pitch_radius(mod=mod, teeth=t1);
//   r2 = pitch_radius(mod=mod, teeth=t2);
//   difference(){
//     move(bot*[0, 1/tan(90-angle/2),-1])
//       rot(90)xrot(90)
//       linear_extrude(height=60,center=true,convexity=5)
//       offset_stroke([[-40,0],[0,0], polar_to_xy(60,angle)], width=[-wall,0]);
//     move(r2*[0,cos(angle),sin(angle)])
//       xrot(angle)zcyl(d=shaft, l=50);
//     fwd(r1)
//       zcyl(d=shaft, l=50);
//   }
//   fwd(r1) color("lightblue")
//     bevel_gear(mod=mod, teeth=t1,mate_teeth=t2, bottom=bot, shaft_angle=angle, shaft_diam=shaft, slices=12);
//   xrot(angle) back(r2) color("orange")
//     bevel_gear(mod=mod, teeth=t2,mate_teeth=t1, bottom=bot, shaft_angle=angle, shaft_diam=shaft, right_handed=true, slices=12);
// Example(NoAxes,VPT=[-0.482968,-0.51139,-4.48142],VPR=[69.7,0,40.9],VPD=263.435): At this extreme 135° angle the yellow gear has internal teeth.  This is a rare configuration.  
//   ang=135;
//   bevel_gear(mod=3,teeth=35,mate_teeth=15,shaft_angle=ang);   
//   color("lightblue")
//     back(pitch_radius(mod=3,teeth=35)+pitch_radius(mod=3,teeth=15))
//     xrot(ang,cp=[0,-pitch_radius(mod=3,teeth=15),0])
//         bevel_gear(mod=3,teeth=15,mate_teeth=35,shaft_angle=ang,right_handed=true);
function bevel_gear(
    teeth, mate_teeth, shaft_angle, _named, mod, circ_pitch, diam_pitch, backing, bottom, thickness,
    cone_backing, face_width, pressure_angle, clearance, backlash, spiral, cutter_radius,
    right_handed, slices, gear_spin, anchor, spin, orient, _return_anchors, left_handed, drive_angle, profile_shift
) =
    assert(is_undef(_named), "\nToo many positional arguments (only 3 are accepted)")
    let(bevel_parent=$parent_gear_type=="bevel" && !is_undef($_gear_parent_spec),
        old=bevel_parent?$_gear_parent_spec[16]:undef,
        teeth=default(teeth,bevel_parent?old[0]:undef),
        mate_teeth=default(mate_teeth,bevel_parent?$parent_gear_teeth:undef),
        shaft_angle=num_defined([shaft_angle,drive_angle])==0 && bevel_parent ? old[1] :
                    _gear_shaft_angle(shaft_angle,drive_angle),
        face_width=default(face_width,bevel_parent?old[2]:undef),
        cutter_radius=default(cutter_radius,bevel_parent?old[4]:undef),
        backlash=_gear_backlash(backlash),
        spiral=default(spiral,bevel_parent?old[3]:35),
        right_handed=!_gear_left_handed(left_handed,right_handed,bevel_parent?!old[5]:true),
        slices=default(slices,5),
        cone_backing=default(cone_backing,true),
        anchor=default(anchor,"pitchbase"),
        spin=default(spin,0),
        gear_spin=default(gear_spin,0),
        orient=default(orient,UP),
        _return_anchors=default(_return_anchors,false))
    let(pressure_angle=_inherit_gear_pa(pressure_angle))
 assert(all_integer([teeth,mate_teeth]) && teeth>=3 && mate_teeth>=3, "\nMust give teeth and mate_teeth, integers greater than or equal to 3")
    assert(all_nonnegative([spiral]), "\nspiral must be nonnegative")
    assert(is_undef(cutter_radius) || all_nonnegative([cutter_radius]), "\ncutter_radius must be nonnegative")
    assert(is_finite(shaft_angle) && shaft_angle>0 && shaft_angle<180,"\nshaft_angle must be strictly between 0 and 180")  
    let(
        circ_pitch = _inherit_gear_pitch(fname="bevel_gear()",circ_pitch=circ_pitch, diam_pitch=diam_pitch, mod=mod),
        PA = _inherit_gear_pa(pressure_angle=pressure_angle),
        ps = _bevel_resolve_profile_shift(teeth,mate_teeth,PA,profile_shift),
        spiral = _inherit_gear_helical(helical=spiral),
        slices = cutter_radius==0? 1 : slices,
        pitch_angle = bevel_pitch_angle(teeth,mate_teeth,shaft_angle),
        pr = pitch_radius(circ_pitch=circ_pitch, teeth=teeth),
        rr = assert(_bevel_check_profile_shift(teeth,PA,ps,circ_pitch/PI,
                         default(clearance,circ_pitch/(4*PI)),backlash))
             _root_radius_basic(circ_pitch=circ_pitch, teeth=teeth, clearance=clearance, profile_shift=ps),
        pitchoff = (pr-rr) * sin(pitch_angle),
        ocone_rad = pr / sin(pitch_angle),
        apex_height = pr * cos(pitch_angle) / sin(pitch_angle),
        default_face_width = min(ocone_rad/3, 10*module_value(circ_pitch=circ_pitch)),
        face_width = _inherit_gear_thickness(thickness=face_width,dflt=default_face_width),
        icone_rad = ocone_rad - face_width,
        
        cutter_radius = is_undef(cutter_radius) ? face_width * 2 / cos(spiral)
                      : cutter_radius==0? face_width*100
                      : cutter_radius,
        midpr = (icone_rad + ocone_rad) / 2,
        radcp = [0, midpr] + polar_to_xy(cutter_radius, 180+spiral),
        angC1 = law_of_cosines(a=cutter_radius, b=norm(radcp), c=ocone_rad),
        angC2 = law_of_cosines(a=cutter_radius, b=norm(radcp), c=icone_rad),
        radcpang = v_theta(radcp),
        sang = radcpang - (180-angC1),
        eang = radcpang - (180-angC2),
        profile = reverse(_gear_tooth_profile(
            circ_pitch = circ_pitch,
            teeth = teeth,
            pressure_angle = PA,
            clearance = clearance,
            backlash = backlash,
            profile_shift = ps,
            center = true
        )),
        verts1 = [
            for (v = lerpn(0,1,slices+1)) let(
                p = radcp + polar_to_xy(cutter_radius, lerp(sang,eang,v)),
                ang = v_theta(p)-90,
                dist = norm(p)
            ) [
                let(
                    u = dist / ocone_rad,
                    m = up((1-u) * apex_height) *
                        up(pitchoff) *
                        zrot(ang/sin(pitch_angle)) *
                        back(u * pr) *
                        xrot(pitch_angle) *
                        scale(u)
                )
                for (tooth=[0:1:teeth-1])
                each apply(xflip() * zrot(360*tooth/teeth) * m, path3d(profile))
            ]
        ],
        botz = verts1[0][0].z,      // bottom of center
        topz = last(verts1)[0].z,   // top of center
        ctr_thickness = topz - botz,  
        vertices = [for (x=verts1) reverse(x)],
        sides_vnf = vnf_vertex_array(vertices, caps=false, col_wrap=true, reverse=true),
        top_verts = last(vertices),
        bot_verts = vertices[0],
        gear_pts = len(top_verts),
        face_pts = gear_pts / teeth,
        minbacking = -min(0,ctr_thickness),  
        backing = is_def(backing) ?
                      assert(all_nonnegative([backing]), "\nbacking must be a non-negative value")
                      assert(ctr_thickness>0 || backing>0, "\ninternal gears require backing>0")
                      backing-min(0,ctr_thickness)
                : is_def(thickness) ?
                      let(thick_OK=is_finite(thickness) && (thickness>abs(ctr_thickness) || (thickness==ctr_thickness && ctr_thickness>0)))
                      assert(thick_OK, str("\n", "thickness is invalid or too small for teeth; thickness must be larger than ",abs(ctr_thickness)))
                      thickness-ctr_thickness
                : is_def(bottom)?
                    assert(is_finite(bottom) && bottom-pitchoff+botz>minbacking,
                           str("\nbottom is too small for these teeth; it must exceed ",minbacking+pitchoff-botz))
                    bottom-pitchoff+botz
                : ctr_thickness>face_width/2 ? 0
                : -ctr_thickness+face_width/2,
        cpz = (topz + botz - backing) / 2,
        teeth_top_faces =[
            // Join opposing flanks only while their boundary indices are distinct.
            // Odd boundaries finish with one triangle; even boundaries with a quad.
            for (i=[0:1:teeth-1], j=[0:1:ceil(face_pts/2)-2])
                let(lo=i*face_pts+j, hi=(i+1)*face_pts-j-1)
                each [
                    [lo, hi, hi-1],
                    if (hi-1>lo+1) [lo, hi-1, lo+1]
                ]
        ],
        flat_top_faces = [    
            for (i=[0:1:teeth-1]) each [
                [gear_pts, (i+1)*face_pts-1, i*face_pts],
                [gear_pts, ((i+1)%teeth)*face_pts, (i+1)*face_pts-1]
            ]
        ],
        backing_vert = backing==0? []
                     : !cone_backing ? down(backing,[for(i=[0:1:teeth-1]) each( [bot_verts[i*face_pts], bot_verts[(i+1)*face_pts-1]])])
                     : let(
                           factor = tan(pitch_angle-90)*backing
                       )
                       [for(i=[0:1:teeth-1]) let(
                           A = bot_verts[i*face_pts],
                           B = bot_verts[(i+1)*face_pts-1],
                           adjA = point3d(factor*unit(point2d(A)),-backing),
                           adjB = point3d(factor*unit(point2d(B)),-backing)
                       )
                       each [ A+adjA, B+adjB]],
        shift = len(bot_verts),
        backing_bot_faces = backing==0? flat_top_faces
                          :[for (i=idx(backing_vert))
                               [shift+len(backing_vert), shift+(i+1)%len(backing_vert),shift+i]
                            ],
        backing_side_faces = backing==0 ? []
                         : [
                             for (i=[0:1:teeth-1]) 
                               each [
                                     [shift+2*i,shift+(2*i+1),(i+1)*face_pts-1],
                                     [shift+2*i+1,shift+2*((i+1)%teeth), ((i+1)%teeth)*face_pts],
                                     [(i+1)*face_pts-1, i*face_pts, shift+2*i],
                                     [((i+1)%teeth)*face_pts, (i+1)*face_pts-1, shift+2*i+1]
                               ]              
                           ],
        vnf1 = vnf_join([
            [
                [each top_verts, [0,0,top_verts[0].z]],
                concat(teeth_top_faces, flat_top_faces)
            ],
            [
                [each bot_verts,each backing_vert, [0,0,bot_verts[0].z-backing]   ],
                [for (x=concat(teeth_top_faces,backing_bot_faces,backing_side_faces)) reverse(x)]
            ],
            sides_vnf
        ]),
        lvnf = right_handed? vnf1 : xflip(p=vnf1),
        vnf = zrot(gear_spin,down(cpz, p=lvnf)),
        anchors = [
            named_anchor("pitchbase", [0,0,pitchoff-cpz]),
            named_anchor("flattop", [0,0,topz-cpz]),
            named_anchor("apex", [0,0,pitchoff-cpz+apex_height])
        ],
        final_vnf = reorient(anchor,spin,orient, vnf=vnf, extent=true, anchors=anchors, p=vnf)
    )
    _return_anchors==false ? final_vnf
                        : [final_vnf, anchors, ctr_thickness+backing];
module bevel_gear(
    teeth, mate_teeth, shaft_angle, _named, mod, circ_pitch, diam_pitch, backing, bottom, thickness,
    cone_backing, face_width, shaft_diam, pressure_angle, clearance, backlash, spiral, cutter_radius,
    right_handed, slices, gear_spin, anchor, spin, orient, left_handed, drive_angle, profile_shift
) {
    assert(is_undef(_named), "\nToo many positional arguments (only 3 are accepted)");
    bevel_parent=$parent_gear_type=="bevel" && !is_undef($_gear_parent_spec);
    old=bevel_parent?$_gear_parent_spec[16]:undef;
    // Construction inheritance describes a mate, independently of placement/motion.
    teeth=default(teeth,bevel_parent?old[0]:undef);
    mate_teeth=default(mate_teeth,bevel_parent?$parent_gear_teeth:undef);
    sa=num_defined([shaft_angle,drive_angle])==0 && bevel_parent ? old[1] :
        _gear_shaft_angle(shaft_angle,drive_angle);
    pa=_inherit_gear_pa(pressure_angle);
    cp=_inherit_gear_pitch("bevel_gear()",circ_pitch,diam_pitch,mod);
    m=cp/PI;
    ps=_bevel_resolve_profile_shift(teeth,mate_teeth,pa,profile_shift);
    assert(all_integer([teeth,mate_teeth]) && teeth>=3 && mate_teeth>=3,
           "\nMust give teeth and mate_teeth, integers greater than or equal to 3");
    pang=bevel_pitch_angle(teeth,mate_teeth,sa);
    cone=(m*teeth/2)/sin(pang);
    fw=default(face_width,bevel_parent?old[2]:default($parent_gear_thickness,min(cone/3,10*m)));
    spir=default(spiral,bevel_parent?old[3]:35);
    cut=default(cutter_radius,bevel_parent?old[4]:2*fw/cos(spir));
    lh=_gear_left_handed(left_handed,right_handed,bevel_parent?!old[5]:true);
    anchor=default(anchor,"pitchbase"); spin=default(spin,0); orient=default(orient,UP);
    phase=default(gear_spin,0); bore=default(shaft_diam,0);
    assert(is_finite(fw) && fw>0 && fw<cone,
           str("\nface_width must be greater than zero and less than cone distance ",cone,"; got ",fw));
    assert(is_finite(spir) && spir>=0 && spir<90,"\nspiral must be in [0,90) degrees");
    assert(is_finite(bore) && bore>=0,"\nshaft_diam must be nonnegative and finite");
    data=bevel_gear(circ_pitch=cp,teeth=teeth,mate_teeth=mate_teeth,shaft_angle=sa,
        bottom=bottom,thickness=thickness,backing=backing,cone_backing=default(cone_backing,true),
        face_width=fw,pressure_angle=pa,clearance=clearance,backlash=_gear_backlash(backlash),
        cutter_radius=cut,spiral=spir,left_handed=lh,slices=default(slices,5),
        anchor=CENTER,gear_spin=0,_return_anchors=true,profile_shift=ps);
    vnf=data[0]; anchors=data[1]; body_height=data[2];
    _spec=_gear_spec("bevel",m,teeth,pa,thickness=body_height,shift=ps,clearance=default(clearance,m/4),
        family_data=[mate_teeth,sa,fw,spir,cut,lh,anchors[2][1].z,anchors[0][1].z]);
    _geom=attach_geom(vnf=zrot(phase,p=vnf),extent=true,anchors=anchors);
    _pose=_gear_pose(_spec,phase,anchor,spin,orient,geom=_geom);
    // Apply tooth phase to the actual VNF, not a nested attachable shape.
    // The outer attachable and the rendered solid must use the same geometry.
    body=zrot(_pose[1],p=vnf);
    _gear_place(_pose)
    attachable(anchor,spin,orient,geom=_geom) {
        difference() {
            polyhedron(body[0],body[1],convexity=12);
            if(bore>0) cylinder(h=2*body_height,r=bore/2,center=true,$fn=max(12,segs(bore/2)));
        }
        _gear_publish(_spec,_pose) children();
    }
}
/// Cylindrical worm angles refer to the flanks facing native Z- and Z+.
/// Keep scalar/equal-pair inputs on the original symmetric construction path.
function _worm_pressure_angle(pressure_angle) =
    let(a=default(pressure_angle,default($parent_gear_pa,20)))
    assert(is_finite(a) || (is_vector(a,2) && all([for(p=a)is_finite(p)])),
           "\npressure_angle must be a finite number or [pa_bot,pa_top]")
    assert(is_list(a)?min(a)>=0 && max(a)<90:a>=0 && a<90,
           "\nEach pressure angle must be at least zero and less than 90°")
    is_list(a) && a[0]==a[1]?a[0]:a;
function _worm_swap_angles(pa) = is_list(pa)?[pa[1],pa[0]]:pa;
function _worm_slopes(pa,cb) = is_list(pa)?[tan(pa[0])/cb,tan(pa[1])/cb]:tan(pa)/cb;
function _worm_mean_slope(k) = is_list(k)?(k[0]+k[1])/2:k;
function _worm_side_slope(k,side) = is_list(k)?k[side<0?0:1]:k;
function _worm_full_tip(pa,backlash=0,m=1,cb=1) =
    let(t=is_list(pa)?tan(pa[0])+tan(pa[1]):2*tan(pa))
    assert(PI*m/2-backlash*cb-m*t>0,
           "\nPressure angles and backlash leave no full-height worm tooth tip; reduce their combined flank slope or backlash") true;

/// Axial/radial corners before the periodic window is recentered.
/// Off-center valleys remain exposed; neither flank is individually clipped
/// to the pitch-tooth center. Root fillets share the available valley land.
/// [pitch, dedendum, window_center, root_radius, tip_radius, B,C,D,E].
function _worm_asym_profile_data(cp,beta,pa,c,backlash) =
    let(m=cp/PI,cb=cos(beta),p=cp/cb,k=_worm_slopes(pa,cb),
        a=p/4-backlash/2,dd=_worm_thread_dedendum(m,beta,pa,c,backlash),
        B=[-a-k[0]*dd,-dd],C=[-a+k[0]*m,m],
        D=[a-k[1]*m,m],E=[a+k[1]*dd,-dd],
        tb=tan((90-atan(k[0]))/2),tt=tan((90-atan(k[1]))/2),
        gap=max(0,p-E.x+B.x),
        rr=gap<=1e-12*p?0:min(c,gap/(tb+tt)),rt=min(p/16,(D.x-C.x)/(tb+tt)),
        center=(B.x+E.x+rr*(tt-tb))/2)
    assert(_worm_full_tip(pa,backlash,m,cb))
    [p,dd,center,rr,rt,B,C,D,E];

/// Rotation of the recentered thread restores the original pitch-tooth phase.
/// This makes placement independent of the root fillets and tooth thinning.
function _worm_thread_center(cp,beta,pa,c,backlash) =
    is_list(pa)?_worm_asym_profile_data(cp,beta,pa,c,backlash)[2]:0;

function _worm_asym_thread_profile(cp,beta,pa,c,backlash) =
    let(F=_worm_asym_profile_data(cp,beta,pa,c,backlash),
        p=F[0],dd=F[1],s=F[2],rr=F[3],rt=F[4],
        A=[s-p/2,-dd],B=F[5],C=F[6],D=F[7],E=F[8],Z=[s+p/2,-dd],
        raw=[each(rr>0?arc(n=4,r=rr,corner=[A,B,C]):[B]),
             each arc(n=4,r=rt,corner=[B,C,D]),
             each arc(n=4,r=rt,corner=[C,D,E]),
             each(rr>0?arc(n=4,r=rr,corner=[D,E,Z]):[E])],
        tooth=[for(i=[0:len(raw)-1])if(i==0 || norm(raw[i]-raw[i-1])>1e-12*p)raw[i]],
        profile=[for(i=[0:len(tooth)-1])
            let(x=(tooth[i].x-s)/p,y=i==0 || i==len(tooth)-1?-dd:tooth[i].y)
            assert(x>=-.5-1e-10 && x<=.5+1e-10,"\nInternal error: asymmetric worm profile exceeds one pitch")
            [constrain(x,-.5,.5),(y-cp/PI)/p]])
    profile;

// Module: worm()
// Synopsis: Creates a cylindrical worm that will mate with a worm gear or worm face gear.
// SynTags: Geom
// Topics: Gears, Parts
// See Also: worm_gear(), worm_dist(), worm_root_radius(), globoid_worm(), globoid_worm_gear(), attach_gear()
// Usage: 
//   worm([mod=|circ_pitch=|diam_pitch=], [d|worm_diam=], [l|length=|h=|height=|worm_length=], [starts=|worm_starts=], [left_handed=], [pressure_angle=], [backlash=], [clearance=], [lead_in=], [anchor=], [spin=], [orient=], [gear_spin=]) [ATTACHMENTS];
// Description:
//   Creates a cylindrical worm, a screw-shaped gear that meshes with {{worm_gear()}}
//   on perpendicular, offset shafts.  See [A Quick Introduction to Gears: Worm Drive](gears.scad#subsection-worm-drive).
//   You must specify tooth size using `mod=`, `circ_pitch=`, or `diam_pitch=` or inherit it from
//   a parent gear. The worm and its mated worm gear must use the same tooth size, number of starts, worm diameter, 
//   pressure angle and handedness.  You can specify the working diameter with `d=` or `worm_diam=` or you can
//   specify `worm_root_diam=` which gives the minimum central diameter, ensuring adequate space for a shaft.
//   .
//   The `pressure_angle` can be a scalar valued angle to produce standard
//   symmetric teeth, but you can also give a pair, `[pa_bot,pa_top]` to produce a worm with asymmetric teeth.
//   In this case `pa_bot` gives the pressure angle of the tooth bottom (flank facing Z-) and `pa_top` gives the pressure
//   angle of the top of the tooth (flank facing Z+).  A pair like `[45,5]` gives an asymmetric form
//   can reduce overhangs for 3D printing, but due to the high pressure angle on the bottom
//   it is best suited to driving only in one direction.  
//   Give the mating worm gear the SAME ordered pair.  The asymmetric worm assembles
//   with the same spacing as a standard worm.  Giving a pair like `[20,20]` is equivalent
//   to giving a scalar value.  
//   .
//   The gear appears centered, oriented in the Z direction.  The FRONT point of the gear
//   (on the Y- axis) is a tooth valley so it can mesh with a tooth on the worm gear.
//   Use {{worm_dist()}} to determine the proper center-to-center space between the worm and its worm gear.
//   For such applications as attaching a shaft or creating a hole it is useful to know the root radius
//   of the gear.  You can calculate this using {{worm_root_radius()}}.
//   .
//   To create space for gears to mesh in practice you will need to set a positive value for backlash, or
//   use the `backlash` argument to {{worm_dist()}} (but not both).  Low `$fn` values can create
//   more interference with small or zero backlash.
//   The `clearance=` parameter requests extra root depth below the mating worm gear's tooth tips.
//   At high pressure angles, adjacent thread flanks can meet before the requested depth,
//   leaving a shallower valley. Increasing clearance cannot deepen that valley once the flanks
//   meet; reduce the pressure angle or revise the tooth proportions instead.
//   .
//   The `$fn`/`$fa`/`$fs` parameters control the faceting of the gear with a minimum of 36 segments, rounded to
//   a multiple of `starts`.  
//   .
//   The worm has tapered thread ends by default, with `lead_in` equal to one nominal tooth depth: `2*module+clearance`. 
//   You can set `lead_in` to zero to disable the taper, or choose a different length of lead in.
//   .
//   You can position gears directly using {{worm_dist()}}, but it may be easier to use
//   {{attach_gear()}}, which positions the gears and aligns the teeth automatically.
// Arguments:
//   d/worm_diam = Pitch diameter of the worm. Inherits when available. Default: 15
//   l/length/h/height/worm_length = Length of the worm. Inherits when available. Default: 100
//   ---
//   mod = The module of the gear (pitch diameter / teeth)
//   diam_pitch = The diametral pitch, or number of teeth per inch of pitch diameter.  The diametral pitch is a completely different thing than the pitch diameter.
//   circ_pitch = Normal circular pitch.
//   worm_root_diam = Gives the worm root diameter, e.g. to ensure adequate space for a shaft.  An alternative to worm_diam or d. 
//   pressure_angle = Normal pressure angle in degrees. Inherits from the parent when omitted. Default: 20.
//   starts/worm_starts = Number of starts. Inherits when available. Default: 1
//   left_handed = Select left-handed teeth when true. Inherits from the parent when available. Default: false (right-handed).
//   backlash = Gap between two meshing teeth.  Default: $backlash
//   clearance = Nominal extra thread-root depth; can be reduced by converging flanks at high pressure angles. Inherits from a parent {{worm()}} or {{worm_gear()}} when omitted. Default: module/4
//   lead_in = Length of the thread taper at the ends, or zero for flat-cut ends.  Default: 2*module+clearance (tooth depth)
//   anchor = Translate so anchor point is at origin (0,0,0).  See [anchor](attachments.scad#subsection-anchor).  Default: `CENTER`
//   spin = Rotate this many degrees around the Z axis after anchor.  See [spin](attachments.scad#subsection-spin).  Default: `0`
//   orient = Vector to rotate top toward, after spin.  See [orient](attachments.scad#subsection-orient).  Default: `UP`
//   gear_spin = Rotates the gear around its center by the given number of degrees without affecting any children. Use {{gear_spin()}} to drive the gear and its children.  Default: 0
// Side Effects:
//   See {{attach_gear()}} for reference frames, units, and inheritance details.
//   Sets internal variables for gear inheritance.
//   `$worm_length` is set to the resolved numerical worm length in model units.
//   `$gear_rotation` is set to the total gear rotation resulting from {{gear_spin()}} or {{gear_travel()}} applied to the gear chain root.
//   `$gear_angle_offset` is set to the angular tooth-alignment offset in degrees, including meshing alignment and local `gear_spin`.
//   `$gear_ratio` is set to signed angular gain: (output degrees)/(input degrees) for rotational input, or (output degrees)/(input travel) for travel input in model units.
//   `$gear_input` is set to "rotation" (degrees), "travel" (model units), or undef for an undriven chain.
//   `$gear_contact_dir` is set to the nominal engagement direction with the parent in the current child frame.
//   `$gear_contact_angle` is set to the corresponding engagement angle in degrees in the current child frame.
//   `$gear_chain_locs` is set to a list of gear center coordinates (pitch-line origins for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_chain_axes` is set to a list of shaft-axis unit vectors (`undef` for racks) in the current child frame, with the root gear first and the current gear last.
//   `$gear_travel` is set to zero.
//   `$gear_travel_offset` is set to zero.
//   `$gear_travel_ratio` is set to zero.
// Example:
//   worm(mod=2, d=30, l=50, $fn=72);
// Example: Multiple Starts.
//   worm(mod=2, d=30, l=50, starts=5, $fn=72);
// Example: Left Handed
//   worm(mod=2, d=30, l=50, left_handed=true, $fn=72);
// Example: High-pressure-angle worm
//   worm(mod=2, d=24, l=35, pressure_angle=35, $fn=96);
// Example: With `lead_in=0` the worm has sharp edges at the ends
//   worm(mod=2, d=30, l=50, lead_in=0, starts=3, $fn=72);
// Example: Extending the shaft of the worm
//   $fn=64;
//   worm(mod=2, d=30, l=50)
//   attach(TOP,BOT)
//       cyl(r=worm_root_radius(mod=2, d=30), h=25);
// Example(3D,Med): Worm mated to a worm gear; note the matching parameters
//   $fn=64;
//   sep = worm_dist(mod=2, worm_diam=30, teeth=25, worm_starts=3);
//   color("lightblue")
//     worm_gear(mod=2, teeth=25, worm_diam=30, worm_starts=3);
//   back(sep)
//     worm(mod=2, l=50, worm_diam=30, worm_starts=3, orient=RIGHT);
/// The rack supplies the axial tooth corners; _worm_thread_profile() fits
/// their rounding within a single pitch. generic_threaded_rod() uses coordinates measured
/// from the OUTSIDE diameter, not the worm pitch diameter. Its lattice begins
/// at -l/2-pitch; compensate that length-dependent phase so a valley faces -Y
/// in the middle plane for either handedness and for every start count.
module worm(
    // BEGIN GEAR_API_COMPAT
    _p0="__gear_legacy_omitted__", _p1="__gear_legacy_omitted__", _p2="__gear_legacy_omitted__",
    _extra="__gear_legacy_omitted__",
    // END GEAR_API_COMPAT
    d, l, _named, starts, left_handed, pressure_angle, backlash, clearance, anchor, spin, orient, mod,
    circ_pitch, diam_pitch, gear_spin, length, h, height, worm_length, worm_diam, worm_starts, lead_in,
    worm_root_diam
)
    // BEGIN GEAR_API_COMPAT
    let(_gear_args=_gear_legacy_args(
        "worm()", [_p0,_p1,_p2], _extra,
        ["circ_pitch", "d", "l"], ["d", "l"],
        [d,l], circ_pitch, mod, diam_pitch))
    let(circ_pitch=_gear_args[0], d=_gear_args[1], l=_gear_args[2])
    // END GEAR_API_COMPAT
    assert(is_undef(_named), "\nToo many positional arguments (only 2 are accepted)")
    let(
        d=_gear_worm_diameter(d,worm_diam,15,worm_root_diam=worm_root_diam,
                mod=mod,circ_pitch=circ_pitch,diam_pitch=diam_pitch,clearance=clearance,family=1), l=_gear_worm_length(l,length,h,height,worm_length),
        starts=_gear_worm_starts(starts,worm_starts),
        left_handed=default(left_handed,default($parent_gear_left_handed,false)), backlash=_gear_backlash(backlash),
        gear_spin=default(gear_spin,0), anchor=default(anchor,CENTER),
        spin=default(spin,0), orient=default(orient,UP)
    )
{
    cp = _inherit_gear_pitch("worm()",circ_pitch,diam_pitch,mod);
    m = cp/PI;
    pa = _worm_pressure_angle(pressure_angle);
    c = default(clearance,default(_gear_worm_family($parent_gear_type)==1?$parent_gear_clearance:undef,m/4));
    assert(is_int(starts) && starts>0, "\nstarts must be a positive integer")
    assert(is_finite(d) && d>max(2,starts)*m,
           str("\nFor current parameters, d must be greater than ",max(2,starts)*m,"; got ",d))
    assert(is_finite(l) && l>0, "\nl must be greater than zero and finite")
    assert(is_list(pa)?min(pa)>=0 && max(pa)<90:is_finite(pa) && pa>=0 && pa<90, "\npressure_angle must be at least zero and less than 90 degrees")
    assert(is_finite(c) && c>=0, "\nclearance must be nonnegative and finite")
    assert(c<d/2-m, str("\nFor current parameters, clearance must be less than ",d/2-m," to leave a worm core; got ",c))
    assert(is_finite(backlash) && backlash>=0, "\nbacklash must be nonnegative and finite")
    assert(is_bool(left_handed), "\nleft_handed must be boolean")
    assert(is_finite(gear_spin), "\ngear_spin must be finite")
    assert(is_undef(lead_in) || (is_finite(lead_in) && lead_in>=0), "\nlead_in must be nonnegative and finite; use zero for flat-cut ends")
    {
        lead = default(lead_in,2*m+c);
        beta = asin(starts*m/d);
        axial_pitch = cp/cos(beta);
        outside_d = d+2*m;
        sides = quantup(max(36,segs(outside_d/2)),starts);
        profile = _worm_thread_profile(cp,beta,pa,c,backlash);
        // Check the same quantized limits as the threading generator before dispatch.
        da = 360/sides;
        la = quantup(360*lead/(PI*outside_d),da);
        first = 360*(-l/(2*axial_pitch)-1)/starts;
        cut1 = quantup(360*(-l/(2*axial_pitch)-profile[0].x)/starts+la-first,da)+first;
        cut2 = quantdn(360*( l/(2*axial_pitch)-last(profile).x)/starts-la-first,da)+first;
        assert(lead==0 || cut1<cut2,
               str("\nworm_length=",l," is too short to retain full-height threads with the current end taper and resolution. Increase worm_length."));
        phase = -90+180/starts-(left_handed?-1:1)*180*l/(starts*axial_pitch)
              -(left_handed?-1:1)*360*_worm_thread_center(cp,beta,pa,c,backlash)/(starts*axial_pitch);
        _spec = _gear_spec("worm",m,0,pa,worm_diam=d,starts=starts,worm_length=l,
                           left_handed=left_handed,clearance=c,
                           family_data=[lead,
                               lead==0?-l/2:starts*axial_pitch*cut1/360+axial_pitch*last(profile).x,
                               lead==0?l/2:starts*axial_pitch*cut2/360+axial_pitch*profile[0].x,
                                // Upper-end allowance for changing length at this resolution.
                                lead==0?0:starts*axial_pitch*(la+da)/360
                                    +axial_pitch*(last(profile).x-profile[0].x)]);
    _geom = attach_geom(d=d,l=l);
    _pose = _gear_pose(_spec, gear_spin, anchor, spin, orient,geom=_geom);
    _gear_place(_pose)
    attachable(anchor,spin,orient,geom=_geom) {
            zrot(_pose[1]+phase)
                generic_threaded_rod(d=outside_d,l=l,pitch=axial_pitch,profile=profile,
                    starts=starts,left_handed=left_handed,internal=false,
                    blunt_start=lead>0,lead_in=lead,lead_in_shape="sqrt",
                    bevel=false,end_len=0,anchor=CENTER,spin=0,orient=UP,$fn=sides);
            _gear_publish(_spec,_pose) children();
        }
    }
}
/// Actual dedendum of the periodic straight-flank worm. Adjacent threads may
/// meet before the requested valley depth: keep their EXPOSED boundary rather
/// than extending overlapping feet or compressing the whole tooth horizontally.
/// backlash is the axial pitch-line tooth thinning used by worm()/rack2d().
function _worm_thread_dedendum(m,beta,pa,c,backlash) =
    is_list(pa) ? let(t=tan(pa[0])+tan(pa[1]))
        t==0?m+c:min(m+c,(PI*m/2+backlash*cos(beta))/t) :
    pa==0 ? m+c : min(m+c,(PI*m/4+backlash*cos(beta)/2)/tan(pa));
/// Use the rack's unrounded corners, limiting the root fillet to the available
/// flat land. If adjacent flanks meet above the nominal root, their intersection
/// is the new valley bottom and there is NO flat root land or root fillet.
/// Exactly one periodic profile still fits generic_threaded_rod()'s [-.5,.5].
/// Tip rounding and the straight working flanks are unchanged. The top must
/// retain positive width; shortening a pointed crest is not done implicitly.
function _worm_thread_profile(cp,beta,pa,c,backlash) =
    is_list(pa) ? _worm_asym_thread_profile(cp,beta,pa,c,backlash) :
    let(m=cp/PI,ap=cp/cos(beta),dd=_worm_thread_dedendum(m,beta,pa,c,backlash),
        pa_tip=atan((cp/4-backlash*cos(beta)/2)/m))
    assert(pa<pa_tip,
           str("\npressure_angle and backlash leave no full-height tooth tip. For current tooth size and backlash, pressure_angle must be less than ",pa_tip,"; got ",pa))
    let(corners=select(rack2d(circ_pitch=cp,teeth=1,pressure_angle=pa,
                            clearance=c,backlash=backlash,helical=beta,
                            profile_shift=0,rounding=false),2,-3),
        closed=corners[3].x>=ap/2,
        A=[-ap/2,-dd],B=closed?A:corners[0],C=corners[1],D=corners[2],
        F=[ap/2,-dd],E=closed?F:corners[3],
        tangent=tan((90-atan(tan(pa)/cos(beta)))/2),
        root_limit=max(0,(ap/2-E.x)/tangent),tip_limit=D.x/tangent,
        root_r=closed?0:min(c,root_limit),tip_r=min(ap/16,tip_limit),
        raw=[each (root_r>0?arc(n=4,r=root_r,corner=[A,B,C]):[B]),
             each arc(n=4,r=tip_r,corner=[B,C,D]),
             each arc(n=4,r=tip_r,corner=[C,D,E]),
             each (root_r>0?arc(n=4,r=root_r,corner=[D,E,F]):[E])],
        // Adjacent tip fillets can meet at exactly one point. Keep it once.
        tooth=[for(i=[0:len(raw)-1])if(i==0 || norm(raw[i]-raw[i-1])>1e-12*ap)raw[i]],
        capped=closed || root_r==root_limit,
        profile=[for(i=[0:len(tooth)-1])
            let(x=capped && i==0?-.5:capped && i==len(tooth)-1?.5:tooth[i].x/ap,
                y=i==0 || i==len(tooth)-1?-dd:tooth[i].y)
            [x,(y-m)/ap]])
    assert(min([for(p=profile)p.x])>=-.5 && max([for(p=profile)p.x])<=.5,
           "\nInternal worm profile exceeded one pitch; report the tooth size, diameter, starts, pressure_angle, clearance and backlash")
    profile;
