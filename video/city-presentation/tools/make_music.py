"""Synthesize an original, subtle ambient music bed for the City film.

Pure numpy synthesis; no samples or third-party recordings. Produces a warm
74-second stereo WAV with soft pads, a quiet sub pulse and sparse bell notes.
"""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parents[1] / "assets/v2/audio/city-ambient.wav"
SR = 48000
DURATION = 67.0
N = int(SR * DURATION)
t = np.arange(N, dtype=np.float64) / SR


def note_hz(name: str) -> float:
    names = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
    pitch, octave = name[:-1], int(name[-1])
    return 440.0 * 2 ** ((names[pitch] + (octave - 4) * 12 - 9) / 12)


def smooth_env(length: int, attack: float, release: float, total: float) -> np.ndarray:
    env = np.ones(length)
    a = min(int(attack * SR), length // 2)
    r = min(int(release * SR), length - a)
    if a > 0:
        env[:a] = 0.5 - 0.5 * np.cos(np.linspace(0, math.pi, a))
    if r > 0:
        env[-r:] *= 0.5 + 0.5 * np.cos(np.linspace(0, math.pi, r))
    return env


left = np.zeros(N)
right = np.zeros(N)

# Warm chord progression: Fmaj7 - Cmaj7/E - Am7 - G6, 6 seconds per chord.
chords = [
    ["F2", "C3", "A3", "C4", "E4", "A4"],
    ["E2", "C3", "G3", "B3", "E4", "G4"],
    ["A2", "E3", "A3", "C4", "E4", "G4"],
    ["G2", "D3", "G3", "B3", "D4", "E4"],
]
chord_len = 6.0
overlap = 1.0
for k in range(13):
    chord = chords[k % 4]
    start = k * chord_len - overlap / 2
    if start > DURATION:
        break
    dur = chord_len + overlap
    a = max(0, int(start * SR))
    b = min(N, int((start + dur) * SR))
    if b <= a:
        continue
    seg_t = np.arange(b - a) / SR + max(0.0, -start)
    env = smooth_env(b - a, attack=1.6, release=1.8, total=dur)
    seg_l = np.zeros(b - a)
    seg_r = np.zeros(b - a)
    for idx, name in enumerate(chord):
        f = note_hz(name)
        # slightly detuned pair on each side for gentle width
        lfo = 0.82 + 0.18 * np.sin(2 * math.pi * (0.07 + idx * 0.011) * seg_t + idx)
        amp = (0.33 if idx < 2 else 0.2) / len(chord)
        for ch, target in ((1.0, seg_l), (-1.0, seg_r)):
            fdet = f * (1 + ch * 0.0016)
            wave_ = (
                np.sin(2 * math.pi * fdet * seg_t)
                + 0.24 * np.sin(2 * math.pi * 2 * fdet * seg_t + 0.3)
                + 0.08 * np.sin(2 * math.pi * 3 * fdet * seg_t + 0.8)
            )
            target += amp * lfo * wave_
    # low root sub an octave below the bass note
    f_root = note_hz(chord[0]) / 2
    sub = 0.09 * np.sin(2 * math.pi * f_root * seg_t) * (0.7 + 0.3 * np.sin(2 * math.pi * 0.09 * seg_t))
    seg_l += sub
    seg_r += sub
    left[a:b] += seg_l * env
    right[a:b] += seg_r * env

# Sparse bell / pluck motif using pentatonic colours from the current harmony.
pluck_notes = ["A4", "C5", "E5", "G5", "E5", "D5", "C5", "G4", "A4", "E5", "D5", "C5"]
step = 0.625  # 96 bpm quarter-ish; sparse and calm
pluck_buf_l = np.zeros(N)
pluck_buf_r = np.zeros(N)
rng = np.random.default_rng(7)
time_pos = 2.5
i = 0
while time_pos < DURATION - 6:
    if i % 8 not in (0, 6):  # leave rests so it never feels mechanical
        chord_idx = int(time_pos // chord_len) % 4
        chord = chords[chord_idx]
        # mix chord tone with a pentatonic top line
        base_note = pluck_notes[i % len(pluck_notes)]
        if i % 4 == 2:
            base_note = chord[-1]
        f = note_hz(base_note)
        length = int(2.8 * SR)
        start = int(time_pos * SR)
        if start + length > N:
            length = N - start
        if length > 0:
            pt = np.arange(length) / SR
            amp = 0.06 * (0.75 + 0.25 * math.sin(i * 1.3))
            tone = (
                np.sin(2 * math.pi * f * pt)
                + 0.35 * np.sin(2 * math.pi * 2 * f * pt + 0.2)
                + 0.12 * np.sin(2 * math.pi * 3.0 * f * pt + 0.5)
            )
            envp = np.exp(-pt / 0.55) * np.minimum(1.0, pt / 0.012)
            sig = amp * envp * tone
            pan = 0.5 + 0.32 * math.sin(i * 0.9)
            pluck_buf_l[start:start + length] += sig * (1 - pan)
            pluck_buf_r[start:start + length] += sig * pan
    time_pos += step
    i += 1

# simple multi-tap echo for space
def echo(x: np.ndarray) -> np.ndarray:
    out = x.copy()
    for delay_s, gain in ((0.312, 0.28), (0.624, 0.16), (0.936, 0.09), (1.248, 0.05)):
        d = int(delay_s * SR)
        out[d:] += x[:-d] * gain
    return out


left += echo(pluck_buf_l)
right += echo(pluck_buf_r)

# soft airy pad noise, very low
noise = rng.standard_normal(N)
# cheap low-pass
k = 1024
kernel = np.ones(k) / k
air = np.convolve(noise, kernel, mode="same")
air *= 0.045 * (0.6 + 0.4 * np.sin(2 * math.pi * 0.045 * t))
left += air
right += np.roll(air, 2000) * 0.85

# gentle global evolution: opens up around the demo, settles at the close
shape = np.ones(N)
shape *= np.clip(t / 3.0, 0, 1) * np.clip((DURATION - t) / 4.0, 0, 1)
left *= shape
right *= shape

# normalize
peak = max(np.max(np.abs(left)), np.max(np.abs(right)))
gain = 0.72 / peak
left *= gain
right *= gain

# stereo widen slightly and apply soft limiter
mix = np.stack([left, right], axis=1)
mix = np.tanh(mix * 1.15) / 1.15
mix *= 0.72 / max(np.max(np.abs(mix)), 1e-9)
pcm = (np.clip(mix, -1, 1) * 32767).astype(np.int16)

# fade in/out baked softly at the very edges
fade = int(1.5 * SR)
pcm[:fade] = (pcm[:fade].T * np.linspace(0, 1, fade)).T.astype(np.int16)
fade_out = int(3.5 * SR)
pcm[-fade_out:] = (pcm[-fade_out:].T * np.linspace(1, 0, fade_out)).T.astype(np.int16)

OUT.parent.mkdir(parents=True, exist_ok=True)
with wave.open(str(OUT), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print(f"wrote {OUT} ({DURATION:.0f}s, {OUT.stat().st_size / 1e6:.1f} MB), peak {np.max(np.abs(pcm)) / 32768:.2f}")
