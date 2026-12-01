# KiCad 3D electronics parts library

`gantrel-parts` integrates the pinned [codepawl/kicad-3d-glb](https://huggingface.co/datasets/codepawl/kicad-3d-glb)
dataset (1,449 real-world electronic components converted from KiCad's official `kicad-packages3D`
library into GLB at 1:1 mm-to-m scale with micro-PBR textures) for offline dimension lookup, DFM
cutout/keepout calculation, `.kicad_pcb` footprint matching, and live 3D overlays in Gantrel Studio.

Pinned revision: `a0781948aa2016bf76cd04011dc1f7f6950d7b6a` (`metadata.jsonl`: 1,763,022 bytes,
SHA256 `3943fe56ad80a88e7e3f4bb4a9bff14fdd7f57ab9e052c48241ff537614d5905`; upstream KiCad
`kicad-packages3D` commit `706ebf838bc436fbfd8ff19ad9da44e89574bc11`).

## License boundary

The dataset is licensed under **CC-BY-SA-4.0** (KiCad 3D Model Library, KiCad Librarians and
contributors, CC BY-SA 4.0; CC0 micro-PBR maps from ambientCG; packed by CodePawl). To keep
Gantrel's repository 100% MIT-licensed, Gantrel never vendors `metadata.jsonl` or any `.glb` files.
Everything is downloaded on demand with explicit `--yes` confirmation into
`~/.local/share/gantrel/kicad-3d/<revision>/` (or `$GANTREL_PARTS_HOME/<revision>/`) with a local `LICENSES.md`
attribution file.

## Commands

- `gantrel-parts doctor [--json]`: checks local cache state and SHA256 without touching the network.
- `gantrel-parts fetch --yes`: downloads and SHA256-verifies `metadata.jsonl` (1,449 parts).
- `gantrel-parts fetch --yes --id <id> [--tier engine|web|collision]`: downloads one GLB, checks
  exact byte length and glTF 2.0 binary header + `POSITION` bounds. Without `--yes`, exits 2 and
  downloads nothing.
- `gantrel-parts search [query] [--kind ...] [--category ...] [--package ...] [--max-x ...] [--max-y ...] [--max-z ...] [--limit 20] [--json]`:
  offline ranked search with explicit axis mapping (`size_mm` is glTF Y-up `[width_x, height_y, depth_z]`;
  `cad_zup_mm` is Z-up CAD `[X=width, Y=depth, Z=height]`).
- `gantrel-parts show <id> [--process fdm|sla|cnc] [--fit snug|clearance|loose] [--clearance MM] [--json]`:
  exact dimensions, panel cutout (`[W+2c, H+2c]`), Z-up CAD keepout (`[W+2c, D+2c, H+c]`), and a
  ready-to-paste CC-BY-SA-4.0 citation for SolidCraft `design.json` `"sources"`.
- `gantrel-parts match-pcb <board.kicad_pcb> [--process fdm|sla|cnc] [--fit ...]`: parses `.kicad_pcb`
  footprints and `(model ...)` entries, converts KiCad Y-down coordinates into right-handed Z-up CAD
  millimeters, computes top/bottom component heights and minimum internal enclosure height, and
  outputs connector panel cutouts.
- `gantrel-parts place <id> --job <dir> [--x 0 --y 0 --z 0 --rz 0 --flip-x --label J1 --tier engine|collision]`,
  `gantrel-parts place-pcb <board.kicad_pcb> --job <dir> [--z 0 --append]`, `placed`, and `unplace [<target> | --all]`: stage
  or remove electronic parts in `<job>/components.json` for live 3D inspection in Gantrel Studio.

## Gantrel Studio 3D overlay

Gantrel Studio watches `<job>/components.json`, serves only verified cached `engine` or `collision`
GLB files (plain glTF 2.0, zero external decoders) under `/api/component/<tier>/<part_id>.glb` behind its
launch token and Host gate, and renders them in Three.js at exact 1:1 millimeter scale (`scale(1000)` +
Y-up to Z-up rotation, flipped for `B.Cu` parts under `R_z(rz) @ R_x(180)`).

## MCP tools

`gantrel-mcp` exposes `parts_doctor`, `parts_search`, `parts_show`, `parts_match_pcb`,
`parts_place`, and `parts_unplace`. None download files over the network or touch a printer.

## Device library

The KiCad catalog gives a part's shape. The device library says what a board or module can plug into.
It lives in `src/gantrel_parts/data/devices.json` and is written in this repo from data sheets:
facts in our own words, each one citing the page it came from. A value no primary page publishes is
`null`; the library never guesses. `gantrel-parts` refuses to load a file with an uncited fact, an
unknown source, a pinout that doesn't fit its connector, or a bad LCSC number or I2C address.

- `gantrel-parts devices [--kind board|sensor|display|module] [--json]` lists the devices.
- `gantrel-parts device ID [--json]` shows one device's ports, voltages, I2C addresses and sources.
- `gantrel-parts compat DEV:PORT DEV:PORT [--json]` says whether two ports connect:
  - `direct`: the two connectors plug together.
  - `cable`: a listed cable joins them, every wire lands on a matching signal (TX on RX), and
    every live pin has a wire. A cable is tried both ways round.
  - `adapter`: the signals match, but the logic voltages need a level shifter, or no listed plug or
    cable joins them (it prints the wiring by signal name).
  - `no`: two power sources meet, a supply is outside the other board's range, a signal lands on an
    unconnected pin, half a bus is wired (SDA without SCL), or no signal matches.

  When a board doesn't publish its logic level or what it does on a power pin, the answer carries a
  note to check before joining them.

  It exits 0 when the ports connect, 1 for `no`, and 2 for an unknown device or port.

The seed set is five Qwiic / STEMMA QT boards (QT Py RP2040, SHT40, BME280, VL53L0X, 128x32 OLED), the
JST SH 4-pin header and housing, and Adafruit's 100 mm JST SH cable. The same three commands are MCP tools:
`parts_devices`, `parts_device` and `parts_compat`, `parts_product_check` runs the product check below, and
`parts_product_export` runs export.

## Products

A `product.json` names the boards in a product and how they plug together:

```json
{
  "name": "weather station",
  "devices": {"mcu": "adafruit-4900", "th": "adafruit-4885", "oled": "adafruit-4440"},
  "connections": [{"a": "mcu:qt", "b": "th:qt1"}, {"a": "th:qt2", "b": "oled:qt1"}],
  "i2c": {"th": "0x44"},
  "enclosure": "enclosure.json"
}
```

`name` and `enclosure` can't hold control, format, unassigned or line-separator characters
(private-use icon glyphs are fine). `devices` maps your own names to
library ids, so a product can hold two of one board. `i2c` (optional)
pins an address; `enclosure` (optional) is a path next to the product file (its real folder,
after links).

`gantrel-parts product check product.json [--json]` checks each connection with `compat`, then each bus:
ports joined by a cable or by a board's own pass-through (`buses` in the library) are one bus. It fails
when:

- a connection is `no`, or one port takes two plugs
- an I2C bus has no board to control it
- no address is free for every I2C device on a bus, or a pinned address isn't one the board can take
- nothing supplies a power rail, two boards supply it, or a sink can't take the source's voltage
- the boards' known current is more than the supply gives
- the enclosure file is missing, or a link takes it outside the product's folder

A level shifter, loose wiring or a pinned address that couldn't be checked is a warning, and so are two
ports that share data lines through a pass-through when their logic levels don't overlap. A board that
doesn't publish its current, I2C address, logic level or power is a note: that check leaves it out. A rail
with no rated source is an error only when every board on it publishes its power. Each bus finding starts
"bus N:" and carries `bus` in `--json`; each bus is budgeted alone, so a note says when one supply feeds
several. It exits 0 when the product passes, 1 when it fails, and 2 for a malformed file.

## Production export

`gantrel-parts product export product.json [--out DIR] [--json]` checks the product first. If the check
fails, it exits 1 and writes nothing, and warns when `DIR` still holds files from an earlier export. Otherwise it writes two files to `DIR` (default: `export` next to
the product file) and leaves everything else in that folder alone:

- `bom.csv`: one line per device (with how many and which instances), per cable (with the connections it
  makes), per part still to find (such as a level shifter), and the enclosure. Columns:
  `line, qty, kind, item, name, manufacturer, mpn, lcsc, refs, source`. Every part value comes from the
  library, a value the library leaves null is an empty cell, the enclosure line names the product's own
  file, and a cell that a spreadsheet would run as a formula is written as text.
- `links.md`: where to buy each part, under the product's name with Markdown escaped: the product page the library cites, and the LCSC page when the part
  has an LCSC number. A part with neither is a note.

When the product names an enclosure, export also runs the molding check on it (see Molding check in
[PRINTERS.md](PRINTERS.md#molding-check)), trying the `x`, `y` and `z` pulls and keeping the best. It reads
an `.stl` or `.3mf` enclosure as it is. For a SolidCraft `design.json` it reads `build/part.stl` beside
it, the file `gantrel-solid build --job=<the design's folder>` writes (with `--design=<the design>`
when build would not read that file by itself, as when `design.json` links to a design in another
folder; a design built into another job folder is not found), but only when `build/design.json` holds
what build keeps of that design (its commands and sources); otherwise it asks you to rebuild. The note
gives the exact command to run in the product folder, with links resolved, paths quoted for a shell, and
`=` joining each option to its value so a folder named like `-v2` is not read as an option. Export
reads the enclosure and each build file folder by folder from the product folder, following no link,
and reads regular files only, up to 1 MB for a design. A file of another kind, a design build would
refuse, a part not built yet, or any of these files that links outside the product folder gets a note
or a warning instead. The check runs where the system can open a file one folder at a time refusing links (macOS and
Linux); elsewhere export says it did not run. When a resolved path has characters a note cannot show,
the note names no command rather than one that would name the wrong file. `--json` adds `dfm`: the file
checked, the verdict, the pull and each rule. A failing rule is a warning and a rule that warns is a
note. The check is advice to settle before you ask a molder for a quote: it never stops the export, and
`bom.csv` and `links.md` are written whatever it finds.

Over MCP, `parts_product_export` runs the same export. Its `out` is a folder name inside the product's
folder (default `export`); an absolute path, a `..`, the product folder itself, a character a terminal
would not show as typed, or a link on the way is refused, so the model never chooses where files land
outside the product it was given. It replaces an earlier `bom.csv` and `links.md` there, so it is marked
destructive and an MCP client asks before it runs. Its `next` names the folder to hand the person,
the molding verdict and pull when the product has an enclosure, and asks the model to pass on each molding
finding before the person asks for a quote when the verdict is `at_risk` or `needs_changes`.

Gantrel never orders, quotes or pays for anything: the person opens the links.
