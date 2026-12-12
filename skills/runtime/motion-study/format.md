3D motion scene. Output one JSON object, no markdown. Root fields:
camera and target are [x,y,z]. width is the view width.
objects maps names to parts. Each part has color (6 hex digits without #) and one shape:
box:[sx,sy,sz] or cylinder:[radius,height] or path:[[x,y,z],...] with radius.
Optional move:[[time,x,y,z],...] places the center or translates a path. Default origin. For paths span:[[time,start,end],...] shows a fraction by length. 0,0 hides. 0,1 shows all. Use increasing times. Optional alpha in (0,1].
checks is a nonempty array of [time,"name",[x,y,z],tolerance] rows checking origins. For a hold use inclusive [start,end], start < end. Tolerance >= 0. Numbers within +/-1e6. Get positions from the brief independently. Z up. Use one unit.
