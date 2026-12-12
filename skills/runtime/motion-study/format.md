3D motion. One JSON object. Z up, one unit, numbers within +/-1e6.
camera and target are [x,y,z]. width sets view width.
objects maps names to parts. Each needs color (6 hex digits) and one shape:
box:[sx,sy,sz] or cylinder:[radius,height] or path:[[x,y,z],...] with radius.
Optional move:[[time,x,y,z],...] sets center or path translation. Path span:[[time,start,end],...] shows length fractions. 0,0 hides. 0,1 shows all. Times increase. Optional alpha in (0,1].
checks: one or more [time,"name",XYZ,tolerance] from brief origins. Tolerance >=0. For holds set time=[start,end], inclusive, start<end. For constant velocity also set XYZ=[startXYZ,endXYZ].
