"""Keyed values and easing. Every animatable property in a shot file is either a constant or a key list:

    x: 960
    zoom: [[0, 1.0], [1, 1.12, "inout"]]      # [u, value, ease]; u is 0..1 across the shot
    y:    [["21:0", 500], ["24:0", 420]]       # or grid times (absolute within the section)

Ease names: linear, in, out, inout, hold (step), smooth (smootherstep).
"""
from __future__ import annotations
import math

EASE = {
    "linear": lambda u: u,
    "in": lambda u: u * u,
    "out": lambda u: 1 - (1 - u) ** 2,
    "inout": lambda u: u * u * (3 - 2 * u),
    "smooth": lambda u: u * u * u * (u * (u * 6 - 15) + 10),
    "hold": lambda u: 0.0,
}


def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


class Keyed:
    """A value that may vary across a shot. `u` = 0..1 shot progress, `t` = section seconds."""

    def __init__(self, spec, grid=None, t0=0.0, t1=1.0):
        self.const = None
        if not isinstance(spec, list) or (spec and not isinstance(spec[0], list)):
            self.const = spec
            return
        keys = []
        for k in spec:
            at, val = k[0], k[1]
            ease = k[2] if len(k) > 2 else "inout"
            if isinstance(at, str) or (isinstance(at, (int, float)) and at > 1.0 and grid is not None and not isinstance(at, bool)):
                # a grid time: convert to shot progress
                ts = grid.t(at) if isinstance(at, str) else float(at)
                at = (ts - t0) / (t1 - t0) if t1 > t0 else 0.0
            keys.append((float(at), val, ease))
        keys.sort(key=lambda k: k[0])
        self.keys = keys

    def __call__(self, u: float):
        if self.const is not None:
            return self.const
        ks = self.keys
        if u <= ks[0][0]:
            return ks[0][1]
        for (a, va, _), (b, vb, ease) in zip(ks, ks[1:]):
            if u <= b:
                w = EASE.get(ease, EASE["inout"])(clamp((u - a) / (b - a) if b > a else 1.0))
                if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                    return va + (vb - va) * w
                return vb if w >= 1 else va
        return ks[-1][1]


def wobble(t: float, seed: float, amp: float, freq: float = 1.0) -> float:
    """Smooth, deterministic noise (sum of incommensurate sines)."""
    return amp * (0.55 * math.sin(t * freq * 2.1 + seed * 1.7) + 0.3 * math.sin(t * freq * 3.7 + seed * 4.1) + 0.15 * math.sin(t * freq * 7.3 + seed * 0.3))


def on_twos(t: float, fps: int = 24) -> float:
    """Quantize time to every second frame: character animation reads as drawn, not tweened."""
    f = math.floor(t * fps + 1e-6)
    return (f - f % 2) / fps
