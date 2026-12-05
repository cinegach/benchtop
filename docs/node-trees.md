# Auto Color node trees

Auto Color doesn't bake a grade into one LUT. It builds a real node tree on the Color page, one
labeled node per correction, and turns them on one at a time so you can watch each step land.
You can bypass any node (Cmd/Ctrl+D) to see what it did, and change any value by hand.

Resolve's scripting can set primaries, LUTs, labels, colours and on/off on a node, but it can't
add nodes, wire parallel or layer splits, or draw qualifiers and windows. So each tree is a saved
grade, built once on the Color page and exported as a `.drx`. Auto Color applies it to a shot,
then fills it.

The Analyze screen shows each shot's tree with every node, its value, and why a node stayed off.

## Which tree a shot gets

| Tree | Picked when | Extra nodes |
| --- | --- | --- |
| Interview | Skin in the centre of frame | Parallel SKIN / BACKGROUND, VIGNETTE |
| Exterior | Sky in the top third, or highlights at white | Layer HIGHLIGHTS / SKY |
| Serial | Anything else | |

Thresholds are in `rules.toml` under `[trees]`.

## What goes on each node

| Node | Colour | What Auto Color sets |
| --- | --- | --- |
| NR | Navy | On only when the shot is noisy. Strength is the template's. |
| INPUT CST | Navy | Camera log to DaVinci Intermediate or ACEScct (LUT). Off under Resolve color management. |
| EXPOSURE | Blue | One offset on all three channels, in stops. |
| BALANCE | Blue | Red and blue against green. Doesn't change brightness. |
| CONTRAST | Blue | Slope around mid grey, so grey stays where it is. |
| SKIN | Orange | Inside the skin qualifier: hue pulled toward the skin line (123°), at most 1/4 stop per channel. |
| BACKGROUND | Orange | Outside the skin qualifier: −0.2 stops, saturation 0.90. |
| SAT | Blue | Overall saturation toward a natural level, 0.88 to 1.25. Off when it already sits right. |
| HIGHLIGHTS | Orange | Inside a luma qualifier on the top of the range: rolled off above white. |
| SKY | Orange | Inside the sky qualifier: −0.3 stops, saturation 1.12. Off when there's no sky. |
| MATCH | Teal | Pulls the shot toward the rest of its scene. Off for a shot that's alone in its scene. |
| VIGNETTE | Orange | Outside a soft oval window: −0.33 stops. |
| LOOK | Purple | Empty, for a show look. |
| COLORIST | none | Empty, for your own work. |
| OUTPUT CST | Navy | Working space to Rec.709 gamma 2.4 (LUT). |

## Building the templates

Do this once in Resolve Studio, on any clip. Label every node exactly as written (right-click a
node > Node Label). Leave every node's primaries at default: Auto Color fills them.

### Serial — `Benchtop Serial.drx`

Ten serial nodes (Alt/Option+S), in this order:

`NR` › `INPUT CST` › `EXPOSURE` › `BALANCE` › `CONTRAST` › `SAT` › `MATCH` › `LOOK` › `COLORIST` › `OUTPUT CST`

- NR: Motion Effects > Temporal NR, 2 frames, Better, Luma and Chroma 6. Spatial off.

### Interview — `Benchtop Interview.drx`

1. Start from the first five Serial nodes: `NR` › `INPUT CST` › `EXPOSURE` › `BALANCE` › `CONTRAST`.
2. Select CONTRAST, add a parallel node (Alt/Option+P). Label the two branches `SKIN` and `BACKGROUND`.
3. SKIN: Qualifier > HSL, pick a face, hue width about 30, soft edges 15, clean black/white 10.
4. BACKGROUND: right-click its input > use the SKIN key, inverted (connect SKIN's key output to
   BACKGROUND's key input, then Key > Invert).
5. After the Parallel Mixer: `SAT` › `MATCH` › `VIGNETTE` › `LOOK` › `COLORIST` › `OUTPUT CST`.
6. VIGNETTE: Window > Circle, scale 1.25, softness 25, invert the window (outside is affected).

### Exterior — `Benchtop Exterior.drx`

1. `NR` › `INPUT CST` › `EXPOSURE` › `BALANCE` › `CONTRAST` › `SAT`.
2. Select SAT, add a layer node (Alt/Option+L). Label the two branches `HIGHLIGHTS` and `SKY`.
3. HIGHLIGHTS: Qualifier > Luma only, low 70, high 100, soft 20.
4. SKY: Qualifier > HSL on a blue sky, hue width 40, sat low 15; window > Linear across the top
   third, soft 30.
5. After the Layer Mixer: `MATCH` › `LOOK` › `COLORIST` › `OUTPUT CST`.

### Export and install

Gallery > grab a still of each tree > right-click the still > Export > `.drx`, named exactly as
above. Put the three files in BenchTOP's template folder:

- macOS: `~/Library/Application Support/Benchtop/autocolor/templates`
- Windows: `%APPDATA%\Benchtop\autocolor\templates`
- Linux: `~/.local/share/benchtop/autocolor/templates`
 Analyze shows "Interview tree", "Exterior tree" or "Serial tree" on each shot once
they're installed.

A tree that isn't installed falls back to the classic nine-node `Benchtop AC0.drx` if you have it,
then to one LUT on one node.

## Checking a tree in Resolve

After Grade, every shot sits on its own color version, "Benchtop Auto Color". Your own grade is
still on Version 1. On the Color page, nodes that stayed off are ones the shot didn't need (no
sky, alone in its scene, clean enough to skip NR). Their labels say why in BenchTOP's node list.
