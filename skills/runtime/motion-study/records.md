In a fresh folder put 1 to 32 parts in names.json like {"pin":"cylinder","base":"box","line":"trace"}. Use python3 -I DIR/records.py
- grammar names.json or schema names.json
- convert names.json reply.json for parts.py

For move, copy 1 to 128 increasing seconds including wait ends into times.json. Use python3 -I DIR/times.py
- schema times.json
- convert times.json reply.json

Enforce the grammar or schema. Give the brief. Ask for XYZ centers, repeating them at wait ends. Parts need sizes and colors. Save JSON as reply.json. Stop on error. Check sizes, colors and traces. Build the parts.py view independently from the brief with expected centers, times and hold intervals. Run motion.py before rendering.
