"""Demo mode: a stand-in Resolve project on generated sample media.

`python -m benchtop --demo` makes three short clips (interview-like audio with real pauses, plus
B-roll) the first time, then runs every tool for real against a mock Resolve. Good for trying
Benchtop, for screenshots, and for developing without Resolve Studio.
"""
from __future__ import annotations

import math
import os
import random
import struct
import subprocess
import wave

import numpy as np

from . import media
from .mock_resolve import demo_resolve
from .resolve_bridge import Live

_LIVE = None


def demo_dir() -> str:
    d = os.environ.get("BENCHTOP_DEMO_DIR") or os.path.join(media.data_dir(), "demo")
    os.makedirs(d, exist_ok=True)
    return d


def _speechy_wav(path: str, seconds: float, seed: int, rate: int = 16000) -> None:
    """Voice-like audio: phrases of uneven syllables with real pauses over a quiet room tone."""
    rnd = random.Random(seed)
    n = int(seconds * rate)
    amp = [0.0] * n
    t = 0.6
    while t < seconds - 0.5:
        phrase_end = min(seconds - 0.3, t + rnd.uniform(1.2, 4.8))
        loud = rnd.uniform(0.55, 1.0)
        while t < phrase_end:
            syl = rnd.uniform(0.09, 0.32)
            peak = loud * rnd.uniform(0.35, 1.0)
            a, b = int(t * rate), int(min(phrase_end, t + syl) * rate)
            span = max(1, b - a)
            for i in range(a, b):
                amp[i] = peak * math.sin(math.pi * (i - a) / span) ** 0.8
            t += syl + rnd.choice([0.0, 0.0, 0.02, 0.05, 0.08])
        t = phrase_end + rnd.choice([0.25, 0.35, 0.6, 0.9, 1.4, 2.2])
    f0 = 118 if seed % 2 else 190
    frames = bytearray()
    phase = 0.0
    for i in range(n):
        tt = i / rate
        v = (rnd.random() - 0.5) * 0.006
        if amp[i] > 0:
            pitch = f0 * (1 + 0.08 * math.sin(2 * math.pi * 0.9 * tt))
            phase += 2 * math.pi * pitch / rate
            v += 0.34 * amp[i] * (math.sin(phase) + 0.5 * math.sin(2 * phase) + 0.25 * math.sin(3 * phase))
        frames += struct.pack("<h", int(max(-1, min(1, v)) * 32767))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))


DEMO_VERSION = "7"   # bump when the sample media changes, so old demo folders regenerate


def _blur(img: np.ndarray, r: int = 2) -> np.ndarray:
    k = 2 * r + 1
    p = np.pad(img, ((r, r), (r, r), (0, 0)), mode="edge")
    c = np.cumsum(np.cumsum(p, axis=0), axis=1)
    c = np.pad(c, ((1, 0), (1, 0), (0, 0)))
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def _ellipse(h, w, cx, cy, rx, ry):
    yy, xx = np.mgrid[0:h, 0:w]
    return ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1


def _interview_scene(h: int = 720, w: int = 1280, seed: int = 1) -> np.ndarray:
    """A scene-linear Rec.709 interview set: wall, window, practical lamp, bookshelf, a person."""
    rnd = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w] / np.array([h, w])[:, None, None]
    wall = (0.05 + 0.06 * (1 - yy)) * (1 - 0.35 * (xx - 0.55) ** 2)
    img = wall[..., None] * np.array([1.0, 0.9, 0.78])
    lamp = np.exp(-(((xx - 0.86) * 4.2) ** 2 + ((yy - 0.26) * 3.2) ** 2))
    img += lamp[..., None] * np.array([0.5, 0.36, 0.2])
    img[_ellipse(h, w, 0.86 * w, 0.26 * h, 26, 26)] = [6.0, 4.6, 3.0]
    img[80:430, 60:330] = np.array([2.2, 2.45, 2.85]) * (0.8 + 0.2 * yy[80:430, 60:330, None])
    for x0 in (60, 190, 322):
        img[80:430, x0:x0 + 8] = [0.03, 0.028, 0.025]
    img[250:258, 60:330] = [0.03, 0.028, 0.025]
    img[255:650, 930:1230] = [0.035, 0.028, 0.022]
    for row in (265, 395, 525):
        x = 940
        while x < 1215:
            bw = int(rnd.integers(14, 34))
            col = rnd.choice([[0.16, 0.05, 0.04], [0.05, 0.09, 0.16], [0.18, 0.15, 0.08], [0.06, 0.12, 0.06], [0.2, 0.2, 0.19]])
            img[row + int(rnd.integers(0, 20)):row + 120, x:x + bw] = np.array(col) * rnd.uniform(0.6, 1.2)
            x += bw + 3
    img[560:720, 80:420] = [0.06, 0.035, 0.02]
    img[_ellipse(h, w, 210, 520, 120, 90)] = [0.04, 0.10, 0.03]
    img[470:720, 500:820] = [0.035, 0.05, 0.09]
    img[_ellipse(h, w, 660, 480, 170, 70)] = [0.035, 0.05, 0.09]
    img[380:470, 625:695] = [0.2, 0.12, 0.085]
    face = _ellipse(h, w, 660, 315, 80, 102)
    key = np.clip(1.25 - (xx - 0.47) * 3.2, 0.55, 1.35)[..., None]
    img = np.where(face[..., None], np.array([0.34, 0.205, 0.15]) * key, img)
    img[_ellipse(h, w, 660, 238, 92, 52) & (yy * h < 252)] = [0.03, 0.02, 0.015]
    return np.clip(_blur(img, 1), 0, None)


def _exterior_scene(h: int = 720, w: int = 1280) -> np.ndarray:
    """A scene-linear dusk street from a drone: bright sky, dark buildings, street lights."""
    yy, xx = np.mgrid[0:h, 0:w] / np.array([h, w])[:, None, None]
    sky = (0.32 + 0.9 * (1 - yy) ** 2)[..., None] * np.array([0.7, 0.72, 0.95]) + (0.5 * np.exp(-((yy - 0.42) * 6) ** 2))[..., None] * np.array([1.0, 0.55, 0.25])
    img = sky
    rnd = np.random.default_rng(7)
    x = 0
    while x < w:
        bw = int(rnd.integers(60, 160))
        top = int(rnd.integers(int(0.32 * h), int(0.6 * h)))
        img[top:, x:x + bw] = np.array([0.035, 0.032, 0.04]) * rnd.uniform(0.6, 1.4)
        for wy in range(top + 14, h - 140, 26):
            for wx in range(x + 10, x + bw - 12, 22):
                if rnd.random() < 0.35:
                    img[wy:wy + 10, wx:wx + 9] = np.array([1.2, 0.9, 0.5]) * rnd.uniform(0.4, 1.0)
        x += bw + int(rnd.integers(4, 18))
    img[int(0.8 * h):, :] = np.array([0.05, 0.05, 0.055]) * (0.8 + 0.4 * xx[int(0.8 * h):, :, None])
    for lx in range(80, w, 210):
        img[_ellipse(h, w, lx, int(0.78 * h), 6, 6)] = [8.0, 6.0, 3.5]
    return np.clip(_blur(img, 1), 0, None)


ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_assets")


def _photo_scene(key: str, exe: str, h: int = 720, w: int = 1280):
    """Scene-linear Rec.709 from a sample still in demo_assets, or None if it isn't there."""
    path = os.path.join(ASSETS, f"{key}.jpg")
    if not os.path.exists(path):
        return None
    from .color import spaces as S
    raw = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-i", path, "-vf", f"scale={w}:{h}",
                          "-f", "rawvideo", "-pix_fmt", "rgb48le", "-"], capture_output=True, check=True).stdout
    img = np.frombuffer(raw, dtype="<u2").reshape(h, w, 3).astype(np.float64) / 65535.0
    return S.CURVES["rec709"][0](img)


def _encode_log(lin709: np.ndarray, curve: str, gamut: str, stops: float, cast, seed: int) -> np.ndarray:
    from .color import spaces as S
    lin = lin709 * (2.0 ** stops) * np.asarray(cast)
    cv = S.CURVES[curve][1](S.apply_matrix(S.matrix("rec709", gamut), lin))
    cv = cv + np.random.default_rng(seed).normal(0, 1.8 / 1023, cv.shape)
    return np.clip(cv, 0, 1)


def _write_png16(path: str, rgb01: np.ndarray, exe: str) -> None:
    h, w = rgb01.shape[:2]
    data = (np.clip(rgb01, 0, 1) * 65535 + 0.5).astype("<u2").tobytes()
    subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-s", f"{w}x{h}",
                    "-i", "-", "-frames:v", "1", path], input=data, check=True, capture_output=True)


def make_sample_media(force: bool = False) -> dict:
    exe = media.ffmpeg()
    if not exe:
        raise RuntimeError("Demo mode needs ffmpeg")
    d = demo_dir()
    marker = os.path.join(d, f".demo-v{DEMO_VERSION}")
    if not os.path.exists(marker):
        force = True
    # name, scene, curve, gamut, exposure error (stops), colour cast, camera description, audio seed
    specs = {
        "interview_a": ("Interview_CamA_0412.mp4", "interview", "slog3", "sgamut3cine", 0.35, (1.12, 1.0, 0.84),
                        "Sony FX6 S-Log3 S-Gamut3.Cine", 11),
        "interview_b": ("Interview_CamA_0413.mp4", "interview", "slog3", "sgamut3cine", -0.35, (0.92, 1.0, 1.1),
                        "Sony FX6 S-Log3 S-Gamut3.Cine", 12),
        "broll": ("Broll_Street_0412.mp4", "exterior", "dlog", "dgamut", -0.4, (0.95, 1.08, 0.95),
                  "DJI Mavic 3 Cine D-Log D-Gamut", 13),
    }
    pix = "yuv420p10le"
    out = {}
    for key, (name, scene, curve, gamut, stops, cast, desc, seed) in specs.items():
        path = os.path.join(d, name)
        out[key] = path
        if os.path.exists(path) and not force:
            continue
        lin = _photo_scene(key, exe)
        if lin is None:
            lin = _interview_scene(seed=seed) if scene == "interview" else _exterior_scene()
        png = os.path.join(d, f"{key}.png")
        _write_png16(png, _encode_log(lin, curve, gamut, stops, cast, seed), exe)
        wav = os.path.join(d, f"{key}.wav")
        _speechy_wav(wav, 60, seed)
        enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", pix] if "libx264" in media.encoders() \
            else ["-c:v", "mpeg4", "-q:v", "3", "-pix_fmt", "yuv420p"]
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-loop", "1", "-framerate", "24", "-i", png, "-i", wav,
               *enc, "-c:a", "aac", "-b:a", "128k", "-t", "60", "-metadata", "timecode=14:22:05:00",
               "-metadata", f"description={desc}", "-metadata", f"comment={desc}", path]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 and pix in cmd:      # ffmpeg built without 10-bit x264
            cmd[cmd.index(pix)] = "yuv420p"
            subprocess.run(cmd, check=True, capture_output=True)
        for tmp in (png, wav):
            os.remove(tmp)
    with open(marker, "w") as f:
        f.write("ok\n")
    # a "moved" camera file for the media doctor to find
    moved = os.path.join(d, "Card Backups", "Day2", "A014_C003_0412.mov")
    if not os.path.exists(moved) or force:
        os.makedirs(os.path.dirname(moved), exist_ok=True)
        subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-i", out["broll"], "-t", "3", "-c", "copy", moved],
                       capture_output=True)
    return out


def _mock_templates() -> str:
    """Demo stand-ins for the labeled Auto Color templates (the mock Resolve reads these as .drx)."""
    import json
    from .color.grade import NODE_LABELS
    d = os.path.join(demo_dir(), "templates")
    os.makedirs(d, exist_ok=True)
    from .color.trees import TREES
    for t in TREES.values():
        with open(os.path.join(d, t.template), "w", encoding="utf-8") as f:
            json.dump({"labels": t.labels()}, f)
    for name in ("Benchtop AC0.drx", "Benchtop AC0 NR Light.drx", "Benchtop AC0 NR Medium.drx"):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            json.dump({"labels": NODE_LABELS}, f)
    return d


def demo_live() -> Live:
    global _LIVE
    if _LIVE is None:
        os.environ["BENCHTOP_TEMPLATE_DIR"] = _mock_templates()
        _LIVE = Live(demo_resolve(make_sample_media()))
    return _LIVE
