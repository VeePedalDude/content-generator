"""Content-addressed image store.

Every request has a digest (prompt + size + model + settings + references). The file is
assets/<section>/<shot>/<layer>[_pose]__<digest>.png, and assets/manifest.json maps each key to the
current digest. Change a prompt and only that image is made again; change nothing and nothing is paid for.
Every call is appended to assets/ledger.jsonl (time, key, model, endpoint, usage, estimated cost).
"""
from __future__ import annotations
import io
import json
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter

from . import providers
from .prompts import Request


class Store:
    def __init__(self, proj):
        self.proj = proj
        self.dir = proj.root / "assets"
        self.dir.mkdir(exist_ok=True)
        self.mpath = self.dir / "manifest.json"
        self.manifest = json.loads(self.mpath.read_text()) if self.mpath.exists() else {}

    def _file(self, req: Request) -> Path:
        d = req.digest(self.proj.image)
        p = self.dir / f"{req.key.replace('/', '_')}__{d}.png"
        return p

    def path(self, key: str) -> Path | None:
        """The current file for a key, if it has been generated."""
        m = self.manifest.get(key)
        if not m:
            return None
        p = self.dir / m["file"]
        return p if p.exists() else None

    def have(self, req: Request) -> bool:
        return self._file(req).exists()

    def save_manifest(self):
        self.mpath.write_text(json.dumps(self.manifest, indent=1, sort_keys=True))

    def ensure(self, req: Request, provider: str | None = None, log=print) -> Path:
        p = self._file(req)
        if p.exists():
            self._record(req, p, cached=True)
            return p
        refs = []
        for k in req.refs:
            rp = self.path(k)
            if rp is None:
                raise RuntimeError(f"{req.key}: reference '{k}' has not been generated yet (run `cgen gen --refs` first, or generate pose 0 before the rest)")
            refs.append(rp)
        name = provider or self.proj.image["provider"]
        gen = providers.get(name)
        log(f"  generating {req.key} ({req.kind}, {req.size}{', ' + str(len(refs)) + ' refs' if refs else ''}) via {name}")
        t0 = time.time()
        png, info = gen(req, self.proj.image, refs)
        im = Image.open(io.BytesIO(png))
        im.load()
        if req.kind in ("cutout", "poses"):
            im = ensure_alpha(im, chroma=self.proj.image.get("cutout_mode") == "chroma")
        p.parent.mkdir(parents=True, exist_ok=True)
        im.save(p)
        self._record(req, p, cached=False)
        with open(self.dir / "ledger.jsonl", "a") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "key": req.key, "provider": name,
                                "model": self.proj.image.get("model"), "secs": round(time.time() - t0, 1),
                                "est_usd": 0 if name == "mock" else self.proj.image.get("price_per_image", 0),
                                **info}) + "\n")
        return p

    def _record(self, req, p, cached):
        self.manifest[req.key] = {"file": p.name, "kind": req.kind, "prompt": req.prompt, "size": req.size}
        self.save_manifest()


def ensure_alpha(im: Image.Image, chroma=False) -> Image.Image:
    """Make sure a cutout really is cut out. If the model returned an opaque image, key out the
    background: pure green when we asked for chroma, otherwise whatever flat colour fills the border."""
    im = im.convert("RGBA")
    a = np.asarray(im).astype(np.float32)
    alpha = a[..., 3]
    if (alpha < 250).mean() > 0.02:          # already has real transparency
        return im
    rgb = a[..., :3]
    if chroma:
        key = np.array([0, 255, 0], np.float32)
    else:
        border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
        key = np.median(border, axis=0)
    dist = np.sqrt(((rgb - key) ** 2).sum(-1))
    lo, hi = 30.0, 90.0
    new_a = np.clip((dist - lo) / (hi - lo), 0, 1) * 255
    if chroma:                                # despill green fringes
        g = rgb[..., 1]; m = np.maximum(rgb[..., 0], rgb[..., 2])
        rgb[..., 1] = np.where(g > m, m, g)
    out = np.dstack([rgb, new_a]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def key_background(im: Image.Image, trim: int = 3, tol: float = 38.0, feather: float = 1.2, holes: bool = False) -> Image.Image:
    """Cut a subject out of a flat paper/grey ground: only ground that is CONNECTED to the image border goes
    transparent, so light areas inside the subject (a face, a highlight) survive. Trims a few px first, since
    crops from a grid sheet often carry a sliver of gutter or panel line."""
    im = im.convert("RGB")
    a = np.asarray(im).astype(np.float32)
    if trim:
        a = a[trim:-trim, trim:-trim]
    h, w = a.shape[:2]
    # the ground is the brightest side's median: in a close-up the subject fills the other three sides
    sides = [np.median(x, axis=0) for x in (a[0], a[-1], a[:, 0], a[:, -1])]
    key = max(sides, key=lambda c: c.sum())
    near = (np.sqrt(((a - key) ** 2).sum(-1)) < tol).astype(np.uint8)
    n, lab = cv2.connectedComponents(near, connectivity=4)
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    bg = np.isin(lab, list(edge)) & (near > 0)
    if holes:                                   # objects with openings (a spoked wheel): enclosed ground goes too
        sizes = np.bincount(lab.ravel())
        big = [i for i in range(1, n) if sizes[i] > 0.0003 * h * w]
        bg |= np.isin(lab, big) & (near > 0)
    alpha = (~bg).astype(np.float32)
    alpha = cv2.morphologyEx(alpha, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))       # drop specks of paper grain
    if feather:
        alpha = cv2.GaussianBlur(alpha, (0, 0), feather)
    # where the subject runs off the edge of the crop (a sleeve, a coat in a close-up), fade it out over 12% instead
    # of leaving a hard straight cut that would show in the shot
    # (not the top: a head cropped at the top of a close-up should leave frame, not dissolve)
    for side, line in (("bottom", alpha[-1]), ("left", alpha[:, 0]), ("right", alpha[:, -1])):
        if (line > 0.5).mean() > 0.15:
            n = max(2, int(0.12 * (h if side in ("top", "bottom") else w)))
            ramp = np.linspace(0, 1, n, dtype=np.float32) ** 1.5
            if side == "top": alpha[:n] *= ramp[:, None]
            elif side == "bottom": alpha[-n:] *= ramp[::-1, None]
            elif side == "left": alpha[:, :n] *= ramp[None, :]
            else: alpha[:, -n:] *= ramp[None, ::-1]
    rgba = np.dstack([a, alpha * 255]).clip(0, 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def upscale(im: Image.Image, long_side: int) -> Image.Image:
    """Enlarge small hand-made images to working size: Lanczos, then a light unsharp mask so the
    hatching stays crisp. (A proper ML upscaler would do better; this keeps the pipeline dependency-free.)"""
    w, h = im.size
    k = long_side / max(w, h)
    if k <= 1.05:
        return im
    big = im.resize((round(w * k), round(h * k)), Image.LANCZOS)
    return big.filter(ImageFilter.UnsharpMask(radius=2.2, percent=60, threshold=2))


def file_name(key: str) -> str:
    """The name a hand-made image goes by: lib/marek_run_front/2 -> marek_run_front_2, ref/marek -> ref_marek."""
    k = key[4:] if key.startswith("lib/") else key
    return k.replace("/", "_")


def depth_path(p: Path) -> Path:
    """Where an asset's depth map lives (written by import from enhance.py output)."""
    return p.with_name(p.stem + ".depth.png")


def import_folder(store: "Store", reqs, folder, log=print, upscale_to=True):
    """Take images made by hand (e.g. in ChatGPT) from a folder, named by file_name(), into the cache as if generated."""
    folder = Path(folder)
    have = {p.stem.lower(): p for p in folder.rglob("*") if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")
            and not p.stem.lower().endswith(".depth")}
    done, missing = [], []
    for req in reqs:
        src = have.get(file_name(req.key).lower())
        if src is None:
            missing.append(file_name(req.key)); continue
        im = Image.open(src); im.load()
        target = max(int(x) for x in req.size.split("x"))
        if req.kind in ("cutout", "poses"):
            has_alpha = im.mode in ("RGBA", "LA") and (np.asarray(im.convert("RGBA"))[..., 3] < 250).mean() > 0.02
            im = im if has_alpha else key_background(im, holes=getattr(req, "key_holes", False))
        if upscale_to:
            im = upscale(im, target)
        p = store._file(req)
        im.save(p)
        dsrc = src.with_name(src.stem + ".depth.png")              # from enhance.py: 16-bit, white = near
        if dsrc.exists():
            d = Image.open(dsrc); d.load()
            d = d.convert("I;16") if d.mode not in ("I;16", "I") else d
            d.resize(im.size, Image.BICUBIC).save(depth_path(p))
        store._record(req, p, cached=False)
        with open(store.dir / "ledger.jsonl", "a") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"), "key": req.key, "provider": "import", "from": src.name}) + "\n")
        done.append(req.key)
    log(f"imported {len(done)}, missing {len(missing)}" + (": " + ", ".join(missing) if missing else ""))
    return done, missing


def pack_folder(reqs, folders, out_zip, log=print):
    """Gather the newest hand-made image for every request (by file_name) from folders into a zip, with
    kinds.json, for enhance/enhance.py."""
    import zipfile
    found = {}
    for folder in folders:
        for p in Path(folder).rglob("*"):
            if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") and not p.stem.lower().endswith(".depth"):
                k = p.stem.lower()
                if k not in found or p.stat().st_mtime > found[k].stat().st_mtime:
                    found[k] = p
    kinds, missing = {}, []
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for r in reqs:
            name = file_name(r.key)
            src = found.get(name.lower())
            if src is None:
                missing.append(name); continue
            if name in kinds:
                continue
            kinds[name] = "ref" if r.key.startswith("ref/") else r.kind
            z.write(src, f"pack/{name}{src.suffix.lower()}")
        z.writestr("pack/kinds.json", json.dumps(kinds, indent=1, sort_keys=True))
    log(f"packed {len(kinds)} images into {out_zip}" + (f"; no hand-made file for {len(missing)}: " + ", ".join(missing) if missing else ""))
    return kinds, missing
