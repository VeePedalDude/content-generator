"""M04 — Convergence (scene D), 85 bars of 13/8.
Bars 1-42 composed by hand. Bar 43 is empty (the render adds 2.0 s of digital silence over it).
Bars 44-85 are the strict retrograde of 1-42 (a note at s, lasting d, in the 42-bar span moves to 42 - s - d,
and still plays forward; one-shot hits mirror their onset, 42 - s, so they land on the mirrored group downbeats), so 3+3+2+3+2 comes back as 2+3+2+3+3 and the build comes back as a decay.
One layer is re-orchestrated after the retrograde: Tomasz's footsteps return under D19-D22 (bars 52-61),
an eighth late, a step behind the others.

  1-6    the chamber from the top: wind, far choir, the D drone, a gong; the stair's metal treads, sparse
  7-12   running down: three sets of footsteps, fragmented low strings, metal percussion starting to build
  13-24  two sides: their breath on the group downbeats, the Composite's pistons on its own clock (every 4 eighths);
         Irena's tritone (D-Ab) on the piano, the Composite's grating steps under its close-up
  25-30  Tomasz stops: his footstep layer drops out. His breath, heaving
  31-32  his footsteps carry on without him, alone
  33-34  near nothing: the drone and one sub note under "What exactly are we saving?"
  35-42  full mass: brass, choir, distorted bass, chromatic counterpoint, 13/8 cross-rhythms in the metal.
         All three motifs land as one phrase in 41-42: D-Eb (Marek), Ab (Irena), Eb-D (Tomasz) = D-Eb-Ab-Eb-D
"""
import sys
import mido
from film_score import Cue, GROUPS, E, BAR

c = Cue("M04 Convergence", 85)
D1, Eb1, Ab1, D2, Eb2, Ab2, D3, Eb3, Ab3, D4, Eb4, Ab4, D5 = 26, 27, 32, 38, 39, 44, 50, 51, 56, 62, 63, 68, 74
MAREK, COMP, STAIR, IRENA, TOMASZ = 36, 38, 40, 41, 42
IN_S, OUT_S, IN_H, OUT_H, IN_R, OUT_R, HEART = 48, 49, 50, 51, 52, 53, 54
PISTON, BEARING, HUM = 60, 62, 63
KICK, SNARE, SHEET, CHAIN, SPIKE, PIPE, ANVIL, BOOM = 36, 38, 39, 42, 49, 51, 60, 67

# ---------------------------------------------------------------- footsteps (ch11): concrete stairs, three runners
def steps(b, who, vel, late=0):
    for g in GROUPS:
        if g + late < 13: c.note(11, b, g + late, 1, who, vel)
for b in range(1, 7, 2): c.note(11, b, 0, 1, STAIR, 50)                  # the chamber: far treads, now and then
for b in range(7, 25):
    v = 74 + min(16, (b - 7) * 2)
    steps(b, MAREK, v); steps(b, IRENA, v - 8, 1)
    if b < 25: steps(b, TOMASZ, v - 4, 2)
for b in range(25, 31):                                                   # Tomasz stops: only two runners
    steps(b, MAREK, 84); steps(b, IRENA, 76, 1)
for b in (31, 32):                                                        # his footsteps carry on; his feet are still
    steps(b, TOMASZ, 96, 2)
for b in range(35, 43):
    steps(b, MAREK, 92); steps(b, IRENA, 86, 1)
for b in range(16, 19):                                                   # the Composite's grating steps, its own clock
    for e in (0, 4, 8, 12): c.note(11, b, e, 1, COMP, 70)

# ---------------------------------------------------------------- breath and body (ch12)
for b in range(13, 25):
    c.note(12, b, 0, 3, IN_H, 70 + (b > 18) * 10); c.note(12, b, 6, 4, OUT_H, 66 + (b > 18) * 10)
for b in range(25, 31):                                                   # Tomasz heaving
    for e in (0, 6): c.note(12, b, e, 2, IN_R, 96); c.note(12, b, e + 3, 3, OUT_R, 90)
for b in range(35, 43):
    for g in GROUPS: c.note(12, b, g, 1, HEART, 84 + (b - 35) * 4)

# ---------------------------------------------------------------- machine (ch13): the Composite's clock
for b in range(13, 25):
    for e in (0, 4, 8, 12): c.note(13, b, e, 1.5, PISTON, 58 + (b - 13) * 3)
c.note(13, 1, 0, 6 * 13, HUM, 40)
for b in range(35, 43):
    for e in range(0, 13, 2): c.note(13, b, e, 1, BEARING, 50 + (b - 35) * 5)

# ---------------------------------------------------------------- metal percussion (ch10): building to 13/8 cross-rhythms
for b in range(7, 13):                                                    # fragments
    c.note(10, b, 0, 1, PIPE, 64); c.note(10, b, 8, 0.5, CHAIN, 56)
for b in range(13, 25):
    c.note(10, b, 0, 1, KICK, 80)
    for g in GROUPS[1:]: c.note(10, b, g, 0.5, CHAIN, 60 + (b - 13) * 2)
for b in range(35, 43):                                                   # full mass: kick on groups, snare in 4s against the 13
    for g in GROUPS: c.note(10, b, g, 1, KICK, 104)
    for e in range(2, 13, 4): c.note(10, b, e, 1, SNARE, 96)
    c.note(10, b, 0, 2, SPIKE, 90 + (b - 35) * 4)
    if b % 2: c.note(10, b, 6, 2, ANVIL, 100)
c.note(10, 41, 0, 4, BOOM, 120); c.note(10, 42, 11, 2, BOOM, 124)
c.note(10, 25, 0, 3, SHEET, 86)                                           # Tomasz stops: a sheet of metal, struck once

# ---------------------------------------------------------------- strings, piano, choir, brass: the motif
for b in range(7, 13):                                                    # fragmented low strings, descending
    for i, e in enumerate((0, 6)): c.note(1, b, e, 2, D3 - (b - 7) - 6 * i, 70)
for b in range(13, 25, 3):                                                # Irena's tritone, the way she looks at an infection
    c.note(3, b, 0, 6, D4, 80); c.note(3, b, 3, 6, Ab4, 88)
for b in range(16, 25, 2):                                                # the Composite: Eb against her D
    c.note(4, b, 2, 8, Eb3, 66)
for b in (25, 27, 29): c.note(4, b, 0, 12, Eb3, 70); c.note(4, b + 1, 0, 12, D3, 64)    # Tomasz, Eb-D, stopped
c.note(5, 33, 0, 2 * 13, D1, 70)                                          # "What exactly are we saving?"
# 35-42 full mass: chromatic counterpoint, outer voices closing in on D-Eb
lo = [D2, Eb2, D2 + 2, Eb2 + 2, D2 + 4, Eb2 + 4, Ab2, Ab2]
hi = [Ab4, Ab4 - 1, Ab4 - 2, Ab4 - 3, Ab4 - 4, Ab4 - 5, Eb4, D4]
for i, b in enumerate(range(35, 43)):
    c.note(5, b, 0, 13, lo[i] - 12, 96)                                   # distorted bass
    c.note(6, b, 0, 6, hi[i], 84 + i * 3); c.note(6, b, 6, 7, hi[i] - 6, 80 + i * 3)   # brass
    c.note(1, b, 0, 13, lo[i], 84)                                        # low strings
    for k, e in enumerate((0, 3, 6, 8, 11)): c.note(2, b, e, 2, D4 + (i + k) % 3, 70 + i * 4)   # sustained strings, chromatic cells
c.note(7, 35, 0, 8 * 13, D4, 70); c.note(7, 35, 0, 8 * 13, Ab4, 60); c.ramp(7, 11, 35, 0, 41, 0, 40, 127)   # choir rising
# 41-42: all three motifs as one phrase, D-Eb (Marek) Ab (Irena) Eb-D (Tomasz)
for (b, e, p, d) in ((41, 0, D4, 4), (41, 4, Eb4, 4), (41, 8, Ab4, 5), (42, 0, Eb4, 6), (42, 6, D4, 7)):
    c.note(6, b, e, d, p, 118); c.note(7, b, e, d, p + 12, 110); c.note(3, b, e, d, p, 112)

# ---------------------------------------------------------------- floor and air
c.note(9, 1, 0, 34 * 13, D2, 80); c.ramp(9, 11, 1, 0, 4, 0, 40, 100)     # the drone, through to bar 34
c.note(9, 35, 0, 8 * 13, Eb2, 100)
c.note(14, 1, 0, 12 * 13, D3, 80); c.ramp(14, 11, 1, 0, 3, 0, 30, 100); c.ramp(14, 11, 10, 0, 13, 0, 100, 40)   # wind in the chamber
c.note(7, 1, 0, 6 * 13, D4, 50); c.ramp(7, 11, 1, 0, 3, 0, 0, 70); c.ramp(7, 11, 5, 0, 7, 0, 70, 0)              # far choir
c.note(8, 1, 0, 10, D2, 96); c.note(8, 13, 0, 10, Eb2, 90); c.note(8, 25, 0, 10, Ab2, 96); c.note(8, 35, 0, 10, D2, 110)
c.ramp(2, 11, 35, 0, 36, 0, 60, 120)

# ---------------------------------------------------------------- bars 44-85: strict retrograde of 1-42, after the empty bar 43
T = 42 * BAR
first = [ev for ev in c.ev if ev[0] < T]
assert all(ev[0] <= T for ev in c.ev)
pairs, open_ = [], {}
for t, o, m in sorted(first, key=lambda e: (e[0], e[1])):
    if m.type == "note_on": open_.setdefault((m.channel, m.note), []).append((t, m))
for t, o, m in c.ev:
    if m.type == "note_off":
        t0, mon = open_[(m.channel, m.note)].pop(0); pairs.append((t0, min(t, T), mon))
OFF = 43 * BAR
for t0, t1, mon in pairs:
    if mon.channel == 10 and mon.note == TOMASZ: continue             # his steps are re-orchestrated below
    s, d = t0, t1 - t0
    if mon.channel in (9, 10, 11, 12):                                # one-shot hits (drums, steps, breath, machine): mirror the onset,
        n0 = OFF + T - s                                              # so group downbeats land on 2+3+2+3+3 exactly
        if n0 >= 85 * BAR: continue
    else:
        n0 = OFF + T - s - d
    c.ev.append((n0, 2, mon.copy())); c.ev.append((n0 + d, 0, mido.Message("note_off", channel=mon.channel, note=mon.note, velocity=0)))
for t, o, m in first:
    if m.type == "control_change": c.ev.append((OFF + T - t, 1, m.copy()))
for b in range(52, 62):                                               # re-orchestration: Tomasz runs again, a step behind
    for g in (0, 2, 5, 7, 10):
        c.note(11, b, g + 1, 1, TOMASZ, 80)

# clip the first half's tails at the end of bar 42: the silence is absolute
c.ev = [(min(t, T) if (t <= T + BAR and t > T and m.type == "note_off" and t < OFF) else t, o, m) for t, o, m in c.ev]
out = sys.argv[1] if len(sys.argv) > 1 else "M04_ambient.mid"
c.save(out); print(f"{out}: {len(c.ev) // 2} events, 85 bars")
