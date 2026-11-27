"""OpenAI Images API provider (the model behind ChatGPT's image generation).

Needs OPENAI_API_KEY in the environment (or a .env file in the project or repo root).
Model, quality and any extra parameters come from film.yaml -> image, so a newer model name
or a new API parameter needs no code change:

    image:
      provider: openai
      model: gpt-image-2
      quality: high
      extra: {moderation: auto}

Text-only requests go to /v1/images/generations; requests with reference images go to
/v1/images/edits with every reference attached as image[].
"""
from __future__ import annotations
import base64
import json
import os
import time

import requests

API = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")


class OpenAIError(RuntimeError):
    pass


def _key():
    k = os.environ.get("OPENAI_API_KEY")
    if not k:
        raise OpenAIError("OPENAI_API_KEY is not set. Put it in your environment or in a .env file (see .env.example).")
    return k


def _post(url, retries=5, **kw):
    delay = 4.0
    for attempt in range(retries):
        r = requests.post(url, headers={"Authorization": f"Bearer {_key()}"}, timeout=600, **kw)
        if r.status_code == 200:
            return r.json()
        if r.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
            wait = float(r.headers.get("retry-after", delay))
            time.sleep(wait); delay = min(delay * 2, 60)
            continue
        try:
            msg = r.json().get("error", {}).get("message", r.text)
        except Exception:
            msg = r.text
        raise OpenAIError(f"HTTP {r.status_code}: {msg}")
    raise OpenAIError("gave up after retries")


def generate(req, cfg: dict, ref_paths: list[Path]) -> tuple[bytes, dict]:
    """Return (png bytes, usage info)."""
    params = {"model": cfg["model"], "prompt": req.prompt, "size": req.size, "n": 1}
    if cfg.get("quality"):
        params["quality"] = cfg["quality"]
    if req.transparent:
        params["background"] = "transparent"
    if cfg.get("output_format", "png"):
        params["output_format"] = cfg.get("output_format", "png")
    params.update(cfg.get("extra") or {})
    if ref_paths:
        files = [("image[]", (p.name, open(p, "rb"), "image/png")) for p in ref_paths]
        data = {k: (json.dumps(v) if isinstance(v, (dict, list)) else str(v)) for k, v in params.items()}
        try:
            out = _post(f"{API}/images/edits", data=data, files=files)
        finally:
            for _, (_, fh, _) in files:
                fh.close()
    else:
        out = _post(f"{API}/images/generations", json=params)
    item = out["data"][0]
    if item.get("b64_json"):
        png = base64.b64decode(item["b64_json"])
    elif item.get("url"):
        png = requests.get(item["url"], timeout=300).content
    else:
        raise OpenAIError("response had no image")
    return png, {"usage": out.get("usage"), "endpoint": "edits" if ref_paths else "generations"}
