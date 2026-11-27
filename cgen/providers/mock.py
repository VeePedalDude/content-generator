"""Stand-in images for building and testing without spending anything.

Plates are a graded perspective sketch with the shot/layer key written on them; cutouts are a
silhouette figure on transparency whose limbs follow the pose index, so cycles visibly animate.
"""
from __future__ import annotations
import hashlib
import io
import math

from PIL import Image, ImageDraw, ImageFont


def _font(sz):
    for f in ("DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, sz)
        except OSError:
            pass
    return ImageFont.load_default()


def _seed(key):
    return int(hashlib.md5(key.encode()).hexdigest()[:8], 16)


def generate(req, cfg, ref_paths):
    w, h = (int(x) for x in req.size.split("x"))
    s = _seed(req.key)
    if req.kind == "plate":
        im = Image.new("RGB", (w, h))
        d = ImageDraw.Draw(im)
        tone = 20 + s % 30
        for y in range(h):
            v = int(tone + 60 * (1 - abs(y / h - 0.45) * 2) ** 2)
            d.line([(0, y), (w, y)], fill=(v, int(v * 0.95), int(v * 0.85)))
        vx, vy = w // 2 + (s % 200 - 100), int(h * 0.42)
        for k in range(18):
            a = k / 18 * 2 * math.pi
            d.line([(vx, vy), (vx + math.cos(a) * w, vy + math.sin(a) * w)], fill=(170, 160, 140), width=2)
        for k in range(1, 9):
            r = (k / 9) ** 2
            d.rectangle([vx - r * w * 0.6, vy - r * h * 0.6, vx + r * w * 0.6, vy + r * h * 0.7], outline=(200, 190, 170), width=2)
        d.text((40, 40), req.key, fill=(240, 230, 210), font=_font(42))
        mode = im
    else:
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        pose = int(req.key.rsplit("/", 1)[-1]) if req.key.rsplit("/", 1)[-1].isdigit() else 0
        ph = pose * math.pi / 2
        cx, top, u = w / 2, h * 0.12, h / 9
        ink = (24, 20, 16, 255)
        d.ellipse([cx - u * 0.55, top, cx + u * 0.55, top + u * 1.2], fill=(235, 225, 205, 255), outline=ink, width=6)
        d.polygon([(cx - u * 1.1, top + u * 1.4), (cx + u * 1.1, top + u * 1.4), (cx + u * 0.9, top + u * 4.6), (cx - u * 0.9, top + u * 4.6)], fill=ink)
        for sgn in (-1, 1):
            a = math.sin(ph) * 0.6 * sgn
            hip = (cx + sgn * u * 0.4, top + u * 4.5)
            knee = (hip[0] + math.sin(a) * u * 1.8, hip[1] + math.cos(a) * u * 1.8)
            foot = (knee[0] + math.sin(a * 0.3) * u * 1.8, knee[1] + u * 1.8)
            d.line([hip, knee, foot], fill=ink, width=int(u * 0.5), joint="curve")
            sh = (cx + sgn * u * 1.0, top + u * 1.7)
            hand = (sh[0] + math.sin(-a) * u * 1.6, sh[1] + u * 2.2)
            d.line([sh, hand], fill=ink, width=int(u * 0.38), joint="curve")
        d.text((20, h - 70), req.key, fill=(200, 60, 40, 255), font=_font(34))
        mode = im
    buf = io.BytesIO(); mode.save(buf, "PNG")
    return buf.getvalue(), {"usage": None, "endpoint": "mock"}
