"""Build the Composite's voice: the same line read by three voices, time-stretched to one length (WSOLA,
pitch kept), aligned, and layered. In section A the takes sit tight together, so they read as one flat,
faintly choral voice; later sections can pass a larger --drift so the three timbres separate.
  python composite_voice.py raw_dir out_dir ID [ID ...] [--drift MS]"""
import sys, json, numpy as np, soundfile as sf
from scipy.signal import resample_poly, correlate

def wsola(x, rate, win=1024, hop=256, tol=256):
    """Time-stretch x by `rate` (>1 = longer) keeping pitch: waveform-similarity overlap-add."""
    out_len = int(len(x) * rate); w = np.hanning(win); y = np.zeros(out_len + win); norm = np.zeros(out_len + win)
    prev = None; pos_out = 0
    while pos_out + win < out_len:
        center = int(pos_out / rate)
        lo, hi = max(0, center - tol), min(len(x) - win, center + tol)
        if hi <= lo: break
        if prev is None: best = min(max(0, center), len(x) - win)
        else:
            seg = x[lo:hi + win]; c = correlate(seg, prev, mode='valid'); best = lo + int(np.argmax(c))
        frame = x[best:best + win]
        y[pos_out:pos_out + win] += frame * w; norm[pos_out:pos_out + win] += w
        prev = x[best + hop:best + hop + win] if best + hop + win <= len(x) else frame
        pos_out += hop
    norm[norm < 1e-6] = 1
    return (y / norm)[:out_len]

args = [a for a in sys.argv[1:] if not a.startswith('--')]
drift = float(sys.argv[sys.argv.index('--drift') + 1]) if '--drift' in sys.argv else 3.0
raw, out, ids = args[0], args[1], [a for a in args[2:] if not a.replace('.', '').isdigit()]
GAIN = {'m': 0.55, 'i': 0.42, 't': 0.48}
if '--marek' in sys.argv:                                  # second half: Marek's take rises in the blend
    mk = float(sys.argv[sys.argv.index('--marek') + 1]); GAIN = {'m': mk, 'i': 0.42 * (1 - mk) / 0.45, 't': 0.48 * (1 - mk) / 0.45}
OFFS = {'m': 0.0, 'i': drift * 0.6, 't': -drift}          # ms: tiny offsets keep it one voice, faintly choral
report = {}
for i in ids:
    takes = {}
    for tag in 'mit':
        x, sr = sf.read(f'{raw}/{i}_{tag}.wav'); takes[tag] = x if x.ndim == 1 else x.mean(1)
    L = int(np.median([len(v) for v in takes.values()]))
    mix = np.zeros(L + 4800)
    for tag, x in takes.items():
        y = wsola(x, L / len(x)) if abs(len(x) - L) > 20 else x
        o = int(OFFS[tag] * sr / 1000) + 2400
        mix[o:o + len(y)] += y[:len(mix) - o] * GAIN[tag]
    mix = mix[2400 - int(drift * sr / 1000) - 10:]
    nz = np.nonzero(np.abs(mix) > 1e-4)[0]; mix = mix[nz[0]:nz[-1] + 1]
    mix = resample_poly(mix, 2, 1) / (np.abs(mix).max() + 1e-9) * 0.9   # 24 k -> 48 k
    sf.write(f'{out}/{i}.wav', mix.astype(np.float32), 48000); report[i] = round(len(mix) / 48000, 3)
print(json.dumps(report))
