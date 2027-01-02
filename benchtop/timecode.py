"""Frame rates, timecode and time conversions.

Frame rates are kept as Fractions so 23.976 is exactly 24000/1001 and nothing drifts.
A semicolon before the frame number denotes drop-frame timecode at 29.97 or 59.94 fps.
"""
from __future__ import annotations

from fractions import Fraction

_NTSC = {
    23.976: Fraction(24000, 1001),
    29.97: Fraction(30000, 1001),
    47.952: Fraction(48000, 1001),
    59.94: Fraction(60000, 1001),
    119.88: Fraction(120000, 1001),
}


def to_fps(value) -> Fraction:
    """Accept 24, 23.976, '23.976', '24000/1001', Fraction. Return an exact Fraction."""
    if isinstance(value, Fraction):
        return value
    if isinstance(value, str):
        value = value.strip()
        if "/" in value:
            num, den = value.split("/", 1)
            return Fraction(int(num), int(den))
        value = float(value)
    if isinstance(value, int):
        return Fraction(value)
    for approx, exact in _NTSC.items():
        if abs(float(value) - approx) < 0.005:
            return exact
    return Fraction(value).limit_denominator(1001)


def nominal(fps: Fraction) -> int:
    """Timecode base: 24 for 23.976, 30 for 29.97."""
    return int(round(float(fps)))


def _drop_count(fps: Fraction) -> int:
    if fps not in (_NTSC[29.97], _NTSC[59.94]):
        raise ValueError("Drop-frame timecode requires 29.97 or 59.94 fps")
    return 2 if fps == _NTSC[29.97] else 4


def frames_to_tc(frames: int, fps, *, drop_frame: bool = False) -> str:
    fps = to_fps(fps)
    base = nominal(fps)
    sign = "-" if frames < 0 else ""
    frames = abs(int(frames))
    if drop_frame:
        # Each ten-minute block starts with one full minute, followed by
        # nine shorter minutes that skip labels at the start of second zero.
        skip = _drop_count(fps)
        full = base * 60
        blocks, offset = divmod(frames, full * 10 - 9 * skip)
        short_minutes = 0 if offset < full else 1 + (offset - full) // (full - skip)
        frames += skip * (9 * blocks + short_minutes)
    sep = ";" if drop_frame else ":"
    ff = frames % base
    total_s = frames // base
    return f"{sign}{total_s // 3600:02d}:{(total_s // 60) % 60:02d}:{total_s % 60:02d}{sep}{ff:02d}"


def tc_to_frames(tc: str, fps) -> int:
    fps = to_fps(fps)
    base = nominal(fps)
    sign = -1 if tc.startswith("-") else 1
    parts = tc.removeprefix("-").replace(";", ":").split(":")
    if len(parts) != 4:
        raise ValueError(f"Not a timecode: {tc!r}")
    hh, mm, ss, ff = (int(p) for p in parts)
    minutes = hh * 60 + mm
    frames = (minutes * 60 + ss) * base + ff
    if ";" in tc:
        skip = _drop_count(fps)
        if tc.count(";") != 1 or ":" in tc.split(";")[1] or not (
            hh >= 0 and 0 <= mm < 60 and 0 <= ss < 60 and 0 <= ff < base
        ):
            raise ValueError(f"Invalid drop-frame timecode: {tc!r}")
        if mm % 10 and ss == 0 and ff < skip:
            raise ValueError(f"Skipped drop-frame label: {tc!r}")
        frames -= skip * (minutes - minutes // 10)
    return sign * frames


def source_timecode(tc: str, fps) -> tuple[int, bool]:
    """Read optional media metadata, keeping the label mode alongside the frame count."""
    if not tc or not fps:
        return 0, False
    rate = to_fps(fps)
    # Some tags use a semicolon even at integer rates. Preserve the old
    # nominal count there without relaxing the public drop-frame parser.
    if rate not in (_NTSC[29.97], _NTSC[59.94]):
        tc = tc.replace(";", ":")
    try:
        return tc_to_frames(tc, rate), ";" in tc
    except ValueError:
        return 0, False


def frames_to_seconds(frames: int, fps) -> float:
    return float(Fraction(int(frames)) / to_fps(fps))


def seconds_to_frames(seconds: float, fps, rounding: str = "nearest") -> int:
    exact = Fraction(seconds).limit_denominator(1_000_000) * to_fps(fps)
    if rounding == "floor":
        return int(exact.__floor__())
    if rounding == "ceil":
        return int(exact.__ceil__())
    return int(round(exact))


def fps_label(fps) -> str:
    f = float(to_fps(fps))
    return f"{f:.3f}".rstrip("0").rstrip(".")
