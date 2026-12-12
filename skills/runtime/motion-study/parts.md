Return only a JSON map of names to parts. No objects wrapper.
Use six hex digits for color. Pick one shape.
- box:[xSize,ySize,zSize] or cylinder:[radius,height] along Z
- path:[[x,y,z],...] with radius
- trace:"movingSolidName" with radius draws the moving centerline. Omit move and span.
Use move:[[seconds,x,y,z],...] for center positions or path translations. One row is static. Default origin. Z up. Increase times. Optional alpha in (0,1].
For a view job only, return camera and target as XYZ triples, width and checks:[[seconds,"name",[x,y,z],tolerance],...]. Derive checks independently from the brief.
