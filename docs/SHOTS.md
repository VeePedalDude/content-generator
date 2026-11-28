# Shot file reference

A section's shot list is `shots/<SECTION>.yaml`:

```yaml
events:                 # optional: event lists only this section uses (film.yaml has the shared ones)
  pistons: {every: [21, 34, [0, 6]]}
shots:
  - id: A01
    bars: [1, 4]        # starts at bar 1, lasts 4 bars. Shots must butt together exactly.
    style: woodcut      # a key of styles.yaml: sets the generation prompt AND the grade
    note: free text for people
    hold: true          # optional: a locked frame. Every frame of the shot is the same frame, grain included
    camera: {...}
    fx: [...]
    caption: {...}
    layers: [...]       # back to front
```

## Times

Anywhere a time is asked for:

| Form | Meaning |
|---|---|
| `"21"` | bar 21, beat 0 (bars count from 1, local to the section) |
| `"21:6"` | bar 21, eighth 6 (`"21:6.5"` is allowed) |
| `12.5` | seconds from the start of the section |

## Keyed values

Any number marked *keyed* below can be a constant or a list of keys across the shot:

```yaml
zoom: 1.2
zoom: [[0, 1.0], [1, 1.35]]               # [u, value, ease], u = 0..1 through the shot
y:    [["21:0", 500], ["22:6", 420, out]]  # or grid times
```

Eases: `linear`, `in`, `out`, `inout` (default), `smooth`, `hold`.

## Events

Motion is driven by named event lists: footfalls, piston hits, relay ticks, the hit at the doors.

```yaml
falls:   {downbeats: [1, 55]}               # group downbeats of bars 1-55
falls_i: {downbeats: [1, 55], shift: "0:1"} # an eighth later
relays:  {every: [15, 20, [0, 3, 6, 8, 11, 12]]}   # bars 15-20 at these eighths
hit:     {at: ["49:0"]}
revs:    {list: [0.0, 0.5, 1.1, 1.9]}       # explicit seconds (e.g. copied from the score)
steps:                                      # a list of specs is their union, each with its own shift
  - {every: [1, 42, [0, 3, 6, 8, 11]], shift: "0:1"}
  - {every: [44, 85, [0, 2, 5, 7, 10]], shift: "0:-1"}   # the retrograde half: 2+3+2+3+3, an eighth early
```

Sections can define their own `events:` at the top of their shot file; those override film.yaml's.

Built in: `downbeats` (every group downbeat) and `bars` (every bar line).

## Layers

Every layer needs `id` and an image source: `lib: name` (from library.yaml), `gen: {...}` (made for this shot only),
or `src: path/to/file.png` (your own art, relative to the project).

```yaml
gen:
  kind: plate | cutout | poses
  prompt: what to draw
  characters: [marek]      # described in the prompt and attached as reference images
  poses: [..., ...]        # kind: poses only, one entry per drawing
  style: engraving         # default: the shot's style
  size: 1536x1024          # default: image.plate_size / image.cutout_size
  variant: 1               # bump to get a new take of the same prompt
  key_holes: true          # hand-made cut-outs with openings (a spoked wheel): clear the enclosed ground too
```

### Placement

| Key | Default | |
|---|---|---|
| `fit` | `cover` for plates, `none` for cut-outs | `cover` fills the frame, `contain` fits inside it, `none` uses `height` |
| `overscan` | 1.12 | extra size for `cover`, so camera moves never reveal an edge |
| `height` | | keyed. Target height in px (design space 1920x1080) |
| `x`, `y` | centre / near the bottom | keyed. Where the anchor lands |
| `anchor` | `[0.5, 0.5]` plates, `[0.5, 1.0]` cut-outs | point of the image, as fractions |
| `scale`, `sx` | 1 | keyed. Extra scale; `sx` scales only horizontally (a door swinging) |
| `rot` | 0 | keyed, degrees |
| `opacity` | 1 | keyed |
| `mirror` | false | flip horizontally |
| `blend` | normal | `normal`, `multiply`, `screen`, `add` |
| `parallax` | 1 | how much the camera moves this layer: 0 = pinned to the screen, < 1 far, > 1 near |
| `from`, `until` | | show the layer only between these times |
| `blur` | | px of depth-of-field blur (applied once) |

### Picking an image

| Key | |
|---|---|
| `cycle: {events: falls, per_step: 2}` | advance through the poses on events; `per_step: 2` shows two poses per interval (contact on the footfall, passing halfway) |
| `cycle: {fps: 12}` | loop at a fixed rate |
| `cycle: {..., order: [1, 0]}` | play the poses in this order |
| `keys: [["20:0", 0], ["20:6", 2]]` | a given pose from a given time |
| `on_twos` | quantize motion to every other frame (default on for cycles) |

### Motion

| Key | |
|---|---|
| `tunnel: {speed: -0.32, factor: 2, origin: [960, 540]}` | endless dolly along a one-point-perspective plate: copies a factor apart, cross-faded. Speed > 0 flies in, < 0 backs away (a backward-tracking camera) |
| `scroll: {x: 520, mirror: true}` | endless pan in px/s. Without `mirror` the image should tile; with it, every other copy is flipped so the joins always match |
| `tick: {events: clock, steps: [6, 6, -6]}` | rotate by these degrees on successive events (a clock hand that goes forward two and back one) |
| `spin: {events: revs, deg: 360}` | continuous rotation: one turn per interval between events (a turbine that winds down as its events spread out), still after the last |
| `clip: [x0, y0, x1, y1]` | show the layer only inside this screen rectangle (split screens) |
| `on_events: {events: downbeats, parity: 0}` | show the layer only on alternate events: two layers with parity 0 and 1 make an intercut |
| `reveal: [[0, 0], [0.4, 1]]`, `reveal_mode: passes` | show the image progressively: `scan`, `radial` or `passes` (engraved in bands) |
| `depth: {x: [[0, -0.01], [1, 0.01]], y: 0, zoom: [[0, 0], [1, 0.06]]}` | 2.5D parallax from one still: near pixels shift by x/y (fractions of the image size, at the nearest depth) and magnify by zoom; far pixels barely move. Uses the depth map `enhance/enhance.py` made (imported next to the asset); without one, a ramp (top far, bottom near) stands in. Keep it small (0.005-0.03) |
| `flicker: {events, base, amount, decay}` | this layer's brightness pulses on events |

### Puppet ops (`puppet: [...]`)

| Op | |
|---|---|
| `bob: {events: falls, amp: 12}` | rise between footfalls, land on them |
| `breathe: {events \| rate, amp}` | swell vertically (chest, shoulders) |
| `squash: {events, amp, decay}` | compress on a hit |
| `sway: {amp, freq}` | slow rotation drift, degrees |
| `jitter: {amp}` | the drawing boils by a pixel or two, on twos |
| `warp: {amp, freq, speed, axis}` | organic displacement: cables, smoke, a body that will not hold still |
| `flash: {events, amount, decay}` | brightness spike on events |

## Camera

```yaml
camera:
  x: 0          # keyed pan, px
  y: 0
  zoom: 1.0     # keyed
  rot: 0        # keyed, degrees
  shake: {events: falls, amp: 6, decay: 9}   # a jolt on each event
  drift: 4      # slow handheld wander, px
```

## Shot effects (`fx: [...]`)

| Effect | |
|---|---|
| `flicker: {events, base, amount, decay}` | the whole frame's light pulses on events (fluorescent tubes on the downbeats) |
| `fade: {level, to}` | keyed level 0..1 toward a colour (`level: [[0,0],[0.5,1]]` comes up from white with `to: "#ffffff"`) |
| `glow: {events, amount, decay, color}` | a coloured bloom on events |
| `bloom: {at, r, amount, color}` | a colour spreading from a point, like a wash on the print (keyed `r` and `amount`) |
| `snow: {count, speed, size, opacity}` | falling flecks, on twos |

## Captions

```yaml
caption: {text: "SETTLEMENT 17 · POP. 3", from: "2", until: "4", style: typewriter, pos: [96, 1000], size: 30, color: "#ECE3CF"}
```

`style: typewriter` types the text in at `cps` characters a second with a little per-letter jitter; `style: plate`
sets it at once in an italic serif (a plate legend). A list of captions is allowed.

## Styles (`styles.yaml`)

```yaml
woodcut:
  prompt: how it should look (prepended to every prompt in this style)
  negative: what to avoid
  grade: {ground, duotone: [ink, paper], duotone_amount, keep_colour, contrast, gamma, saturation, grain, paper, vignette, misreg}
```

The grade pulls every generated image toward the same ink and paper so plates from different days cut together.
`keep_colour` protects strongly coloured areas (the one amber light) from the duotone. `misreg` offsets the colour
channels for the first two frames after each cut, like a new impression off the press.
