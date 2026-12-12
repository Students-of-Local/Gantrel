In a fresh folder copy 1 to 32 names and types from the brief into names.json, e.g. {"pin":"cylinder","base":"box","line":"trace"}. Pick one command.
```
python3 -I DIR/records.py grammar names.json > parts.gbnf
python3 -I DIR/records.py schema names.json > parts.schema.json
```
Enforce that GBNF or JSON Schema in the host. Give the worker the brief and "Extract XYZ dimensions, color and timed centers. Include stops. Static once." Save only its JSON.
```
python3 -I DIR/records.py convert names.json reply.json > part.json
```
Stop on error. Check XYZ sizes, colors, stops and trace targets against the brief. Pass part.json and a view with independent timed center checks to parts.py. Syntax cannot prove fit.
