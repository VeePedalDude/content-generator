"""Turning a layer's `gen:` block into image requests.

gen kinds
  plate    a full-bleed background (opaque).                         -> 1 image
  cutout   one isolated subject on a transparent background.          -> 1 image
  poses    the same subject in several poses (a cycle or key set).   -> 1 image per pose
  ref      a character reference sheet (made by `cgen gen --refs`).  -> 1 image

Characters named in a gen block are described in the prompt *and*, once their reference sheet exists,
sent as reference images so every shot draws the same person.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import hashlib
import json

KIND_TEXT = {
    "plate": "A full-bleed background plate for an animated film. Fill the whole frame edge to edge. No borders, no frame, no text, no watermark.",
    "cutout": "A single isolated subject for compositing in an animated film, centred, whole subject visible with a little space around it, on a fully transparent background. No ground, no cast shadow, no frame, no text.",
    "poses": "A single isolated subject for compositing in an animated film, centred, whole subject visible with a little space around it, on a fully transparent background. No ground, no cast shadow, no frame, no text. This is one drawing of a pose sequence: keep the character's proportions, clothes and drawing style identical to the reference; change only the pose.",
    "ref": "A character reference sheet for an animated film: the same person drawn four times side by side, full body (front, three-quarter, side, back), neutral standing pose, plain background, consistent proportions. No text labels.",
}
CHROMA = " Place the subject on a perfectly flat, uniform pure green (#00FF00) background with no gradient, no shadow and no green anywhere on the subject."


@dataclass
class Request:
    key: str                 # stable id: section/shot/layer[/pose]
    kind: str
    prompt: str
    size: str
    transparent: bool
    refs: list = field(default_factory=list)      # asset keys of reference images
    variant: int = 0
    key_holes: bool = False                       # import: also clear enclosed background (spoked wheels, rings)

    def digest(self, image_cfg: dict) -> str:
        h = hashlib.sha1(json.dumps({
            "p": self.prompt, "s": self.size, "t": self.transparent, "r": self.refs, "v": self.variant,
            "m": image_cfg.get("model"), "q": image_cfg.get("quality"), "x": image_cfg.get("extra"),
            "c": image_cfg.get("cutout_mode"),
        }, sort_keys=True).encode()).hexdigest()
        return h[:10]


def _char_text(proj, names):
    out = []
    for n in names or []:
        c = proj.characters.get(n)
        if c is None:
            raise KeyError(f"character '{n}' is not in characters.yaml")
        out.append(f"{c.get('name', n)}: {c['description'].strip()}")
    return "\n".join(out)


def compose(proj, style_name: str, kind: str, subject: str, characters=None, extra="") -> str:
    st = proj.styles.get(style_name, {})
    world = (proj.film.get("world") or "").strip()
    parts = []
    if st.get("prompt"):
        parts.append(f"Style: {st['prompt'].strip()}")
    if world:
        parts.append(f"World: {world}")
    parts.append(KIND_TEXT[kind])
    parts.append(f"Subject: {subject.strip()}")
    ct = _char_text(proj, characters)
    if ct:
        parts.append(f"Characters (draw exactly as described and as in the reference images):\n{ct}")
    if extra:
        parts.append(extra.strip())
    if st.get("negative"):
        parts.append(f"Avoid: {st['negative'].strip()}")
    return "\n\n".join(parts)


def requests_for(proj, section, shot, layer) -> list[Request]:
    if layer.get("lib"):                      # a shared asset from library.yaml, made once and reused by any shot
        name = layer["lib"]
        if name not in proj.library:
            raise KeyError(f"{shot.id}/{layer['id']}: '{name}' is not in library.yaml")
        return _requests(proj, proj.library[name], f"lib/{name}", proj.library[name].get("style", shot.style))
    g = layer.get("gen")
    if not g:
        return []
    return _requests(proj, g, f"{section}/{shot.id}/{layer['id']}", g.get("style", shot.style))


def _requests(proj, g, base, style) -> list[Request]:
    kind = g.get("kind", "plate")
    chars = g.get("characters") or ([g["character"]] if g.get("character") else [])
    img = proj.image
    chroma = img.get("cutout_mode") == "chroma"
    size = g.get("size") or (img["plate_size"] if kind == "plate" else img["cutout_size"])
    refs = [f"ref/{c}" for c in chars if proj.characters.get(c, {}).get("ref")]
    refs += [r for r in (g.get("refs") or [])]
    variant = int(g.get("variant", 0))
    if kind == "poses":
        poses = g["poses"]
        out = []
        for i, pose in enumerate(poses):
            text = compose(proj, style, "poses", f"{g['prompt']}\nPose {i + 1} of {len(poses)}: {pose}", chars, g.get("extra", ""))
            if chroma:
                text += CHROMA
            prev = [f"{base}/0"] if i > 0 and g.get("chain", True) else []   # pose 1 is the model for the rest
            out.append(Request(f"{base}/{i}", "poses", text, size, not chroma, refs + prev, variant, bool(g.get("key_holes"))))
        return out
    text = compose(proj, style, kind, g["prompt"], chars, g.get("extra", ""))
    if kind == "cutout" and chroma:
        text += CHROMA
    return [Request(base, kind, text, size, kind == "cutout" and not chroma, refs, variant, bool(g.get("key_holes")))]


def ref_requests(proj) -> list[Request]:
    out = []
    for name, c in proj.characters.items():
        r = c.get("ref")
        if not r:
            continue
        style = r.get("style", next(iter(proj.styles), "default"))
        text = compose(proj, style, "ref", r.get("prompt", c["description"]), [name])
        out.append(Request(f"ref/{name}", "ref", text, r.get("size", "1536x1024"), False, [], int(r.get("variant", 0))))
    return out


def all_requests(proj, sections=None, shots=None) -> list[Request]:
    out, seen = [], set()
    for sname, sec in proj.sections.items():
        if sections and sname not in sections:
            continue
        for shot in sec.shots:
            if shots and shot.id not in shots:
                continue
            for layer in shot.layers:
                for r in requests_for(proj, sname, shot, layer):
                    if r.key not in seen:            # a library asset used by many shots is one request
                        seen.add(r.key); out.append(r)
    return out
