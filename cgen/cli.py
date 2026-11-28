"""cgen: generated stills -> 2.5D animation, on a musical grid.

    cgen check   PROJECT                    validate the project (shots butt together, styles, characters, events)
    cgen plan    PROJECT [--section A]      list every image request, what is cached, and the cost of the rest
    cgen gen     PROJECT [--section A] [--shot A03] [--refs] [--provider mock] [--yes]
    cgen still   PROJECT --section A --at 21 21:6 30.5
    cgen contact PROJECT --section A        one frame per shot on one sheet
    cgen render  PROJECT --section A [--scale 0.5] [--workers 4] [--audio audio/A.wav]
    cgen prompts PROJECT --section A        write every prompt to out/prompts_A.md (to read, or paste into ChatGPT)
    cgen import  PROJECT --section A [--from FOLDER]   take hand-made images (default PROJECT/incoming/) into the cache
    cgen pack    PROJECT [--section A] [--out pack.zip]  zip the hand-made images (+ kinds.json) for enhance/enhance.py
"""
from __future__ import annotations
import argparse
import os
import sys
from pathlib import Path

from . import project as P
from .assets import Store
from .prompts import all_requests, ref_requests


def _dotenv(*dirs):
    for d in dirs:
        f = Path(d) / ".env"
        if f.exists():
            for line in f.read_text().splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cgen", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "plan", "gen", "import", "pack", "still", "contact", "render", "prompts"])
    ap.add_argument("project")
    ap.add_argument("--section", "-s", action="append")
    ap.add_argument("--shot", action="append")
    ap.add_argument("--refs", action="store_true", help="generate character reference sheets")
    ap.add_argument("--provider", help="override film.yaml image.provider (openai | mock)")
    ap.add_argument("--yes", "-y", action="store_true", help="do not ask before spending")
    ap.add_argument("--at", nargs="+", default=[])
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--workers", type=int)
    ap.add_argument("--crf", type=int, default=20)
    ap.add_argument("--audio")
    ap.add_argument("--out")
    ap.add_argument("--from", dest="src", help="import: folder of hand-made images named like ref_marek.png, corridor.png, marek_run_front_0.png")
    a = ap.parse_args(argv)
    root = Path(a.project).resolve()
    _dotenv(root, Path(__file__).resolve().parent.parent, Path.cwd())
    proj = P.load(root)
    secs = a.section or list(proj.sections)

    if a.cmd == "check":
        for s in secs:
            sec = proj.sections[s]
            proj.current = s
            n = len(all_requests(proj, [s]))
            print(f"{s}: {len(sec.shots)} shots, {sec.bars} bars, {sec.dur:.3f} s, {n} images")
            for shot in sec.shots:
                for L in shot.layers:
                    for k in ("cycle", "flicker"):
                        if L.get(k) and "events" in L[k]:
                            proj.events(L[k]["events"])
                    for op in L.get("puppet") or []:
                        (kind, o), = op.items()
                        if isinstance(o, dict) and "events" in o:
                            proj.events(o["events"])
        print("ok")
        return 0

    store = Store(proj)
    reqs = (ref_requests(proj) if a.refs else []) + ([] if a.refs and not a.shot and not a.section else all_requests(proj, secs, a.shot))
    if a.cmd in ("plan", "gen"):
        todo = [r for r in reqs if not store.have(r)]
        price = 0 if (a.provider or proj.image["provider"]) == "mock" else proj.image.get("price_per_image", 0)
        if a.cmd == "plan":
            for r in reqs:
                print(f"{'cached ' if store.have(r) else 'TO MAKE'}  {r.key:28s} {r.kind:7s} {r.size}{'  refs=' + ','.join(r.refs) if r.refs else ''}")
        print(f"{len(reqs)} images, {len(reqs) - len(todo)} cached, {len(todo)} to make, about ${len(todo) * price:.2f} at ${price}/image "
              f"({a.provider or proj.image['provider']}, {proj.image.get('model')}, {proj.image.get('quality')})")
        if a.cmd == "gen" and todo:
            if price and not a.yes:
                if input("go ahead? [y/N] ").strip().lower() != "y":
                    return 1
            for r in todo:
                store.ensure(r, a.provider)
        return 0

    if a.cmd == "import":
        from .assets import import_folder
        allreq = ref_requests(proj) + all_requests(proj, secs, a.shot)
        import_folder(store, allreq, a.src or root / "incoming")
        return 0

    if a.cmd == "pack":
        from .assets import pack_folder
        allreq = ref_requests(proj) + all_requests(proj, secs, a.shot)
        out = Path(a.out or root / "out" / "enhance_pack.zip")
        out.parent.mkdir(exist_ok=True)
        pack_folder(allreq, [a.src] if a.src else [root / "incoming"], out)
        print(out)
        return 0

    if a.cmd == "prompts":
        out = Path(a.out or root / "out" / f"prompts_{'_'.join(secs)}.md")
        out.parent.mkdir(exist_ok=True)
        with open(out, "w", encoding="utf-8") as f:
            for r in reqs:
                f.write(f"## {r.key}  ({r.kind}, {r.size}{', refs: ' + ', '.join(r.refs) if r.refs else ''})\n\n```\n{r.prompt}\n```\n\n")
        print(out)
        return 0

    from . import render as R
    if a.cmd == "still":
        for s in secs:
            for p in R.still(root, s, a.at, root / "out" / "stills", a.scale):
                print(p)
    elif a.cmd == "contact":
        for s in secs:
            print(R.contact(root, s, a.out or root / "out" / f"contact_{s}.jpg"))
    elif a.cmd == "render":
        for s in secs:
            out = Path(a.out or root / "out" / f"{s}_picture.mp4")
            R.render_section(root, s, out, a.workers, a.scale, a.crf)
            audio = a.audio or proj.sections[s].audio
            if audio and (root / audio).exists():
                final = out.with_name(out.stem.replace("_picture", "") + ".mp4")
                if final == out:                             # --out without "_picture" in it: never mux onto the input
                    final = out.with_name(out.stem + "_av.mp4")
                R.mux(out, root / audio, final)
                print(f"muxed: {final}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
