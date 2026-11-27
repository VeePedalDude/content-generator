"""Frames -> video. Workers render contiguous frame ranges to segments (ffmpeg via a raw pipe), then the
segments are joined without re-encoding. Also: single stills, contact sheets, and muxing a section mix."""
from __future__ import annotations
import math
import multiprocessing as mp
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

from . import project as P
from .assets import Store
from .compositor import SectionRenderer


def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg is not on PATH")
    return exe


def _encode_args(fps, W, H, out, crf=20, preset="veryfast"):
    return [_ffmpeg(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
            "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", str(out)]


def _worker(args):
    root, section, f0, f1, scale, seg, crf = args
    proj = P.load(root)
    store = Store(proj)
    r = SectionRenderer(proj, section, store, scale)
    fps = proj.grid.fps
    proc = subprocess.Popen(_encode_args(fps, r.W, r.H, seg, crf), stdin=subprocess.PIPE)
    t0 = time.time()
    for f in range(f0, f1):
        proc.stdin.write(r.frame(f / fps).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed on {seg}")
    return f1 - f0, time.time() - t0


def render_section(root, section, out, workers=None, scale=1.0, crf=20, frames=None, log=print):
    proj = P.load(root)
    sec = proj.sections[section]
    fps = proj.grid.fps
    total = int(round(sec.dur * fps))
    f0, f1 = frames or (0, total)
    workers = max(1, min(workers or (os.cpu_count() or 2), f1 - f0))
    tmp = Path(tempfile.mkdtemp(prefix="cgen_"))
    step = math.ceil((f1 - f0) / workers)
    jobs = [(str(root), section, a, min(a + step, f1), scale, str(tmp / f"seg{i:03d}.mp4"), crf) for i, a in enumerate(range(f0, f1, step))]
    log(f"rendering {section}: frames {f0}-{f1} ({(f1 - f0) / fps:.2f} s) at {scale:g}x with {len(jobs)} worker(s)")
    t0 = time.time()
    if len(jobs) == 1:
        res = [_worker(jobs[0])]
    else:
        with mp.get_context("spawn").Pool(len(jobs)) as pool:
            res = pool.map(_worker, jobs)
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{j[5]}'\n" for j in jobs))
    out = Path(out); out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)], check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    n = sum(r[0] for r in res)
    log(f"done: {out} ({n} frames in {time.time() - t0:.0f} s, {(time.time() - t0) / max(n, 1):.2f} s/frame wall)")
    return out


def still(root, section, times, outdir, scale=1.0):
    proj = P.load(root)
    r = SectionRenderer(proj, section, Store(proj), scale)
    outdir = Path(outdir); outdir.mkdir(parents=True, exist_ok=True)
    paths = []
    for t in times:
        tt = proj.grid.t(t)
        p = outdir / f"{section}_{tt:07.3f}.jpg"
        Image.fromarray(r.frame(tt)).save(p, quality=90)
        paths.append(p)
    return paths


def contact(root, section, out, cols=4, scale=0.25):
    """One frame from the middle of every shot, labelled: the quickest way to review a section."""
    proj = P.load(root)
    r = SectionRenderer(proj, section, Store(proj), scale)
    from PIL import ImageDraw
    tiles = []
    for s in proj.sections[section].shots:
        im = Image.fromarray(r.frame((s.t0 + s.t1) / 2))
        ImageDraw.Draw(im).text((8, 6), f"{s.id}  bar {s.bar}", fill=(255, 60, 40))
        tiles.append(im)
    w, h = tiles[0].size
    rows = math.ceil(len(tiles) / cols)
    sheet = Image.new("RGB", (w * cols, h * rows), "white")
    for i, im in enumerate(tiles):
        sheet.paste(im, ((i % cols) * w, (i // cols) * h))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=88)
    return out


def mux(video, audio, out, crf=None):
    """Put a section's mix on its picture (audio as AAC 256k, video copied)."""
    cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
           "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return out
