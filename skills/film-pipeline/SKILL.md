---
name: film-pipeline
description: Turn a story's shot list into an animated film with KC's content-generator (cgen) - OpenAI-generated stills animated in 2.5D on a musical grid. Use when KC asks to plan, generate, animate or render a section with content-generator.
---

# Film pipeline (content-generator)

Repo: github.com/VeePedalDude/content-generator. Read `docs/SHOTS.md` before writing shot files.

## Workflow
1. **Project.** Copy `examples/anatomy` as a template, or extend it. Fill film.yaml (grid, events, sections),
   styles.yaml (look + grade), characters.yaml (descriptions + ref prompts), library.yaml (assets reused across shots).
2. **Shot list.** One `shots/<SEC>.yaml` per section, translated from the story's shot list: bars, style, camera,
   layers. Put anything used by more than one shot (corridors, character pose sets, palindrome pairs) in library.yaml.
   For every moving character, plan a pose set (4 for a run cycle: contact, passing, contact, passing) and drive it
   with events that match the score (footfalls on group downbeats).
3. **Validate and estimate.** `cgen check PROJECT`, `cgen plan PROJECT -s SEC`. Tell KC the image count and cost.
4. **Build with stand-ins.** `cgen gen PROJECT --refs -s SEC --provider mock`, then `cgen contact` and a few `cgen still`s.
   Fix composition, timing and motion here, at no cost.
5. **Hand off generation.** Real images are generated on KC's PC (the cloud workspace cannot reach OpenAI):
   `cgen gen PROJECT --refs` then `cgen gen PROJECT -s SEC`. Suggest `quality: low` first, then high for keepers.
6. **Review real plates.** When KC sends the contact sheet or pushes assets, fix prompts (bump `variant` for a new take),
   re-time, re-render.
7. **Render.** `cgen render PROJECT -s SEC` (muxes `audio/SEC.wav`). Check cuts land on the frames the grid says.

## Craft notes
- Characters: always name them in `characters:` so their reference sheet is attached. Describe clothes in the
  character file, not per shot.
- Pose sets chain: pose 0 is the model for the rest. If pose 0 is wrong, fix it first.
- One-point-perspective plates with the vanishing point stated in the prompt make `tunnel` dollies seamless.
- Side elevations must say "tiles seamlessly left to right" for `scroll`.
- Clock hands, doors, roundels: generate the moving part as its own cut-out and animate it.
- Keep each look to one accent colour; the style grade protects strongly coloured areas from the duotone.
