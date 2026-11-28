"""Run with: python -m pytest -q"""
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from cgen.grid import Grid, Events
from cgen.motion import Keyed
from cgen import project as P
from cgen.assets import Store, ensure_alpha
from cgen.prompts import all_requests, ref_requests
from cgen.compositor import SectionRenderer

EX = Path(__file__).resolve().parent.parent / "examples" / "anatomy"


def test_grid_lands_on_whole_frames():
    g = Grid()
    assert g.eighth == pytest.approx(4 / 24)
    assert g.frame("21") == 1040            # the cut to the Composite
    assert g.frame("49") == 2496            # the doors
    assert g.frame("21:6") == 1040 + 24
    assert g.t(12.5) == 12.5                # plain numbers are seconds
    assert g.t("117.5") == 117.5            # and so is a decimal typed as text


def test_events_phase_and_pulse():
    g = Grid()
    ev = Events(g.downbeats(1, 2))
    k, u = ev.phase(g.t("1:1.5"))
    assert k == 0 and u == pytest.approx(0.5)
    assert ev.pulse(g.t("1:3")) == pytest.approx(1.0)
    assert ev.index(g.t("2:0")) == 6


def test_keyed_values():
    k = Keyed([[0, 0.0], [1, 10.0, "linear"]])
    assert k(0.5) == pytest.approx(5.0)
    assert Keyed(3)(0.7) == 3
    g = Grid()
    k2 = Keyed([["2", 0.0], ["3", 1.0, "linear"]], g, g.t("1"), g.t("5"))
    assert k2(0.375) == pytest.approx(0.5)


@pytest.fixture(scope="module")
def proj_copy(tmp_path_factory):
    d = tmp_path_factory.mktemp("proj") / "anatomy"
    shutil.copytree(EX, d, ignore=shutil.ignore_patterns("assets", "out", "audio"))
    return d


def test_project_loads_and_shots_butt(proj_copy):
    proj = P.load(proj_copy)
    sec = proj.sections["A"]
    assert len(sec.shots) == 23
    assert sec.shots[0].t0 == 0 and sec.shots[-1].t1 == pytest.approx(55 * proj.grid.bar)


def test_library_assets_are_requested_once(proj_copy):
    proj = P.load(proj_copy)
    keys = [r.key for r in all_requests(proj, ["A"])]
    assert len(keys) == len(set(keys))
    assert "lib/corridor" in keys and "lib/marek_run_front/3" in keys
    pose1 = next(r for r in all_requests(proj, ["A"]) if r.key == "lib/marek_run_front/1")
    assert "ref/marek" in pose1.refs and "lib/marek_run_front/0" in pose1.refs


def test_mock_generation_and_render(proj_copy):
    proj = P.load(proj_copy)
    store = Store(proj)
    for r in ref_requests(proj) + all_requests(proj, ["A"]):
        store.ensure(r, "mock", log=lambda *_: None)
    again = Store(P.load(proj_copy))
    assert all(again.have(r) for r in all_requests(proj, ["A"]))           # cached, nothing to remake
    rnd = SectionRenderer(proj, "A", store, 0.25)
    f = rnd.frame(proj.grid.t("21:0"))
    assert f.shape == (270, 480, 3) and f.dtype == np.uint8
    hit = rnd.frame(proj.grid.t("49:0"))
    assert hit.mean() > 150                                                   # the light at the doors


def test_alpha_keying():
    im = Image.new("RGB", (64, 64), (250, 250, 250))
    im.paste((10, 10, 10), (20, 20, 44, 44))
    out = np.asarray(ensure_alpha(im))
    assert out[0, 0, 3] == 0 and out[32, 32, 3] == 255


def test_openai_request_shapes(monkeypatch, tmp_path):
    """No network: check what would be sent for a text-only request and for one with references."""
    import base64, io
    from cgen.providers import openai_images as O
    from cgen.prompts import Request
    buf = io.BytesIO(); Image.new("RGBA", (8, 8)).save(buf, "PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    calls = []

    class R:
        status_code = 200
        headers = {}
        def json(self): return {"data": [{"b64_json": b64}]}

    def fake_post(url, **kw):
        calls.append((url, kw)); return R()
    monkeypatch.setattr(O.requests, "post", fake_post)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    cfg = {"model": "gpt-image-2", "quality": "low", "extra": {"moderation": "auto"}}
    O.generate(Request("a", "cutout", "p", "1024x1536", True), cfg, [])
    url, kw = calls[-1]
    assert url.endswith("/images/generations") and kw["json"]["background"] == "transparent" and kw["json"]["moderation"] == "auto"
    ref = tmp_path / "r.png"; Image.new("RGB", (8, 8)).save(ref)
    O.generate(Request("b", "poses", "p", "1024x1536", True, ["ref/x"]), cfg, [ref, ref])
    url, kw = calls[-1]
    assert url.endswith("/images/edits") and [f[0] for f in kw["files"]] == ["image[]", "image[]"] and kw["data"]["model"] == "gpt-image-2"


def test_import_hand_made_images(proj_copy, tmp_path):
    from cgen.assets import import_folder, file_name
    proj = P.load(proj_copy)
    store = Store(proj)
    inc = tmp_path / "incoming"; inc.mkdir()
    Image.new("RGB", (300, 200), (40, 40, 40)).save(inc / "corridor.png")
    im = Image.new("RGB", (200, 300), (230, 230, 230)); im.paste((10, 10, 10), (80, 80, 120, 260)); im.save(inc / "marek_run_front_2.png")
    reqs = all_requests(proj, ["A"])
    done, missing = import_folder(store, reqs, inc, log=lambda *_: None)
    assert set(done) == {"lib/corridor", "lib/marek_run_front/2"} and file_name("ref/marek") == "ref_marek"
    cut = np.asarray(Image.open(store.path("lib/marek_run_front/2")))
    assert cut[0, 0, 3] == 0                      # grey ground keyed out


def test_key_background_keeps_light_inside_subject():
    from cgen.assets import key_background
    im = Image.new("RGB", (120, 160), (236, 228, 212))                  # cream paper
    im.paste((20, 18, 15), (30, 20, 90, 150))                          # dark coat
    im.paste((236, 228, 212), (50, 40, 70, 60))                        # a pale face INSIDE the coat, same tone as the paper
    a = np.asarray(key_background(im, trim=0, feather=0))[..., 3]
    assert a[5, 5] == 0 and a[50, 60] == 255 and a[100, 60] == 255     # ground gone, face and coat kept


def test_mirrored_scroll_covers_the_frame(tmp_path):
    """A portrait plate scrolled sideways must leave no gaps, at any time."""
    import yaml
    from cgen.compositor import SectionRenderer
    d = tmp_path / "p"; (d / "shots").mkdir(parents=True)
    Image.new("RGB", (300, 400), (200, 30, 30)).save(d / "wall.png")
    (d / "film.yaml").write_text(yaml.safe_dump({"size": [640, 360], "sections": {"S": {"shots": "shots/S.yaml", "bars": 2}}}))
    (d / "shots" / "S.yaml").write_text(yaml.safe_dump({"shots": [{"id": "S1", "bars": [1, 2], "layers": [
        {"id": "w", "src": "wall.png", "fit": "none", "height": 360, "anchor": [0, 0], "x": 0, "y": 0, "scroll": {"x": 333, "mirror": True}}]}]}))
    proj = P.load(d)
    r = SectionRenderer(proj, "S", Store(proj))
    for t in (0.0, 0.37, 1.9, 3.1):
        f = r.frame(t)
        assert f[..., 0].min() > 120, t           # red everywhere: no black gap at any column


def test_spin_clip_and_intercut(tmp_path):
    import yaml
    from cgen.compositor import SectionRenderer
    d = tmp_path / "p"; (d / "shots").mkdir(parents=True)
    Image.new("RGB", (64, 64), (200, 30, 30)).save(d / "red.png")
    Image.new("RGB", (64, 64), (30, 30, 200)).save(d / "blue.png")
    (d / "film.yaml").write_text(yaml.safe_dump({"size": [320, 180], "sections": {"S": {"shots": "shots/S.yaml", "bars": 2}},
                                                 "events": {"revs": {"list": [0.0, 1.0, 3.0]}}}))
    (d / "shots" / "S.yaml").write_text(yaml.safe_dump({"shots": [{"id": "S1", "bars": [1, 2], "layers": [
        {"id": "a", "src": "red.png", "fit": "cover", "on_events": {"events": "downbeats", "parity": 0}},
        {"id": "b", "src": "blue.png", "fit": "cover", "on_events": {"events": "downbeats", "parity": 1}, "clip": [160, 0, 320, 180]}]}]}))
    proj = P.load(d)
    r = SectionRenderer(proj, "S", Store(proj))
    g = proj.grid
    f0 = r.frame(g.t("1:1"))                      # after downbeat 1 (index 1): parity 0 -> red, blue hidden
    f1 = r.frame(g.t("1:4"))                      # after downbeat 2: parity 1 -> blue, but only on the right half
    assert f0[90, 80, 0] > 120 and f0[90, 240, 2] < 120
    assert f1[90, 240, 2] > 120 and f1[90, 80].max() < 40
    from cgen.grid import Events
    ev = Events([0.0, 1.0, 3.0])
    assert ev.phase(2.0) == (1, 0.5) and ev.phase(5.0)[1] == 1.0     # spin: 1.5 turns at t=2, held after the last


def test_key_holes_clears_enclosed_ground():
    from cgen.assets import key_background
    im = Image.new("RGB", (100, 100), (236, 228, 212))
    from PIL import ImageDraw
    d = ImageDraw.Draw(im); d.ellipse((10, 10, 90, 90), outline=(20, 20, 20), width=8); d.line((50, 10, 50, 90), fill=(20, 20, 20), width=8)
    a0 = np.asarray(key_background(im, trim=0, feather=0))[..., 3]
    a1 = np.asarray(key_background(im, trim=0, feather=0, holes=True))[..., 3]
    assert a0[50, 30] == 255 and a1[50, 30] == 0 and a1[50, 50] == 255     # gap between spokes: kept by default, cleared with holes


def test_hold_locks_every_frame(tmp_path):
    import yaml
    from cgen.compositor import SectionRenderer
    d = tmp_path / "p"; (d / "shots").mkdir(parents=True)
    Image.new("RGB", (64, 64), (120, 120, 120)).save(d / "grey.png")
    (d / "styles.yaml").write_text(yaml.safe_dump({"s": {"prompt": "x", "grade": {"grain": 0.2, "misreg": 4}}}))
    (d / "film.yaml").write_text(yaml.safe_dump({"size": [160, 90], "sections": {"S": {"shots": "shots/S.yaml", "bars": 2}}}))
    (d / "shots" / "S.yaml").write_text(yaml.safe_dump({"shots": [
        {"id": "S1", "bars": [1, 1], "style": "s", "layers": [{"id": "a", "src": "grey.png", "fit": "cover"}]},
        {"id": "S2", "bars": [2, 1], "style": "s", "hold": True, "camera": {"zoom": [[0, 1.0], [1, 2.0]]},
         "layers": [{"id": "a", "src": "grey.png", "fit": "cover"}]}]}))
    proj = P.load(d)
    r = SectionRenderer(proj, "S", Store(proj))
    g = proj.grid
    assert not np.array_equal(r.frame(g.t("1:2")), r.frame(g.t("1:9")))          # grain moves in an ordinary shot
    assert np.array_equal(r.frame(g.t("2:0")), r.frame(g.t("2:12")))             # a held shot is one frame, grain and all


def test_event_union_with_shifts(tmp_path):
    import yaml
    d = tmp_path / "p"; (d / "shots").mkdir(parents=True)
    (d / "styles.yaml").write_text(yaml.safe_dump({"s": {"prompt": "x"}}))
    (d / "film.yaml").write_text(yaml.safe_dump({"size": [160, 90], "sections": {"S": {"shots": "shots/S.yaml", "bars": 4}}}))
    (d / "shots" / "S.yaml").write_text(yaml.safe_dump({"events": {"st": [
        {"every": [1, 1, [0, 3]], "shift": "0:1"}, {"every": [3, 3, [0, 2]], "shift": "0:-1"}]},
        "shots": [{"id": "S1", "bars": [1, 4], "style": "s", "layers": []}]}))
    proj = P.load(d); proj.current = "S"
    g = proj.grid
    assert proj.events("st").times == pytest.approx([g.t("1:1"), g.t("1:4"), g.t("2:12"), g.t("3:1")])


def test_depth_warp_moves_near_more_than_far():
    from cgen.compositor import _depth_warp
    h, w = 64, 128
    src = np.zeros((h, w, 4), np.uint8); src[..., 3] = 255
    src[:, ::8, :3] = 255                                          # vertical stripes
    d = np.zeros((h, w), np.float32); d[h // 2:] = 1.0             # bottom half near, top half far
    out = _depth_warp(src, d, 0.05, 0, 0)
    assert np.array_equal(out[: h // 2 - 2], src[: h // 2 - 2])    # far: unmoved
    assert not np.array_equal(out[h // 2 + 2:], src[h // 2 + 2:])  # near: shifted
    assert out[..., 3].min() == 255                                # opaque plate: edges stretch, no holes


def test_pack_enhance_mock_import_with_depth(tmp_path):
    import zipfile, sys as _s
    root = Path(__file__).resolve().parent.parent
    _s.path.insert(0, str(root / "enhance"))
    import enhance
    # a tiny hand-made set: one plate, one cut-out on paper
    inc = tmp_path / "incoming"; inc.mkdir()
    Image.new("RGB", (120, 80), (200, 190, 170)).save(inc / "hall.png")
    fig = Image.new("RGB", (60, 90), (236, 228, 210)); fig.paste((20, 20, 20), (20, 10, 40, 80)); fig.save(inc / "man.png")
    from cgen.prompts import Request
    from cgen.assets import pack_folder
    reqs = [Request("lib/hall", "plate", "x", "1536x1024", False, [], 0), Request("lib/man", "cutout", "x", "1024x1536", True, [], 0)]
    z = tmp_path / "pack.zip"
    kinds, missing = pack_folder(reqs, [inc], z, log=lambda *a: None)
    assert kinds == {"hall": "plate", "man": "cutout"} and not missing
    out = tmp_path / "enh"
    rep = enhance.main([str(z), str(out), "--mock"])
    assert rep["hall"]["did"] == ["upscaled", "depth"] and rep["man"]["did"] == ["upscaled", "cut out", "depth"]
    assert Image.open(out / "man.png").mode == "RGBA" and Image.open(out / "hall.png").size == (480, 320)
    assert (out / "hall.depth.png").exists()


def test_colab_notebook_carries_current_enhance_py():
    import json as _j
    root = Path(__file__).resolve().parent.parent / "enhance"
    nb = _j.loads((root / "enhance_colab.ipynb").read_text())
    embedded = "".join(c["source"] for c in nb["cells"] if "%%writefile enhance.py" in "".join(c["source"]))
    assert embedded.split("\n", 1)[1] == (root / "enhance.py").read_text(), "regenerate enhance_colab.ipynb"
