"""Loading a film project: film.yaml, styles.yaml, characters.yaml and one shot file per section.

Layout of a project folder:
    film.yaml          title, size, grid, image-generation settings, named events, sections
    styles.yaml        named looks: prompt text + grade
    characters.yaml    who appears: description, reference-sheet prompt
    shots/<SEC>.yaml   the shot list of one section
    assets/            generated images (content-addressed; safe to keep in git-lfs or out of git)
    audio/             the section mixes to mux
    out/               renders
"""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import yaml

from .grid import Grid, Events


class ProjectError(Exception):
    pass


@dataclass
class Shot:
    id: str
    bar: int
    nbars: float
    style: str
    layers: list
    camera: dict
    fx: list
    caption: dict | None
    note: str
    raw: dict
    t0: float = 0.0
    t1: float = 0.0


@dataclass
class Section:
    name: str
    bars: int
    shots: list[Shot]
    audio: str | None
    dur: float
    events: dict | None = None


@dataclass
class Project:
    root: Path
    film: dict
    styles: dict
    characters: dict
    grid: Grid
    size: tuple[int, int]
    image: dict
    library: dict = field(default_factory=dict)
    sections: dict[str, Section] = field(default_factory=dict)
    _events: dict = field(default_factory=dict)
    current: str | None = None            # the section being rendered: its own events: come first

    # -------------------------------------------------------------- events
    def events(self, name) -> Events:
        """Named event list (film.yaml -> events), or an inline spec dict."""
        if isinstance(name, dict):
            return self._build_events(name)
        key = (self.current, name)
        if key not in self._events:
            spec = None
            if self.current and self.current in self.sections:
                spec = (self.sections[self.current].events or {}).get(name)
            if spec is None:
                spec = (self.film.get("events") or {}).get(name)
            if spec is None:
                if name == "downbeats":
                    spec = {"downbeats": [1, 999]}
                elif name == "bars":
                    spec = {"bars": [1, 999]}
                else:
                    raise ProjectError(f"unknown event list '{name}' (define it under events: in film.yaml)")
            self._events[key] = self._build_events(spec)
        return self._events[key]

    def _build_events(self, spec) -> Events:
        g = self.grid
        if isinstance(spec, list):              # a union of specs, each with its own shift (e.g. a meter that flips halfway)
            return Events(sorted(t for part in spec for t in self._build_events(part).times))
        times = []
        if "downbeats" in spec:
            a, b = spec["downbeats"]; times += g.downbeats(a, b)
        if "bars" in spec:
            a, b = spec["bars"]; times += g.bar_lines(a, b)
        if "every" in spec:
            a, b, eighths = spec["every"]; times += g.every(a, b, eighths)
        if "at" in spec:
            times += [g.t(x) for x in spec["at"]]
        if "list" in spec:                      # explicit seconds, e.g. a score's revolution list
            times += [float(x) for x in spec["list"]]
        ev = Events(times)
        if "shift" in spec:
            sh = spec["shift"]
            dt = float(str(sh).split(":")[1]) * g.eighth if isinstance(sh, str) and ":" in str(sh) else float(sh)
            ev = ev.shifted(dt)
        return ev


def _load_yaml(p: Path, required=True):
    if not p.exists():
        if required:
            raise ProjectError(f"missing {p}")
        return {}
    with open(p, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load(root) -> Project:
    root = Path(root).resolve()
    film = _load_yaml(root / "film.yaml")
    styles = _load_yaml(root / "styles.yaml", required=False)
    chars = _load_yaml(root / "characters.yaml", required=False)
    library = _load_yaml(root / "library.yaml", required=False)
    g = Grid(**(film.get("grid") or {}))
    size = tuple(film.get("size", [1920, 1080]))
    image = {
        "provider": "mock", "model": "gpt-image-2", "quality": "high",
        "plate_size": "1536x1024", "cutout_size": "1024x1536", "cutout_mode": "transparent",
        "price_per_image": 0.2, "extra": {},
    }
    image.update(film.get("image") or {})
    proj = Project(root, film, styles, chars, g, size, image, library)
    for name, sec in (film.get("sections") or {}).items():
        data = _load_yaml(root / sec["shots"])
        shots = []
        for raw in data.get("shots", []):
            bar, n = (raw["bars"] if isinstance(raw["bars"], list) else [raw["bars"], 1])
            st = Shot(id=raw["id"], bar=int(bar), nbars=float(n), style=raw.get("style", "default"),
                      layers=raw.get("layers", []), camera=raw.get("camera", {}) or {}, fx=raw.get("fx", []) or [],
                      caption=raw.get("caption"), note=raw.get("note", ""), raw=raw)
            st.t0 = g.t(str(st.bar))
            st.t1 = st.t0 + g.bars(st.nbars)
            if st.style not in styles and st.style != "default":
                raise ProjectError(f"{st.id}: style '{st.style}' is not in styles.yaml")
            shots.append(st)
        shots.sort(key=lambda s: s.t0)
        for a, b in zip(shots, shots[1:]):
            if abs(a.t1 - b.t0) > 1e-6:
                raise ProjectError(f"{a.id} ends at {a.t1:.3f}s but {b.id} starts at {b.t0:.3f}s: shots must butt together")
        bars = int(sec.get("bars", round((shots[-1].t1) / g.bar) if shots else 0))
        proj.sections[name] = Section(name, bars, shots, sec.get("audio"), bars * g.bar, data.get("events"))
    return proj
