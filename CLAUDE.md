# content-generator: notes for Claude

Generated stills -> 2.5D animation on a musical grid. Python package `cgen` (CLI: `python -m cgen`).

## Rules
- Never put an API key in the repo. Keys live in `.env` (gitignored) on the user's machine.
- This cloud workspace cannot reach api.openai.com. Build and test with `--provider mock`; real generation runs on
  KC's PC. Don't try to route around the block.
- Every change keeps `python -m pytest -q` green. Add a test for new behaviour.
- Times in shot files are grid times ("21", "21:6") or seconds (numbers). Never pass an int bar to `Grid.t()`: use a string.
- Shots must butt together exactly; `cgen check` enforces it.
- Keep mirrored shots (palindrome pairs) on the same `lib:` assets.
- Before a full render, look at `cgen contact` and a few `cgen still`s. Render drafts at `--scale 0.5`.

## Layout
- `cgen/grid.py` meter, time specs, event lists. `cgen/motion.py` keyed values, easing, on-twos.
- `cgen/project.py` loads film/styles/characters/library/shots; validates.
- `cgen/prompts.py` gen blocks -> image requests (style + world + character text + refs).
- `cgen/assets.py` content-addressed cache, manifest, ledger, alpha keying fallback.
- `cgen/providers/` `openai_images.py` (Images API, raw HTTP), `mock.py` (stand-ins).
- `cgen/compositor.py` layers, camera, puppet ops, fx, grade, captions. `cgen/render.py` workers -> ffmpeg, contact, mux.
- `enhance/` runs on KC's PC or Colab, not here: upscale / cut-out / depth over a `cgen pack` zip; `cgen import` brings it back (depth maps as `.depth.png` sidecars). Keep `enhance_colab.ipynb` in step with `enhance.py` (a test checks).
- `docs/SHOTS.md` is the shot-file reference: update it with any new key.
- `examples/anatomy` is the first project.
