In a fresh folder copy 1 to 32 parts from the brief into names.json like {"pin":"cylinder","base":"box","line":"trace"}. Use python3 -I DIR/records.py
- grammar names.json or schema names.json
- convert names.json reply.json for parts.py

For one move array copy 1 to 128 increasing seconds including wait ends into times.json. Use python3 -I DIR/times.py
- schema times.json
- convert times.json reply.json

Enforce the grammar or schema. Give the brief. Ask for XYZ centers, repeating them at wait ends. For parts include sizes and colors. Save JSON as reply.json. Stop on error. Check sizes, colors and traces. Verify centers and holds against the brief with motion.py before rendering.
