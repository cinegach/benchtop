"""ffmpeg / ffprobe: finding them, probing files, running jobs.

Benchtop looks for ffmpeg in its own data folder first (where the app's "Get ffmpeg" button puts
it), then next to the app, then on PATH.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from fractions import Fraction
from functools import lru_cache
from typing import Callable, List, Optional

from .timecode import source_timecode, to_fps


def data_dir() -> str:
    system = platform.system()
    if os.environ.get("BENCHTOP_DATA_DIR"):
        base = os.environ["BENCHTOP_DATA_DIR"]
    elif system == "Darwin":
        base = os.path.expanduser("~/Library/Application Support/Benchtop")
    elif system == "Windows":
        base = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Benchtop")
    else:
        base = os.path.join(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share")), "benchtop")
    os.makedirs(base, exist_ok=True)
    return base


def _exe(name: str) -> str:
    return name + (".exe" if platform.system() == "Windows" else "")


@lru_cache(maxsize=None)
def find_tool(name: str) -> Optional[str]:
    candidates = [os.path.join(data_dir(), "bin", _exe(name))]
    if getattr(sys, "frozen", False):  # bundled with the app (PyInstaller)
        candidates.append(os.path.join(getattr(sys, "_MEIPASS", ""), "bin", _exe(name)))
        candidates.append(os.path.join(os.path.dirname(sys.executable), _exe(name)))
    for c in candidates:
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    found = shutil.which(name)
    if found:
        return found
    for extra in ("/opt/homebrew/bin", "/usr/local/bin"):  # GUI apps on macOS miss these
        p = os.path.join(extra, name)
        if os.path.isfile(p):
            return p
    return None


def ffmpeg() -> Optional[str]:
    return find_tool("ffmpeg")


def ffprobe() -> Optional[str]:
    return find_tool("ffprobe")


def reset_cache() -> None:
    find_tool.cache_clear()
    encoders.cache_clear()


def have_ffmpeg() -> bool:
    return bool(ffmpeg() and ffprobe())


class MediaError(RuntimeError):
    pass


def _run(cmd: List[str], timeout: Optional[float] = None) -> subprocess.CompletedProcess:
    kwargs = {}
    if platform.system() == "Windows":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kwargs)


@lru_cache(maxsize=None)
def encoders() -> frozenset:
    exe = ffmpeg()
    if not exe:
        return frozenset()
    out = _run([exe, "-hide_banner", "-encoders"]).stdout
    names = set()
    for line in out.splitlines():
        m = re.match(r"\s*[VAS][\.FSXBD]{5}\s+(\S+)", line)
        if m:
            names.add(m.group(1))
    return frozenset(names)


def h264_encoder() -> List[str]:
    """Best available H.264 encoder and its quality flags."""
    enc = encoders()
    if "libx264" in enc:
        return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
    if "h264_videotoolbox" in enc:
        return ["-c:v", "h264_videotoolbox", "-b:v", "16M"]
    if "h264_nvenc" in enc:
        return ["-c:v", "h264_nvenc", "-cq", "19"]
    if "h264_mf" in enc:
        return ["-c:v", "h264_mf", "-b:v", "16M"]
    raise MediaError("This ffmpeg has no H.264 encoder. Use the ffmpeg Benchtop downloads.")


def probe(path: str) -> dict:
    """Duration, frame rate, size, audio presence and source timecode of a media file."""
    exe = ffprobe()
    if not exe:
        raise MediaError("ffprobe not found")
    res = _run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path], timeout=60)
    if res.returncode != 0:
        raise MediaError(res.stderr.strip() or f"Could not read {path}")
    data = json.loads(res.stdout or "{}")
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fps = None
    if v:
        rate = v.get("r_frame_rate") or v.get("avg_frame_rate") or "0/1"
        try:
            fr = Fraction(rate)
            fps = to_fps(float(fr)) if fr else None
        except (ValueError, ZeroDivisionError):
            fps = None
    tc = None
    for src in [data.get("format", {}).get("tags", {})] + [s.get("tags", {}) for s in streams]:
        for k, val in (src or {}).items():
            if k.lower() == "timecode":
                tc = val
                break
        if tc:
            break
    duration = float(data.get("format", {}).get("duration") or (v or a or {}).get("duration") or 0)
    info = {
        "path": path,
        "duration": duration,
        "fps": fps,
        "width": int(v.get("width", 0)) if v else 0,
        "height": int(v.get("height", 0)) if v else 0,
        "has_video": v is not None,
        "has_audio": a is not None,
        "audio_channels": int(a.get("channels", 0)) if a else 0,
        "sample_rate": int(a.get("sample_rate", 0)) if a else 0,
        "timecode": tc,
        "codec": (v or a or {}).get("codec_name", ""),
        "size": os.path.getsize(path) if os.path.exists(path) else 0,
    }
    info["tc_start_frames"], _ = source_timecode(tc, fps)
    return info


def run_ffmpeg(args: List[str], duration: float = 0.0, on_progress: Optional[Callable[[float], None]] = None,
               cancelled: Optional[Callable[[], bool]] = None) -> None:
    """Run ffmpeg with progress reporting (0..1 of `duration` seconds)."""
    exe = ffmpeg()
    if not exe:
        raise MediaError("ffmpeg not found")
    cmd = [exe, "-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats"] + args
    kwargs = {}
    if platform.system() == "Windows":
        kwargs["creationflags"] = 0x08000000
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, **kwargs)
    err_tail: List[str] = []
    import threading

    def _drain():
        for line in proc.stderr:
            err_tail.append(line)
            del err_tail[:-30]

    t = threading.Thread(target=_drain, daemon=True)
    t.start()
    for line in proc.stdout:
        if cancelled and cancelled():
            proc.kill()
            raise MediaError("Cancelled")
        if line.startswith("out_time_us=") and duration and on_progress:
            try:
                us = int(line.split("=", 1)[1])
                on_progress(max(0.0, min(1.0, us / 1e6 / duration)))
            except ValueError:
                pass
    proc.wait()
    t.join(timeout=2)
    if proc.returncode != 0:
        raise MediaError("ffmpeg failed: " + "".join(err_tail[-6:]).strip())


def detect_silence(path: str, start: float, length: float, threshold_db: float, min_silence: float,
                   stream: str = "a:0") -> List[tuple]:
    """Silent stretches (start, end) in seconds, relative to `start`, inside [start, start+length)."""
    exe = ffmpeg()
    if not exe:
        raise MediaError("ffmpeg not found")
    cmd = [exe, "-hide_banner", "-nostdin", "-ss", f"{start:.6f}", "-t", f"{length:.6f}", "-i", path,
           "-map", stream, "-af", f"silencedetect=noise={threshold_db}dB:d={min_silence}", "-f", "null", "-"]
    res = _run(cmd)
    if res.returncode != 0 and "silence_" not in res.stderr:
        raise MediaError(f"Could not read audio from {os.path.basename(path)}")
    out, cur = [], None
    for line in res.stderr.splitlines():
        m = re.search(r"silence_start:\s*(-?[\d.]+)", line)
        if m:
            cur = max(0.0, float(m.group(1)))
            continue
        m = re.search(r"silence_end:\s*([\d.]+)", line)
        if m and cur is not None:
            out.append((cur, min(length, float(m.group(1)))))
            cur = None
    if cur is not None:
        out.append((cur, length))
    return out


def loudness_envelope(path: str, start: float, length: float, points: int = 400) -> List[float]:
    """Peak level per slice, 0..1, for drawing a waveform strip in the hub."""
    exe = ffmpeg()
    if not exe or length <= 0:
        return []
    rate = 2000
    cmd = [exe, "-hide_banner", "-nostdin", "-ss", f"{start:.6f}", "-t", f"{length:.6f}", "-i", path,
           "-map", "a:0", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
    kwargs = {}
    if platform.system() == "Windows":
        kwargs["creationflags"] = 0x08000000
    res = subprocess.run(cmd, capture_output=True, **kwargs)
    raw = res.stdout
    if not raw:
        return []
    import array
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - len(raw) % 2])
    n = len(samples)
    step = max(1, n // points)
    env = []
    for i in range(0, n, step):
        chunk = samples[i:i + step]
        env.append(max(abs(min(chunk)), abs(max(chunk))) / 32768.0 if chunk else 0.0)
    return env[:points]


def grab_frame(path: str, seconds: float, out_path: str, width: int = 480) -> bool:
    exe = ffmpeg()
    if not exe:
        return False
    res = _run([exe, "-hide_banner", "-nostdin", "-y", "-ss", f"{max(0.0, seconds):.3f}", "-i", path,
                "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", out_path], timeout=60)
    return res.returncode == 0 and os.path.exists(out_path)
