# enhance: make hand-made stills film-ready

Three free, open-source models, run over a pack of a project's hand-made images:

| Step | Model | What it fixes |
|---|---|---|
| upscale | Real-ESRGAN x4plus | ChatGPT's small crops (200-900 px) come out sharp at film size instead of soft |
| cutout | rembg (isnet-general-use) | real transparency for figures, instead of keying out the paper colour |
| depth | Depth Anything V2 Small (Apache-2.0) | a depth map per image, so the camera can move *through* a still (the `depth:` layer key) |

## 1. Make the pack (wherever the repo is)

```
python -m cgen pack examples/anatomy            # -> examples/anatomy/out/enhance_pack.zip
```

## 2a. Run it in Google Colab (recommended on a PC without an NVIDIA card)

Open `enhance_colab.ipynb` in [Colab](https://colab.research.google.com) (File → Upload notebook), set
**Runtime → Change runtime type → T4 GPU**, run the four cells, upload the pack when asked. It downloads
`enhanced.zip` at the end. Free Colab is usually enough; if no GPU is available, Colab sells compute without a subscription.

## 2b. Or run it on your own PC (slow without an NVIDIA card, but it works: leave it running)

Needs Python 3.11-3.13 and about 3 GB of disk.

- Windows: double-click `setup_windows.bat` once, then `enhance.bat path\to\enhance_pack.zip enhanced`
- Linux: `./setup_linux.sh` once, then `./enhance.sh path/to/enhance_pack.zip enhanced`

Options: `--steps upscale,depth` (skip a step), `--only name1,name2` (redo a few images), `--min-long 1536`
(images already this big are not upscaled), `--mock` (stand-in models, to test the plumbing).

## 3. Bring it back

```
python -m cgen import examples/anatomy --from enhanced
```

Every section's images are replaced by the enhanced ones; depth maps land next to them. Then add `depth:` to a
layer (see docs/SHOTS.md) and re-render.
