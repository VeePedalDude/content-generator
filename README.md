# content-generator

Animated films from generated stills. You write a shot list; the OpenAI image model (the one behind ChatGPT's
image generation) paints the backgrounds, the cut-out characters and their poses; `cgen` animates them in 2.5D
(layers at different depths, camera moves, pose cycles, small body deformations, light that reacts to the music)
on a rhythmic grid, so every cut, footstep and flicker lands on the score.

```
shots/*.yaml ──plan──▶ prompts ──gen (OpenAI)──▶ assets/ (cached) ──render──▶ frames ──▶ mp4 ──mux──▶ + audio
   styles.yaml, characters.yaml, library.yaml           ▲
                                     character reference sheets keep faces consistent
```

The first project is `examples/anatomy` (*The Anatomy of Escape*, section A: 23 shots, 37 images).

## Set up (once)

Needs Python 3.10+ and ffmpeg on your PATH.

```sh
git clone https://github.com/VeePedalDude/content-generator
cd content-generator
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .[dev]
cp .env.example .env                               # then put your OpenAI API key in .env
python -m pytest -q                                # 7 tests, uses stand-in images, costs nothing
```

Your OpenAI organization may need to be verified before the image models will answer (OpenAI dashboard →
Settings → Organization).

## Images made by hand in ChatGPT (no API key)

You don't need the API. Make the images in ChatGPT from a prompt sheet, save each one under its file name
(`ref_marek.png`, `corridor.png`, `marek_run_front_0.png`: the library name, plus `_N` for a pose), put them in
`PROJECT/incoming/` and run:

```sh
cgen import examples/anatomy -s A          # files named like ref_marek.png, corridor.png, marek_run_front_0.png
```

Cut-outs that come back on a flat background are keyed automatically: only ground connected to the border goes
transparent, so a pale face inside a figure survives, and where a figure runs off the edge of its crop (a sleeve, a
close-up's shoulders) it fades out instead of ending in a hard line. Small images (crops from a grid sheet) are
upscaled to working size. That works, but one image per message at full size looks much sharper. Then `contact` and `render` as below.

## Make a section

```sh
cgen check  examples/anatomy                        # the project is valid; shots butt together
cgen plan   examples/anatomy -s A                   # every image, cached or not, and the cost of the rest
cgen gen    examples/anatomy --refs                 # 1. character reference sheets (4 images)
cgen gen    examples/anatomy -s A                   # 2. the section's images (asks before spending)
cgen contact examples/anatomy -s A                  # 3. one frame per shot: review before rendering
cgen render examples/anatomy -s A                   # 4. 1080p mp4, muxed with audio/A.wav if present
```

Cheap first pass: set `quality: low` in film.yaml, generate, look at the contact sheet, fix prompts, then set
`quality: high` and generate again (every image is remade, because the quality is part of its cache key).

To try everything without a key: add `--provider mock` to `gen`. You get labelled stand-ins.

To redo one image: change its prompt, or add `variant: 1` to its `gen` block (or library entry), and run `gen` again.
Only that image is made. `cgen prompts PROJECT -s A` writes every prompt to a Markdown file if you would rather paste
some into ChatGPT by hand: save the result over the file named in `assets/manifest.json`.

Review stills at any time: `cgen still examples/anatomy -s A --at 21 21:6 49`. Draft renders: `--scale 0.5`.

## How motion is made from stills

| Need | How |
|---|---|
| Running | 4 poses generated as one character, cycled on the footfalls (`cycle: {events: falls, per_step: 2}`) plus a bob that lands on each footfall |
| Camera tracking backward down a corridor | `tunnel`: copies of a one-point-perspective plate a factor apart, cross-faded: an endless dolly |
| Tracking alongside | `scroll` on a tiling side elevation |
| Breathing, hits, nerves | puppet ops: `breathe`, `squash`, `bob`, `jitter`, `warp` |
| A clock that ticks forward two, back one | a separate second-hand cut-out with `tick` |
| An engraving being cut | `reveal` with `reveal_mode: passes` |
| Lights, the hit, snow | shot `fx`: `flicker`, `glow`, `fade`, `bloom`, `snow` |

Everything is in [docs/SHOTS.md](docs/SHOTS.md).

## Project layout

```
film.yaml          size, grid (meter, fps), image settings (model, quality, price), named events, sections
styles.yaml        looks: prompt text + grade
characters.yaml    descriptions + reference-sheet prompts
library.yaml       assets shared by many shots (`lib: name`): made once, reused
shots/A.yaml       one section's shots
assets/            generated images + manifest.json + ledger.jsonl (every paid call, with an estimated cost)
audio/A.wav        the section's finished mix (the soundtrack engine makes these)
out/               contact sheets, stills, renders
```

## Speed and cost

About 0.4 s per 1080p frame per CPU core; `render` uses all cores (`--workers N`). A 2-minute section is
2,860 frames, so a few minutes on a desktop. Section A is 37 images; at high quality that is roughly $8-10 at the
time of writing (check OpenAI's pricing page and set `price_per_image` so `plan` estimates match your bill).

## Licence

Code: MIT. Generated images are yours under OpenAI's terms of use.

## Enhancing hand-made images

`python -m cgen pack PROJECT` zips the hand-made images; `enhance/` (Colab notebook or a PC script) upscales them, cuts out figures and makes depth maps; `python -m cgen import PROJECT --from enhanced` brings them back. See enhance/README.md.
