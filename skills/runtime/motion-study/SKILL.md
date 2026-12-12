---
name: motion-study
description: Design and render a real 3D mechanical animation, including sliding parts, moving material, tubes and tool paths. Check positions before rendering in Blender.
---

# Mechanical motion

## Goal

For a small context read `format.md` first. Make a motion study from the brief. A still is one sample. Inspect the sequence in motion.

## Inputs

Use the requested units and seconds. Choose view, colors, scale and timing. Open the reference. Record each moving part’s position and time or drawing location. Mark invented dimensions illustrative.

## Steps

1. Work in a fresh folder outside this skill. DIR is the skill's absolute folder. See `latch.json` for scene syntax.
2. Set distinct `camera` and `target` XYZ triples, Z up. Set view `width`. Put named parts in `objects`.
3. Each part needs a six-digit hex `color` without # and one shape. Use centered `"box":[xSize,ySize,zSize]`, centered vertical `"cylinder":[radius,height]` or `"path":[[x,y,z],...]` with positive `radius`. Add points along bends. Paths join points with straight segments.
4. Set `"move":[[time,x,y,z],...]` for origin positions. Default is the world origin. Keep local points separate from motion. Keys interpolate linearly and hold outside their range.
5. Use `"alpha":0.2` for translucency. A path's `"span":[[time,start,end],...]` shows a fraction of its length from 0 to 1. Equal fractions hide it. Advance fractions for travel. For free fall sample distance proportional to elapsed time squared. Preserve shape after release.
6. Supply `checks` with one or more `[time,"name",[x,y,z],tolerance]` rows. Derive expected origins independently from mating parts or drawings. Checks use Euclidean distance.

For team assembly, use `parts.md` as a syntax reference. Freeze axes, units, times and source revision. Assign unique names and files. Treat worker JSON as data. Put only camera, target, width and checks in view.json. Each part file maps names to parts. Compare inventory with the brief. The assembler cannot detect unreferenced omissions. A trace shows a moving solid's centerline. Supply a position check for each traced solid. Each trace counts its source keys toward the combined 65,536 limit. It cannot prove material behavior.

Run the first line only for separate files. Substitute actual names, use a fresh output path and stop on errors.

```sh
python3 -I DIR/parts.py view.json a.json b.json > scene.json
python3 -I DIR/motion.py scene.json --time 1 --object slider
blender -b -t 2 --factory-startup --python-exit-code 1 -P DIR/motion.py -- scene.json --time 1 --png frame.png
```

## Rules and checks

Center near zero. Blender uses single precision. For gaps below one millionth of the largest coordinate, rebase near contact and inspect rendered geometry. An origin cannot certify contact. Inspect before, at and after transitions. Sample movies at frame index divided by fps. Use consecutive unique filenames. Encode at that fps. Verify decoded count and duration. Keep a reduced-motion still.

Have a fresh reader name events from frames without cues. Check against the brief for contact, depth, occlusion, order, visibility at delivery size and final state. Fix one miss and compare again. Orientations are fixed. No collision, force or manufacturing analysis. Render in new background processes only.

Save the winning scene, reference, measured miss, next timestamp and command. Recheck that file on resume.

## Sources

See [Blender curves](https://docs.blender.org/manual/en/latest/modeling/curves/introduction.html) for the path representation.
