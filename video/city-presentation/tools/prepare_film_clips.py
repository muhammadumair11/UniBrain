"""Trim v2 720p captures to the exact film windows and encode compact masters."""
from __future__ import annotations

import subprocess
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
SRC = PROJECT / "assets/v2/clips"
OUT = PROJECT / "assets/v2/film"
OUT.mkdir(parents=True, exist_ok=True)

CLIPS = {
    "opening_night": 7.2,
    "day_overview": 9.3,
    "city_open": 14.2,
    "reader": 12.7,
    "night_demo": 9.05,
    "growth": 6.89,
    "closing_night": 6.64,
}

for name, dur in CLIPS.items():
    src = SRC / f"{name}.mp4"
    out = OUT / f"{name}.mp4"
    cmd = [
        "ffmpeg", "-y", "-i", str(src), "-t", f"{dur:.3f}",
        "-vf", "fps=30,scale=1280:720:flags=lanczos,format=yuv420p", "-an",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-g", "30", "-keyint_min", "30",
        "-sc_threshold", "0", "-threads", "4", "-movflags", "+faststart", str(out),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(name, "FAILED", r.stderr[-400:])
        raise SystemExit(1)
    print(f"{name}: {dur:.2f}s -> {out.stat().st_size / 1e6:.1f} MB")
