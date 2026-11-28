#!/usr/bin/env python3
"""enhance.py: make hand-made stills film-ready, on a PC or in Google Colab.

    python enhance.py PACK_DIR_OR_ZIP OUT_DIR [--steps upscale,depth,cutout] [--device auto|cpu|cuda] [--mock]

For every image in the pack (made by `python -m cgen pack`):
  upscale  Real-ESRGAN x4plus (via spandrel), tiled so it fits in little memory. Skipped for images whose long side
           is already >= --min-long (1536 by default). Output: NAME.png at up to 4x, capped at --max-long.
  cutout   rembg (isnet-general-use) for images listed as cutout/poses in the pack's kinds.json: NAME.png gets a
           real alpha channel, so cgen no longer has to key the paper colour out itself.
  depth    Depth Anything V2 Small (Apache-2.0): NAME.depth.png, 16-bit greyscale, white = near. cgen uses it for
           parallax camera moves (the `depth:` layer key).
Then zip OUT_DIR and give it to `python -m cgen import PROJECT --from OUT_DIR` (all sections).

Models download on first use and are cached: Real-ESRGAN from GitHub releases, rembg's model from GitHub,
Depth Anything from Hugging Face (public, no account needed). Everything runs on the CPU if there is no
NVIDIA card; that is slow for upscaling (tens of seconds per image) but fine for a batch you leave running.
--mock replaces every model with a simple stand-in (Lanczos, a gradient, the paper key), for testing the plumbing.
"""
import argparse, json, os, sys, time, zipfile, tempfile, urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

ESRGAN_URL = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth"
DEPTH_MODEL = "depth-anything/Depth-Anything-V2-Small-hf"
CACHE = Path(os.environ.get("CGEN_ENHANCE_CACHE", Path.home() / ".cache" / "cgen-enhance"))


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ------------------------------------------------------------------ models (loaded lazily, once)
class Upscaler:
    def __init__(self, device, mock=False, tile=256):
        self.mock, self.tile = mock, tile
        if mock:
            return
        import torch
        from spandrel import ModelLoader
        CACHE.mkdir(parents=True, exist_ok=True)
        w = CACHE / "RealESRGAN_x4plus.pth"
        if not w.exists():
            log("downloading Real-ESRGAN weights (64 MB) ...")
            urllib.request.urlretrieve(ESRGAN_URL, w)
        self.torch = torch
        self.model = ModelLoader().load_from_file(str(w)).to(device).eval()
        self.device = device
        self.scale = self.model.scale

    def __call__(self, im: Image.Image) -> Image.Image:
        if self.mock:
            return im.resize((im.width * 4, im.height * 4), Image.LANCZOS)
        torch = self.torch
        rgb = np.asarray(im.convert("RGB"), dtype=np.float32) / 255.0
        h, w = rgb.shape[:2]
        s, T, pad = self.scale, self.tile, 16
        out = np.zeros((h * s, w * s, 3), np.float32)
        for y0 in range(0, h, T):
            for x0 in range(0, w, T):
                ya, xa = max(0, y0 - pad), max(0, x0 - pad)
                yb, xb = min(h, y0 + T + pad), min(w, x0 + T + pad)
                t = torch.from_numpy(rgb[ya:yb, xa:xb].transpose(2, 0, 1).copy())[None].to(self.device)
                with torch.no_grad():
                    r = self.model(t)[0].clamp(0, 1).cpu().numpy().transpose(1, 2, 0)
                cy, cx = (y0 - ya) * s, (x0 - xa) * s
                th, tw = (min(h, y0 + T) - y0) * s, (min(w, x0 + T) - x0) * s
                out[y0 * s:y0 * s + th, x0 * s:x0 * s + tw] = r[cy:cy + th, cx:cx + tw]
        return Image.fromarray((out * 255 + 0.5).astype(np.uint8))


class Depth:
    def __init__(self, device, mock=False):
        self.mock = mock
        if mock:
            return
        from transformers import pipeline
        self.pipe = pipeline("depth-estimation", model=DEPTH_MODEL, device=0 if device == "cuda" else -1)

    def __call__(self, im: Image.Image) -> np.ndarray:
        """-> float32 HxW in 0..1, 1 = nearest."""
        if self.mock:
            h, w = im.height, im.width
            return np.repeat(np.linspace(0, 1, h, dtype=np.float32)[:, None], w, 1)   # the floor comes toward us
        d = np.asarray(self.pipe(im.convert("RGB"))["predicted_depth"].squeeze().cpu().numpy(), np.float32)
        d = np.asarray(Image.fromarray(d).resize(im.size, Image.BICUBIC), np.float32)
        lo, hi = np.percentile(d, 1), np.percentile(d, 99)
        return np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1)                    # Depth Anything: larger = nearer


class Cutout:
    def __init__(self, mock=False):
        self.mock = mock
        if mock:
            return
        from rembg import new_session
        self.session = new_session("isnet-general-use")

    def __call__(self, im: Image.Image) -> Image.Image:
        if self.mock:
            a = np.asarray(im.convert("RGB"), np.float32)
            key = np.median(a[0], axis=0)
            alpha = (np.sqrt(((a - key) ** 2).sum(-1)) > 38).astype(np.uint8) * 255
            out = im.convert("RGBA"); out.putalpha(Image.fromarray(alpha)); return out
        from rembg import remove
        return remove(im.convert("RGB"), session=self.session)


# ------------------------------------------------------------------ the batch
def open_pack(src: Path) -> Path:
    if src.is_file() and src.suffix == ".zip":
        d = Path(tempfile.mkdtemp(prefix="cgen_pack_"))
        with zipfile.ZipFile(src) as z:
            z.extractall(d)
        subs = [p for p in d.iterdir() if p.is_dir()]
        return subs[0] if len(subs) == 1 and not any(d.glob("*.png")) else d
    return src


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pack"); ap.add_argument("out")
    ap.add_argument("--steps", default="upscale,depth,cutout")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--min-long", type=int, default=1536, help="skip upscaling images already this big")
    ap.add_argument("--max-long", type=int, default=2400, help="cap the long side after upscaling")
    ap.add_argument("--only", default="", help="comma-separated file stems to process (default: all)")
    ap.add_argument("--mock", action="store_true")
    a = ap.parse_args(argv)

    steps = {s.strip() for s in a.steps.split(",") if s.strip()}
    pack, out = open_pack(Path(a.pack)), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    kinds = json.loads((pack / "kinds.json").read_text()) if (pack / "kinds.json").exists() else {}
    files = sorted(p for p in pack.rglob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and not p.stem.endswith(".depth"))
    if a.only:
        keep = {s.strip() for s in a.only.split(",")}
        files = [p for p in files if p.stem in keep]

    device = a.device
    if device == "auto":
        try:
            import torch
            device = "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            device = "cpu"
    log(f"{len(files)} images, steps: {', '.join(sorted(steps))}, device: {device}{' (mock models)' if a.mock else ''}")
    up = Upscaler(device, a.mock) if "upscale" in steps else None
    dp = Depth(device, a.mock) if "depth" in steps else None
    cu = Cutout(a.mock) if "cutout" in steps else None

    report = {}
    for i, f in enumerate(files, 1):
        t0 = time.time()
        name = f.stem
        im = Image.open(f); im.load()
        done = []
        if up and max(im.size) < a.min_long:
            im = up(im.convert("RGB")); done.append("upscaled")
            if max(im.size) > a.max_long:
                k = a.max_long / max(im.size)
                im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
        if cu and kinds.get(name) in ("cutout", "poses"):
            im = cu(im); done.append("cut out")
        im.save(out / f"{name}.png")
        if dp and kinds.get(name, "plate") != "ref":
            d = dp(im)
            Image.fromarray((d * 65535).astype(np.uint16)).save(out / f"{name}.depth.png"); done.append("depth")
        report[name] = {"size": list(im.size), "did": done, "seconds": round(time.time() - t0, 1)}
        log(f"[{i}/{len(files)}] {name}: {', '.join(done) or 'copied'} ({report[name]['seconds']} s)")
    (out / "enhance_report.json").write_text(json.dumps(report, indent=1))
    log(f"done: {out}")
    return report


if __name__ == "__main__":
    main()
