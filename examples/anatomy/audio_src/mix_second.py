"""Second-half mix (C′, B′, A′): ambient M01 + British voice lines, music ducked under speech, -14 LUFS integrated, -1 dBTP ceiling.
usage: python3 mix_second.py <Cp|Bp|Ap> <music.wav> <voices_dir> <out.wav>"""
import sys, json, numpy as np, soundfile as sf, pyloudnorm as pyln

BAR = 13 / 6
bt = lambda b, e=0: (b - 1) * BAR + e / 6
# line id -> start (s). Each sits on the shot it belongs to; none crosses a cut into the Composite or a silence.
SEC = sys.argv.pop(1)
DUR = 55 * BAR
ALL = {
 "Cp": {"Cp-01": bt(5, 2), "Cp-02": bt(18, 2), "Cp-03": bt(21, 2), "Cp-04": bt(28, 1), "Cp-05": bt(34, 2),
        "Cp-06": bt(38, 2), "Cp-07": bt(42, 3), "Cp-08": bt(50, 1)},
 "Bp": {"Bp-01": bt(1, 4), "Bp-02": bt(6), "Bp-03": bt(18), "Bp-04": bt(24, 2), "Bp-05": bt(31, 2), "Bp-06": bt(34, 2),
        "Bp-07": bt(36, 2), "Bp-08": bt(40, 2), "Bp-09": bt(51, 6)},
 "Ap": {"Ap-01": bt(3, 2), "Ap-02": bt(16, 2), "Ap-03": bt(22, 3), "Ap-04": bt(37, 2), "Ap-05": bt(42, 3)},
}
CUES = ALL[SEC]
SILS = {"Ap": [(15.197, 16.334), (75.854, 76.284)]}.get(SEC, [])
if SEC == "Ap":                                   # the last line runs right up to the cut back to A: "...when I began—" / "—running."
    CUES["Ap-06"] = DUR - sf.info(f"{sys.argv[2]}/Ap-06.wav").duration - 0.05
SR = 48000

music, sr = sf.read(sys.argv[1], always_2d=True); assert sr == SR
music = music[: int(DUR * SR)]
music = np.pad(music, ((0, int(DUR * SR) - len(music)), (0, 0)))
vo = np.zeros(len(music))
for k, t in CUES.items():
    v, s2 = sf.read(f"{sys.argv[2]}/{k}.wav", always_2d=True); assert s2 == SR
    v = v.mean(1); i = int(t * SR); n = min(len(v), len(vo) - i)
    assert n == len(v), (k, "runs past the end")
    for a0, a1 in SILS: assert not (t < a1 and t + n / SR > a0), (k, "crosses a silence")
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
for a0, a1 in SILS:
    mix[int(a0 * SR):int(a1 * SR)] = 0
pk2 = np.abs(resample_poly(mix, 4, 1, axis=0)).max(); mix *= min(1.0, ceil / pk2)   # final ceiling
sf.write(sys.argv[3], mix, SR, subtype="PCM_24")
print(json.dumps({"lufs": round(meter.integrated_loudness(mix), 2), "peak_dbtp": round(20 * np.log10(np.abs(resample_poly(mix, 4, 1, axis=0)).max()), 2), "dur": len(mix) / SR}))
