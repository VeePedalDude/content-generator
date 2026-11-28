"""The 2.5D compositor: generated stills -> moving pictures, locked to the grid.

Per frame, each layer of the current shot is
  1. picked   (a single image, or one pose of a cycle advanced by events or at a fixed rate),
  2. deformed (puppet ops in the image's own space: warp, breathe, squash),
  3. placed   (anchor -> screen x/y, scale, rotation, with keyed values over the shot),
  4. filmed   (camera pan/zoom/rotation scaled by the layer's parallax; shake on events),
  5. lit      (flashes and flicker driven by events),
and composited front to back in premultiplied RGBA. Then the shot's style grade is applied
(contrast, duotone toward ink and paper, grain on twos, paper texture, vignette, and a print-style
misregistration on the first frames after a cut).

Every layer key is documented in docs/SHOTS.md.
"""
from __future__ import annotations
import math
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .motion import Keyed, clamp, wobble, on_twos
from .prompts import requests_for


def hex_rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0


def _load_rgba(path: Path) -> np.ndarray:
    """float32 premultiplied RGBA, 0..1."""
    im = np.asarray(Image.open(path).convert("RGBA")).astype(np.float32) / 255.0
    im[..., :3] *= im[..., 3:4]
    return im


def _affine(scale_x, scale_y, rot_deg, ax, ay, sx, sy):
    """Matrix mapping source px -> screen px: anchor (ax, ay) lands on (sx, sy)."""
    r = math.radians(rot_deg)
    c, s = math.cos(r), math.sin(r)
    a = np.array([[c * scale_x, -s * scale_y, 0], [s * scale_x, c * scale_y, 0]], np.float64)
    a[:, 2] = [sx, sy] - a[:, :2] @ [ax, ay]
    return a


def _then(m2, m1):
    """Compose 2x3 affines: apply m1 then m2."""
    A = np.vstack([m2, [0, 0, 1]]) @ np.vstack([m1, [0, 0, 1]])
    return A[:2]


def _camera(W, H, cx, cy, zoom, rot, par):
    """Camera as a screen-space affine, scaled by a layer's parallax (0 = pinned to screen)."""
    z = 1 + (zoom - 1) * par
    r = math.radians(rot * par)
    c, s = math.cos(r) * z, math.sin(r) * z
    C = np.array([W / 2, H / 2])
    m = np.array([[c, -s, 0], [s, c, 0]], np.float64)
    m[:, 2] = C - m[:, :2] @ (C + np.array([cx, cy]) * par)
    return m


@lru_cache(maxsize=4)
def _paper(W, H, seed=3):
    rng = np.random.default_rng(seed)
    n = np.zeros((H, W), np.float32)
    for k, amp in ((8, 0.5), (32, 0.3), (128, 0.2)):
        small = rng.standard_normal((H // k + 2, W // k + 2)).astype(np.float32)
        n += amp * cv2.resize(small, (W, H), interpolation=cv2.INTER_CUBIC)
    fib = cv2.GaussianBlur(rng.standard_normal((H, W)).astype(np.float32), (0, 0), sigmaX=6, sigmaY=0.7)
    n += 0.25 * fib / (fib.std() + 1e-6)
    return n / (n.std() + 1e-6)


@lru_cache(maxsize=2)
def _vignette(W, H):
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.sqrt(((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2)
    return np.clip(1 - 0.5 * np.maximum(0, d - 0.55) ** 2, 0, 1)


def _font(size, mono=True):
    names = (["DejaVuSansMono.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "consola.ttf", "cour.ttf"] if mono
             else ["DejaVuSerif-Italic.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf", "georgiai.ttf"])
    for f in names:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


class SectionRenderer:
    def __init__(self, proj, section_name, store, scale=1.0):
        self.proj, self.store = proj, store
        self.sec = proj.sections[section_name]
        self.name = section_name
        self.W, self.H = int(proj.size[0] * scale), int(proj.size[1] * scale)
        self.k = scale
        self.g = proj.grid
        self._img = {}
        self._keyed = {}
        self._dep = {}
        proj.current = section_name

    # ---------------------------------------------------------------- assets
    def images(self, shot, layer) -> list[np.ndarray]:
        key = (shot.id, layer["id"])
        if key in self._img:
            return self._img[key]
        paths = []
        if layer.get("src"):
            srcs = layer["src"] if isinstance(layer["src"], list) else [layer["src"]]
            paths = [self.proj.root / s for s in srcs]
        else:
            for req in requests_for(self.proj, self.name, shot, layer):
                p = self.store.path(req.key)
                if p is None:
                    raise RuntimeError(f"{req.key} has not been generated: run `cgen gen {self.proj.root} --section {self.name}`")
                paths.append(p)
        ims = [_load_rgba(p) for p in paths]
        if layer.get("depth"):                               # depth maps for parallax: sidecars from enhance.py, else a floor ramp
            self._dep[key] = [_load_depth(p, im.shape[:2]) for p, im in zip(paths, ims)]
        if layer.get("blur"):                                # depth of field, applied once
            ims = [cv2.GaussianBlur(im, (0, 0), sigmaX=layer["blur"]) for im in ims]
        self._img[key] = ims
        return ims

    def kv(self, shot, layer_id, name, spec):
        k = (shot.id, layer_id, name)
        if k not in self._keyed:
            self._keyed[k] = Keyed(spec, self.g, shot.t0, shot.t1)
        return self._keyed[k]

    # ---------------------------------------------------------------- one frame
    def shot_at(self, t):
        for s in self.sec.shots:
            if s.t0 - 1e-6 <= t < s.t1 - 1e-6:
                return s
        return self.sec.shots[-1]

    def frame(self, t: float) -> np.ndarray:
        shot = self.shot_at(t)
        if shot.raw.get("hold"):                            # a locked frame: every frame is the same frame (grain included)
            t = min(shot.t0 + 2.0 / self.g.fps, (shot.t0 + shot.t1) / 2)
        W, H = self.W, self.H
        u = (t - shot.t0) / (shot.t1 - shot.t0)
        cam = shot.camera
        V = lambda name, d: self.kv(shot, "_cam", name, cam.get(name, d))(u)
        cx, cy, zoom, rot = V("x", 0) * self.k, V("y", 0) * self.k, V("zoom", 1.0), V("rot", 0.0)
        for sh in _as_list(cam.get("shake")):
            ev = self.proj.events(sh.get("events", "downbeats"))
            p = ev.pulse(t, sh.get("decay", 9)) * sh.get("amp", 6) * self.k
            cy += p * math.sin(ev.index(t) * 2.3) ; cx += p * 0.5 * math.cos(ev.index(t) * 1.7)
        if cam.get("drift"):
            cx += wobble(t, 1, cam["drift"] * self.k, 0.4); cy += wobble(t, 2, cam["drift"] * self.k * 0.6, 0.4)

        acc = np.zeros((H, W, 4), np.float32)
        bg = self.proj.styles.get(shot.style, {}).get("grade", {}).get("ground")
        if bg:
            acc[..., :3] = hex_rgb(bg); acc[..., 3] = 1
        for layer in shot.layers:
            self.draw_layer(acc, shot, layer, t, u, (cx, cy, zoom, rot))

        rgb = acc[..., :3] + (1 - acc[..., 3:4]) * 0     # over black
        rgb = self.fx(rgb, shot, t)
        rgb = self.grade(rgb, shot, t)
        rgb = self.captions(rgb, shot, t)
        return (np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)

    # ---------------------------------------------------------------- layers
    def draw_layer(self, acc, shot, L, t, u, camv):
        lid = L["id"]
        if "from" in L and t < self.g.t(L["from"]) - 1e-6:
            return
        if "until" in L and t >= self.g.t(L["until"]) - 1e-6:
            return
        if L.get("on_events"):                              # intercut: show only on alternate events (parity 0 or 1)
            o = L["on_events"]
            if (self.proj.events(o.get("events", "downbeats")).index(t) - 1) % 2 != o.get("parity", 0):
                return
        ims = self.images(shot, L)
        if not ims:
            return
        tt = on_twos(t, self.g.fps) if L.get("on_twos", L.get("cycle") is not None) else t
        idx = 0
        cyc = L.get("cycle")
        if cyc and len(ims) > 1:
            if "events" in cyc:
                ev = self.proj.events(cyc["events"])
                k, ph = ev.phase(t)
                per = cyc.get("per_step", 1)                 # e.g. 2: contact on the footfall, passing pose half-way to the next
                idx = (k * per + int(ph * per) + cyc.get("offset", 0)) % len(ims)
            else:
                idx = int(tt * cyc.get("fps", 12)) % len(ims)
            if cyc.get("order"):
                idx = cyc["order"][idx % len(cyc["order"])] % len(ims)
        if L.get("keys"):                                   # explicit pose per time: [[time, index], ...]
            for at, i in L["keys"]:
                if t >= self.g.t(at) - 1e-6:
                    idx = int(i) % len(ims)
        src = ims[idx]
        h, w = src.shape[:2]
        V = lambda name, d: self.kv(shot, lid, name, L.get(name, d))(u)

        # puppet ops in the image's own space
        sxm, sym, dy_px, rot_add, bright = 1.0, 1.0, 0.0, 0.0, 1.0
        for op in _as_list(L.get("puppet")):
            (kind, o), = op.items()
            if kind == "bob":
                k, ph = self.proj.events(o.get("events", "downbeats")).phase(t)
                dy_px -= o.get("amp", 8) * math.sin(math.pi * ph) * self.k
            elif kind == "breathe":
                if "events" in o:
                    env = self.proj.events(o["events"]).pulse(t, o.get("decay", 3))
                else:
                    env = 0.5 + 0.5 * math.sin(2 * math.pi * t * o.get("rate", 0.3))
                sym *= 1 + o.get("amp", 0.015) * env; sxm *= 1 + o.get("amp", 0.015) * 0.4 * env
            elif kind == "squash":
                p = self.proj.events(o.get("events", "downbeats")).pulse(t, o.get("decay", 12))
                sym *= 1 - o.get("amp", 0.04) * p; sxm *= 1 + o.get("amp", 0.04) * 0.5 * p
            elif kind == "sway":
                rot_add += wobble(tt, o.get("seed", 1), o.get("amp", 1.5), o.get("freq", 0.6))
            elif kind == "jitter":                           # the drawing boils: a pixel or two, on twos
                dy_px += wobble(on_twos(t) * 37, 3, o.get("amp", 1.5) * self.k, 1)
            elif kind == "warp":
                src = _warp(src, tt, o)
            elif kind == "flash":
                bright += o.get("amount", 0.5) * self.proj.events(o.get("events", "downbeats")).pulse(t, o.get("decay", 8))
        if L.get("depth"):                                   # 2.5D: near pixels move further than far ones
            o = L["depth"]
            dx = self.kv(shot, lid, "depth.x", o.get("x", 0))(u)
            dy = self.kv(shot, lid, "depth.y", o.get("y", 0))(u)
            dz = self.kv(shot, lid, "depth.zoom", o.get("zoom", 0))(u)
            if dx or dy or dz:
                src = _depth_warp(src, self._dep[(shot.id, lid)][idx], dx, dy, dz)
        if L.get("reveal") is not None:
            rv = self.kv(shot, lid, "reveal", L["reveal"])(u)
            src = _reveal(src, rv, L.get("reveal_mode", "scan"), shot.id)
        if L.get("flicker"):
            o = L["flicker"]
            bright *= o.get("base", 0.85) + o.get("amount", 0.3) * self.proj.events(o.get("events", "downbeats")).pulse(t, o.get("decay", 6))

        fit = L.get("fit", "cover" if (L.get("gen") or {}).get("kind", "plate") == "plate" and not L.get("height") else "none")
        W, H = self.W, self.H
        if fit == "cover":
            s0 = max(W / w, H / h) * L.get("overscan", 1.12)
        elif fit == "contain":
            s0 = min(W / w, H / h)
        else:
            s0 = (V("height", 0) * self.k / h) if L.get("height") is not None else self.k
        scale = s0 * V("scale", 1.0)
        ax, ay = L.get("anchor", [0.5, 0.5] if fit != "none" else [0.5, 1.0])
        x = V("x", W / self.k / 2) * self.k
        y = V("y", H / self.k / 2 if fit != "none" else H / self.k * 0.92) * self.k + dy_px
        rot = V("rot", 0.0) + rot_add
        if L.get("tick"):                                    # a hand that steps on events: steps cycle, e.g. [6, 6, -6] = forward 2, back 1
            o = L["tick"]; n = self.proj.events(o["events"]).index(t); st = o.get("steps", [6]); per = sum(st)
            rot += (n // len(st)) * per + sum(st[: n % len(st)])
        if L.get("spin"):                                   # continuous rotation: one turn (deg) per interval between events, still after the last
            o = L["spin"]; k, ph = self.proj.events(o["events"]).phase(t)
            if k >= 0:
                rot += o.get("deg", 360) * (k + ph) * (-1 if o.get("reverse") else 1)
        flip = -1 if L.get("mirror") else 1
        M = _affine(scale * sxm * flip * V("sx", 1.0), scale * sym, rot, ax * w, ay * h, x, y)
        par = L.get("parallax", 1.0)
        C = _camera(W, H, camv[0], camv[1], camv[2], camv[3], par)
        M = _then(C, M)
        op_ = V("opacity", 1.0)
        blend = L.get("blend", "normal")

        copies = [(M, 1.0)]
        if L.get("tunnel"):                                  # infinite dolly: copies a factor apart, cross-faded
            o = L["tunnel"]; f = o.get("factor", 2.0)
            fr = (t * o.get("speed", 0.25)) % 1.0             # speed > 0 flies in, < 0 backs away (one factor per 1/|speed| s)
            ox, oy = (o.get("origin") or [W / self.k / 2, H / self.k / 2])
            ox, oy = ox * self.k, oy * self.k
            copies = []
            for j in (-1, 0, 1):                              # smallest first; the nearest copy is drawn last, fading as it passes
                z = f ** (j + fr)
                Z = np.array([[z, 0, ox - z * ox], [0, z, oy - z * oy]])
                copies.append((_then(Z, M), fr if j == -1 else 1.0 if j == 0 else 1 - fr))
        if L.get("scroll"):                                  # endless pan: tiled copies
            o = L["scroll"]                                  # px/s the picture moves (x right, y down)
            vx, vy = o.get("x", 0) * self.k, o.get("y", 0) * self.k
            tw, th = w * scale - 1.0, h * scale - 1.0       # step a pixel short: copies overlap, no hairline seam
            # mirror: every other copy flipped, so the joins always match even if the image doesn't tile
            per_x, per_y = (2 * tw if o.get("mirror") and vx else tw), (2 * th if o.get("mirror") and vy else th)
            ox, oy = (t * vx) % per_x if vx else 0.0, (t * vy) % per_y if vy else 0.0
            nx = int(math.ceil(W / max(tw, 1))) + 2 if vx else 0
            ny = int(math.ceil(H / max(th, 1))) + 2 if vy else 0
            copies = []
            for i in range(-2, nx + 1) if vx else [0]:
                for j in range(-2, ny + 1) if vy else [0]:
                    Mi = M
                    flip_x = o.get("mirror") and vx and (i % 2 != 0)
                    flip_y = o.get("mirror") and vy and (j % 2 != 0)
                    if flip_x or flip_y:                     # flip the copy about its own centre
                        cxp, cyp = w / 2, h / 2
                        F = np.array([[-1 if flip_x else 1, 0, (w if flip_x else 0)], [0, -1 if flip_y else 1, (h if flip_y else 0)]], np.float64)
                        Mi = _then(M, F)
                    T = np.array([[1, 0, ox + i * tw - (per_x if vx else 0)], [0, 1, oy + j * th - (per_y if vy else 0)]], np.float64)
                    copies.append((_then(T, Mi), 1.0))
        for Mc, a in copies:
            if a <= 0.002:
                continue
            warped = cv2.warpAffine(src, Mc, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
            alpha_mul = a * op_
            if bright != 1.0:
                warped[..., :3] *= bright
            if alpha_mul != 1.0:
                warped *= alpha_mul
            if L.get("clip"):                               # screen-space window [x0, y0, x1, y1] (design px): split screens
                x0, y0, x1, y1 = (int(round(v * self.k)) for v in L["clip"])
                m = np.zeros((H, W, 1), np.float32); m[max(0, y0):y1, max(0, x0):x1] = 1
                warped *= m
            _blend(acc, warped, blend)

    # ---------------------------------------------------------------- shot fx, grade, captions
    def fx(self, rgb, shot, t):
        for f in shot.fx:
            (kind, o), = f.items()
            if kind == "flicker":
                ev = self.proj.events(o.get("events", "downbeats"))
                rgb = rgb * (o.get("base", 0.88) + o.get("amount", 0.25) * ev.pulse(t, o.get("decay", 7)))
            elif kind == "fade":
                a = self.kv(shot, "_fx", "fade", o.get("level", 1.0))((t - shot.t0) / (shot.t1 - shot.t0))
                rgb = rgb * a + (1 - a) * hex_rgb(o.get("to", "#000000"))
            elif kind == "bloom":                            # a colour spreading from a point, like a wash dropped on the print
                uu = (t - shot.t0) / (shot.t1 - shot.t0)
                r = self.kv(shot, "_fx", "bloom_r", o.get("r", 300))(uu) * self.k
                amt = self.kv(shot, "_fx", "bloom_a", o.get("amount", 0.7))(uu)
                if r > 1 and amt > 0.002:
                    yy, xx = _grid(self.H, self.W)
                    cx, cy = o.get("at", [960, 540])
                    m = np.exp(-(((xx - cx * self.k) ** 2 + (yy - cy * self.k) ** 2) / (r * r)) ** 1.5)[..., None] * amt
                    rgb = rgb * (1 - m) + rgb * hex_rgb(o.get("color", "#9c3d3a")) * m
            elif kind == "snow":                             # flecks drifting down; on twos like everything drawn
                tt = on_twos(t, self.g.fps)
                rng = np.random.default_rng(o.get("seed", 5))
                n = o.get("count", 400)
                x0 = rng.random(n) * self.W; y0 = rng.random(n) * self.H; sp = (0.5 + rng.random(n)) * o.get("speed", 60) * self.k
                sz = (1 + rng.random(n) * o.get("size", 3)) * self.k
                xs = (x0 + np.sin(tt * 0.7 + np.arange(n)) * 10 * self.k) % self.W
                ys = (y0 + tt * sp) % self.H
                layer = np.zeros((self.H, self.W), np.float32)
                for x, y, r in zip(xs.astype(int), ys.astype(int), sz):
                    cv2.circle(layer, (int(x), int(y)), max(1, int(r)), 1.0, -1, lineType=cv2.LINE_AA)
                m = layer[..., None] * o.get("opacity", 0.85)
                rgb = rgb * (1 - m) + hex_rgb(o.get("color", "#efe6d2")) * m
            elif kind == "glow":
                ev = self.proj.events(o.get("events", "downbeats"))
                p = ev.pulse(t, o.get("decay", 5)) * o.get("amount", 0.4)
                if p > 0.003:
                    bl = cv2.GaussianBlur(rgb, (0, 0), sigmaX=24 * self.k)
                    rgb = rgb + p * bl * hex_rgb(o.get("color", "#D9A441"))
        return rgb

    def grade(self, rgb, shot, t):
        G = self.proj.styles.get(shot.style, {}).get("grade", {}) or {}
        W, H = self.W, self.H
        if G.get("contrast", 1) != 1 or G.get("gamma", 1) != 1:
            rgb = np.clip((rgb - 0.5) * G.get("contrast", 1) + 0.5, 0, 1) ** (1 / G.get("gamma", 1))
        if G.get("saturation", 1) != 1:
            l = rgb.mean(-1, keepdims=True); rgb = l + (rgb - l) * G["saturation"]
        if G.get("duotone"):                                 # map luminance between ink and paper; keep some colour (the accent)
            ink, paper = hex_rgb(G["duotone"][0]), hex_rgb(G["duotone"][1])
            l = (rgb @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
            duo = ink + (paper - ink) * l
            amt = G.get("duotone_amount", 0.85)
            chroma = rgb.max(-1, keepdims=True) - rgb.min(-1, keepdims=True)
            keep = np.clip(chroma * G.get("keep_colour", 2.5), 0, 1)       # strongly coloured areas (the amber, the green) survive
            rgb = duo * amt * (1 - keep) + rgb * (1 - amt * (1 - keep))
        if G.get("paper"):
            rgb = rgb * (1 + G["paper"] * _paper(W, H)[..., None] * 0.08)
        if G.get("grain"):
            tf = on_twos(t, self.g.fps)
            rng = np.random.default_rng(int(tf * 1000) & 0xFFFFFFFF)
            n = rng.standard_normal((H // 2, W // 2)).astype(np.float32)
            n = cv2.resize(n, (W, H), interpolation=cv2.INTER_LINEAR)
            rgb = rgb + G["grain"] * n[..., None] * 0.25
        if G.get("vignette"):
            v = _vignette(W, H)[..., None]
            rgb = rgb * (1 - G["vignette"] + G["vignette"] * v)
        if G.get("misreg"):                                  # a new impression: the colour plate lands off-register for 2 frames
            f = int((t - shot.t0) * self.g.fps + 1e-6)
            if f < 2:
                d = int((G["misreg"] if f == 0 else G["misreg"] * 0.4) * self.k)
                rgb = rgb.copy()
                rgb[..., 0] = np.roll(rgb[..., 0], d, axis=1)
                rgb[..., 2] = np.roll(rgb[..., 2], -d, axis=0)
        return rgb

    def captions(self, rgb, shot, t):
        caps = _as_list(shot.caption)
        for c in caps:
            a, b = self.g.t(c.get("from", str(shot.bar))), self.g.t(c.get("until", str(int(shot.bar + shot.nbars))))
            if not (a - 1e-6 <= t < b - 1e-6):
                continue
            mode = c.get("style", "typewriter")
            text = c["text"]
            n = len(text) if mode != "typewriter" else min(len(text), int((t - a) * c.get("cps", 14)) + 1)
            size = int(c.get("size", 30) * self.k)
            img = Image.new("L", (self.W, self.H), 0)
            d = ImageDraw.Draw(img)
            font = _font(size, mono=mode == "typewriter")
            x, y = c.get("pos", [96, 1000])
            x, y = x * self.k, y * self.k
            rng = np.random.default_rng(len(text))
            for i, ch in enumerate(text[:n]):
                d.text((x, y + rng.uniform(-1.2, 1.2) * self.k), ch, fill=int(255 * rng.uniform(0.78, 1)), font=font)
                x += d.textlength(ch, font=font)
            m = np.asarray(img).astype(np.float32)[..., None] / 255
            col = hex_rgb(c.get("color", "#ECE3CF"))
            rgb = rgb * (1 - m) + col * m
        return rgb


def _as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def _blend(acc, src, mode):
    a = src[..., 3:4]
    if mode == "normal":
        acc *= (1 - a)
        acc += src
    elif mode == "multiply":                 # darken by the layer's colour where it is opaque
        acc[..., :3] *= (1 - a) + src[..., :3]
    elif mode == "screen":
        acc[..., :3] = acc[..., :3] + src[..., :3] - acc[..., :3] * src[..., :3]
    elif mode == "add":
        acc[..., :3] += src[..., :3]
    else:
        raise ValueError(f"unknown blend '{mode}'")


def _load_depth(p, shape):
    """Depth map for an asset, 0..1 with 1 = nearest: the sidecar enhance.py made, else a ramp (top far, bottom near)."""
    from .assets import depth_path
    h, w = shape
    dp = depth_path(Path(p)) if p is not None else None
    if dp is not None and dp.exists():
        d = np.asarray(Image.open(dp), dtype=np.float32)
        d = d / (65535.0 if d.max() > 255 else 255.0)
        if d.shape != (h, w):
            d = cv2.resize(d, (w, h), interpolation=cv2.INTER_CUBIC)
        return cv2.GaussianBlur(d, (0, 0), 2)                 # soften edges so the warp does not tear outlines
    return np.repeat(np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None], w, 1)


def _depth_warp(src, d, dx, dy, dz):
    """Parallax from one still: shift by dx, dy (fractions of the image size, at the nearest depth) and push in by dz
    (extra magnification at the nearest depth). Backward mapping, so revealed areas stretch instead of tearing."""
    h, w = src.shape[:2]
    yy, xx = _grid(h, w)
    s = 1.0 + dz * d
    cx, cy = w / 2.0, h / 2.0
    mx = cx + (xx - cx) / s - dx * w * d
    my = cy + (yy - cy) / s - dy * h * d
    opaque = src.shape[2] < 4 or src[..., 3].min() > 250
    return cv2.remap(src, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR,
                     borderMode=cv2.BORDER_REPLICATE if opaque else cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))


def _warp(src, t, o):
    """Organic displacement (cables, smoke, a figure that will not hold still). Cached grid per size."""
    h, w = src.shape[:2]
    amp, freq, speed = o.get("amp", 6), o.get("freq", 3.0), o.get("speed", 1.0)
    yy, xx = _grid(h, w)
    ph = t * speed * 2 * math.pi
    axis = o.get("axis", "both")
    mx = xx + (amp * np.sin(yy / h * freq * 2 * math.pi + ph) if axis in ("x", "both") else 0)
    my = yy + (amp * np.sin(xx / w * freq * 2 * math.pi + ph * 0.8) if axis in ("y", "both") else 0)
    return cv2.remap(src, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))


def _reveal(src, p, mode, seed):
    """Show part of an image, as if being engraved or printed in: 'scan' top to bottom with a ragged
    edge, 'radial' from the centre, 'passes' in hatching bands."""
    if p >= 1:
        return src
    h, w = src.shape[:2]
    yy, xx = _grid(h, w)
    rng = np.random.default_rng(abs(hash(seed)) % 2**32)
    if mode == "radial":
        d = np.sqrt(((xx - w / 2) / w) ** 2 + ((yy - h / 2) / h) ** 2) / 0.71
    elif mode == "passes":
        d = (np.floor(yy / (h / 12)) / 12 * 0.7 + (xx / w) * 0.3)
    else:
        d = yy / h
    noise = cv2.resize(rng.random((16, 16)).astype(np.float32), (w, h)) * 0.08
    m = np.clip((p * 1.1 - (d * 0.92 + noise)) / 0.04, 0, 1)[..., None]
    return src * m


@lru_cache(maxsize=16)
def _grid(h, w):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return yy, xx
