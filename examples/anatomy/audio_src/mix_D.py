"""Section D mix: ambient M01 + British voice lines, music ducked under speech, -14 LUFS integrated, -1 dBTP ceiling.
usage: python3 mix_D.py <music.wav> <voices_dir> <out.wav>"""
import sys, json, numpy as np, soundfile as sf, pyloudnorm as pyln

BAR = 13 / 6
bt = lambda b, e=0: (b - 1) * BAR + e / 6
# line id -> start (s). Each sits on the shot it belongs to; none crosses a cut into the Composite or a silence.
CUES = {"D-01": bt(2), "D-02": bt(7, 3), "D-03": bt(13, 3), "D-04": bt(16, 3), "D-05": bt(25, 3), "D-06": bt(33, 2),
        "D-07t": bt(35, 3), "D-07": bt(38, 2), "D-08": bt(41, 0.2), "D-08_marek": bt(41, 0.2),
        "D-09": bt(44, 2), "D-10": bt(49, 2), "D-11": bt(52, 1), "D-12": bt(65, 2), "D-13": bt(71, 2), "D-14": bt(77, 3), "D-15": bt(80, 4)}
GAIN = {"D-07t": 0.55, "D-08": 0.8, "D-08_marek": 0.8}
SIL = (bt(43, 0.5), bt(43, 0.5) + 2.0)      # the film's centre: 2.0 s of absolute silence
DUR = 85 * BAR
from scipy.signal import fftconvolve, butter, sosfilt
import importlib.util
def wsola_fit(v, length):
    src = open(sys.path[0] + "/composite_voice.py").read().split("args = [a for a")[0]
    ns = {}; exec(src, ns); return ns["wsola"](v, length / len(v))
def thought(v):
    """Irena's line before she says it: heard inside Marek's head. Low-passed, close, with a short dark tail."""
    v = sosfilt(butter(4, 1800, "low", fs=SR, output="sos"), v)
    ir = np.random.default_rng(4).standard_normal(int(0.9 * SR)) * np.exp(-np.arange(int(0.9 * SR)) / (0.22 * SR))
    w = np.pad(fftconvolve(v, ir), (0, 1)); w *= np.abs(v).max() / (np.abs(w).max() + 1e-9)
    return np.concatenate([v, np.zeros(len(ir))]) * 0.6 + w * 0.5
SR = 48000

music, sr = sf.read(sys.argv[1], always_2d=True); assert sr == SR
music = music[: int(DUR * SR)]
music = np.pad(music, ((0, int(DUR * SR) - len(music)), (0, 0)))
vo = np.zeros(len(music))
for k, t in CUES.items():
    v, s2 = sf.read(f"{sys.argv[2]}/{k.rstrip('t') if k.endswith('t') else k}.wav", always_2d=True); assert s2 == SR
    v = v.mean(1)
    if k == "D-07t": v = thought(v)
    if k.startswith("D-08"): v = wsola_fit(v, int((SIL[0] - t - 0.12) * SR))      # together, and done before the silence
    v = v * GAIN.get(k, 1.0); i = int(t * SR); n = min(len(v), len(vo) - i)
    assert not (t < SIL[1] and t + n / SR > SIL[0]), k
    vo[i:i + n] += v[:n]

meter = pyln.Meter(SR)
# voice sits ~10 dB over the music bed
lm, lv = meter.integrated_loudness(music), meter.integrated_loudness(np.stack([vo, vo], 1))
vo *= 10 ** ((lm + 10 - lv) / 20)
# ducking: envelope of the voice (attack 30 ms, release 400 ms, look-ahead 60 ms), 6 dB of gain reduction
env = np.abs(vo); a, r = np.exp(-1 / (0.03 * SR)), np.exp(-1 / (0.4 * SR))
e = np.zeros_like(env); x = 0.0
for i in range(len(env)):
    c = env[i]; x = a * x + (1 - a) * c if c > x else r * x + (1 - r) * c; e[i] = x
la = int(0.06 * SR); e = np.concatenate([e[la:], np.zeros(la)])
gate = np.clip(e / (np.percentile(e[e > 0], 50) + 1e-9), 0, 1)
duck = 10 ** (-6 * gate / 20)
mix = music * duck[:, None] + vo[:, None] * np.array([0.98, 1.0])
# loudness to -14 LUFS, then a simple true-peak-ish ceiling (4x oversampled check, soft clip only above it)
mix *= 10 ** ((-14 - meter.integrated_loudness(mix)) / 20)
from scipy.signal import resample_poly
pk = np.abs(resample_poly(mix, 4, 1, axis=0)).max()
ceil = 10 ** (-1 / 20)
if pk > ceil:
    mix = np.where(np.abs(mix) > 0.7 * ceil, np.sign(mix) * (0.7 * ceil + 0.3 * ceil * np.tanh((np.abs(mix) - 0.7 * ceil) / (0.3 * ceil))), mix)
# keep the two silences digital zero (bar 21 cut, and the breath before the doors)
for a0, a1 in [SIL]:
    mix[int(a0 * SR):int(a1 * SR)] = 0
pk2 = np.abs(resample_poly(mix, 4, 1, axis=0)).max(); mix *= min(1.0, ceil / pk2)   # final ceiling
sf.write(sys.argv[3], mix, SR, subtype="PCM_24")
print(json.dumps({"lufs": round(meter.integrated_loudness(mix), 2), "peak_dbtp": round(20 * np.log10(np.abs(resample_poly(mix, 4, 1, axis=0)).max()), 2), "dur": len(mix) / SR}))
