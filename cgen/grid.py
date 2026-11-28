"""The rhythmic grid every cut, footfall, light pulse and music hit is placed on.

A film declares its meter once (film.yaml -> grid). Times anywhere in a project can then be written as
  "21"        bar 21, beat 0 (bars count from 1)
  "21:6"      bar 21, eighth 6
  "21:6.5"    half an eighth later
  12.5        plain seconds (a number)
Bars are local to a section unless the section declares an offset.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from bisect import bisect_right
import math


@dataclass
class Grid:
    fps: int = 24
    eighths_per_bar: int = 13
    frames_per_eighth: int = 4           # 13/8 at eighth = 360 BPM, 24 fps: one eighth is exactly 4 frames
    groups: list[int] = field(default_factory=lambda: [0, 3, 6, 8, 11])   # group downbeats (eighths) inside a bar

    @property
    def eighth(self) -> float:
        return self.frames_per_eighth / self.fps

    @property
    def bar(self) -> float:
        return self.eighths_per_bar * self.eighth

    def t(self, spec) -> float:
        """Seconds for a time spec ("bar", "bar:eighth" or seconds)."""
        if isinstance(spec, (int, float)) and not isinstance(spec, bool):
            return float(spec)
        s = str(spec).strip()
        if s.endswith("s"):
            return float(s[:-1])
        if ":" not in s and "." in s:        # "117.5" typed on the command line: seconds
            return float(s)
        if ":" in s:
            b, e = s.split(":", 1)
            return (int(b) - 1) * self.bar + float(e) * self.eighth
        return (int(s) - 1) * self.bar

    def frame(self, spec) -> int:
        return int(round(self.t(spec) * self.fps))

    def bars(self, n: float) -> float:
        return n * self.bar

    # ------------------------------------------------------------------ event lists
    def downbeats(self, b0: int, b1: int) -> list[float]:
        """Group downbeats for bars b0..b1 inclusive (where footfalls land)."""
        return [self.t(f"{b}:{g}") for b in range(b0, b1 + 1) for g in self.groups]

    def bar_lines(self, b0: int, b1: int) -> list[float]:
        return [self.t(b) for b in range(b0, b1 + 1)]

    def every(self, b0: int, b1: int, eighths: list[float]) -> list[float]:
        return [self.t(f"{b}:{e}") for b in range(b0, b1 + 1) for e in eighths]


class Events:
    """A sorted list of event times with helpers for driving motion from them."""

    def __init__(self, times):
        self.times = sorted(float(x) for x in times)

    def since(self, t: float) -> float:
        """Seconds since the most recent event at or before t (inf if none)."""
        i = bisect_right(self.times, t + 1e-9)
        return t - self.times[i - 1] if i else math.inf

    def index(self, t: float) -> int:
        """How many events have happened by t (the current step number)."""
        return bisect_right(self.times, t + 1e-9)

    def phase(self, t: float) -> tuple[int, float]:
        """(k, u): k = index of the current interval, u = 0..1 progress to the next event."""
        i = bisect_right(self.times, t + 1e-9)
        if i == 0:
            return -1, 0.0
        if i >= len(self.times):
            return i - 1, 1.0
        a, b = self.times[i - 1], self.times[i]
        return i - 1, (t - a) / (b - a) if b > a else 1.0

    def pulse(self, t: float, decay: float = 8.0) -> float:
        """1 on the event, decaying exponentially after it."""
        s = self.since(t)
        return math.exp(-s * decay) if s != math.inf else 0.0

    def shifted(self, dt: float) -> "Events":
        return Events([x + dt for x in self.times])

    def __len__(self):
        return len(self.times)
