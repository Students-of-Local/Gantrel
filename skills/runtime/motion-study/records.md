For a local host with GBNF, copy part names and types from the brief into a JSON map, e.g. {"pin":"cylinder","base":"box","line":"trace"}. Use 1 to 32 parts. Run in a fresh folder.
```
python3 -I DIR/records.py grammar names.json > parts.gbnf
```
Apply this grammar in the host. Give the worker the brief. Use this instruction. "Extract XYZ dimensions, color and timed centers. Include stops. Static once." Save only its JSON.
```
python3 -I DIR/records.py convert names.json reply.json > part.json
```
Stop on error. Conversion restores name order. Check sizes and trace targets against the source. Derive center checks independently. Pass part.json and the separate view to parts.py. Valid syntax cannot prove fit.
