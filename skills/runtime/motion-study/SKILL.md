---
name: motion-study
description: Design and render a real 3D mechanical animation, including sliding parts, moving material, tubes and tool paths. Check positions before rendering in Blender.
---

# Mechanical motion

## Goal

For a small context read `format.md` first. Make a motion study from the brief. A still is one sample. Only report a sequence after inspecting it in motion.

## Inputs

Use the requested units and seconds. Choose a view, colors, scale and timing. Open the reference and record one observable per moving part, with a timestamp or drawing location. Mark imagined dimensions as illustrative.

## Steps

1. Work in a fresh folder. Let DIR be this skill's absolute folder. Write a JSON file with five keys. See `latch.json` for syntax.
2. Set `camera` and `target` to different XYZ triples. Z points up. Set `width` to the view width. Put named parts in `objects`.
3. Every part has a six-digit hex `color` without #. Add one shape. Use `"box":[xSize,ySize,zSize]`, `"cylinder":[radius,height]` along Z or `"path":[[x,y,z],...]` plus positive `radius`. Boxes and cylinders are centered. Paths join adjacent points with straight segments. Add points along bends.
4. Place or translate each part with `"move":[[time,x,y,z],...]`. Each row gives the position of the local origin. Default is the world origin. Keep local points separate from motion. Keys interpolate linearly in time and hold outside their range.
5. For a translucent shell use `"alpha":0.2`. For a path, `"span":[[time,start,end],...]` shows a fraction of its length. Use 0 to 1. Equal fractions hide the path. To show travel use advancing fractions. For falling objects sample distance proportional to elapsed time squared. Keep the shape unchanged after release.
6. Add `checks` as a nonempty list of `[time,"name",[expectedX,expectedY,expectedZ],tolerance]`. Derive expectations independently from the mating part or drawing. This checks origin positions only. Use Euclidean distance in scene units.

Run from your own folder. Substitute real paths.

```sh
python3 -I DIR/motion.py scene.json --time 1 --object slider
blender -b -t 2 --factory-startup --python-exit-code 1 -P DIR/motion.py -- scene.json --time 1 --png frame.png
```

## Rules and checks

Center the scene near zero. Blender rounds coordinates to single precision. If the smallest gap is below one millionth of the largest coordinate, rebase near the contact and inspect the rendered geometry. A sampled origin cannot certify contact. Inspect before, at and after each transition. For a movie sample time as frame index divided by fps. Use consecutive unique names. Encode with the same fps. Verify the decoded frame count and duration. Keep a still for reduced motion.

Give a separate reader the request and frames. Have them name the sequence without cues. Check contacts, depth, occlusion, event order, visibility at delivery size and the final state. Fix one discrepancy and compare again. Never infer success from a file or a position check. This tool has fixed orientations and no collision, force or manufacturing analysis. Use a new background process for each render. Never run in an open Blender project.

For a team, freeze the coordinate frame, units, shared times and source revision. Give each member a unique part name and output path. One lead assembles. Save the winning scene, reference, measured miss, next timestamp and command before stopping. Resume by checking the frozen file again.

## Sources

Use the project drawing or recording for motion. See [Blender curves](https://docs.blender.org/manual/en/latest/modeling/curves/introduction.html) for the path representation.
