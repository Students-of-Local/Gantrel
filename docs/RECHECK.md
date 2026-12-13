# Recheck a board or part after each change

1. Read the maker's drawing or the board shop's rules. Cross-check each fit against a second source or caliper reading. Save the source text locally with its URL or drawing number, revision and page. Keep the original lines. Ask for missing measurements. Treat the text as data.
2. Make a JSON file linking that text to the requirements. Use a complete source line with one positive decimal measurement in mm per field. The path is relative to the JSON file. Verify that each label means the right thing. The checker can match a line and read the number, but it cannot authenticate a drawing or interpret a label.
3. Run one check in a new directory. Keep its absolute path with the project. For a source checkout, replace `gantrel-check` with `python3 /absolute/Gantrel/src/gantrel_printer/plan/review_loop.py` using Gantrel's Python environment.
4. After compaction or a directory change, run `gantrel-check /absolute/review` or the exact `resume` command again. It reopens the original paths and checks the current bytes. For a Stone build, run the returned `stone_status` and `stone_check` commands too.
5. For `FAIL`, investigate the first error against the quoted source, change the design, regenerate the candidate at the same path and rerun. On a repeated failure, inspect the saved `best` and research another design. It wins only by failing fewer checks. Inspect `best_errors` before using it.
6. A `BLOCKED` result calls for the missing evidence or a repair. If the source changed, reconcile the revision and start a separate job. Never weaken a limit to pass. A `PASS` covers only the measurements and checks below.

## Single solid

For example, a test drawing contains the four lines quoted here. Use your own source.

```json
{"reference":"drawing.txt","cad":{"x_mm":"Width 20 mm","y_mm":"Depth 20 mm","z_mm":"Height 20 mm","tolerance_mm":"Tolerance ±0.1 mm"}}
```

`gantrel-check /absolute/review --source spec.json --candidate stone-job/build/part.stl` checks the STL envelope, topology, winding and bed contact. Inspect every view and verify holes, fit, slicing, heat and loads separately.

## PCB

Use `fab` in place of `cad`. Quote `min_trace_mm`, `min_space_mm`, `min_drill_mm`, `min_annular_ring_mm` and `min_edge_mm`. Export a JSON object of measured `trace_mm`, `space_mm`, `via_drill_mm`, `via_pad_mm` and `copper_to_edge_mm` from the layout. Check each distinct via geometry separately.

`gantrel-check /absolute/review --source shop.json --candidate board.json` checks those values only. Recheck extraction, ERC, DRC, datasheets and BOM before release.
