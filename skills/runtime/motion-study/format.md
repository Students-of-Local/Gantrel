3D motion. One JSON object only. Z up, one unit, numbers within +/-1e6.
camera and target are [x,y,z]. width sets view width.
objects maps names to parts. Each needs color (6 hex digits, no #) and one shape:
box:[sx,sy,sz] or cylinder:[radius,height] or path:[[x,y,z],...] with radius.
Optional move:[[time,x,y,z],...] sets center or path translation from origin. Path span:[[time,start,end],...] shows length fractions. 0,0 hides. 0,1 shows all. Times increase. Optional alpha in (0,1].
checks needs at least one [time,"name",[x,y,z],tolerance] row. Use origins from the brief. Tolerance >= 0. For holds replace time with inclusive [start,end], start < end.
