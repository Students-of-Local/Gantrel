In a fresh folder put 1 to 32 parts in names.json like {"pin":"cylinder","base":"box","line":"trace"}. Use python3 -I DIR/records.py
- grammar names.json or schema names.json
- convert names.json reply.json for parts.py

For move, copy 1 to 128 increasing seconds to times.json. In [0,{"hold":2},5] the first center stays through 2. Mark only explicit waits. Use python3 -I DIR/times.py
- schema times.json
- convert times.json reply.json

Enforce the schema or grammar. Give the brief. Ask for XYZ at required keys. Save reply.json. Stop on errors. Check sizes, colors and traces. Build the parts.py view independently from brief centers, times and holds. Run motion.py before rendering.
