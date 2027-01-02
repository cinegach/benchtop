"""A small, format-neutral timeline model.

Every reader (Resolve live, FCPXML, OTIO) produces this, and every tool works on it, so a
tool never cares where the timeline came from. All positions are in timeline frames unless
the name says otherwise.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, List, Optional

from ..timecode import to_fps


@dataclass
class Clip:
    name: str
    path: str                 # source media file ("" for generators, titles, compounds)
    src_in: int               # first source frame used, counted from the media's first frame
    src_out: int              # exclusive
    rec_in: int               # first timeline frame, counted from the timeline's first frame
    track: int = 1
    kind: str = "video"       # "video" | "audio"
    source_tc_start: int = 0  # source timecode of the media's first frame, in source frames
    color: str = ""           # clip color, if the source carries it
    ref: Any = None           # live handle (Resolve TimelineItem)
    media_ref: Any = None     # live handle (Resolve MediaPoolItem)
    src_rate: Optional[Fraction] = None   # rate of src_* frames; None means the timeline rate
    rec_duration: Optional[int] = None    # timeline frames, when it differs from the source span
    extra: dict = field(default_factory=dict)
    source_drop_frame: bool = False

    @property
    def duration(self) -> int:
        """Length on the timeline, in timeline frames."""
        return self.rec_duration if self.rec_duration is not None else self.src_out - self.src_in

    @property
    def rec_out(self) -> int:
        return self.rec_in + self.duration

    def contains(self, frame: int) -> bool:
        return self.rec_in <= frame < self.rec_out

    def rate(self, timeline_fps: Fraction) -> Fraction:
        return self.src_rate or timeline_fps

    def to_source(self, rec_frame: int, timeline_fps: Fraction) -> int:
        """Timeline frame -> source frame (handles a source rate that differs from the timeline)."""
        r = self.rate(timeline_fps)
        return self.src_in + int(round((rec_frame - self.rec_in) * r / timeline_fps))


@dataclass
class Marker:
    frame: int                # timeline frame
    name: str = ""
    note: str = ""
    color: str = "Blue"
    duration: int = 1


@dataclass
class Timeline:
    name: str
    fps: Fraction
    width: int = 1920
    height: int = 1080
    start_frame: int = 0      # record timecode of the first frame (e.g. 01:00:00:00)
    clips: List[Clip] = field(default_factory=list)
    markers: List[Marker] = field(default_factory=list)
    source_file: str = ""     # the file it was read from, when not live
    source_format: str = ""   # "resolve" | "fcpxml" | "otio"

    def __post_init__(self):
        self.fps = to_fps(self.fps)

    def video(self, track: Optional[int] = None) -> List[Clip]:
        return sorted(
            (c for c in self.clips if c.kind == "video" and (track is None or c.track == track)),
            key=lambda c: (c.track, c.rec_in),
        )

    def audio(self, track: Optional[int] = None) -> List[Clip]:
        return sorted(
            (c for c in self.clips if c.kind == "audio" and (track is None or c.track == track)),
            key=lambda c: (c.track, c.rec_in),
        )

    def tracks(self, kind: str) -> List[int]:
        return sorted({c.track for c in self.clips if c.kind == kind})

    def clip_at(self, frame: int, kind: str = "video", track: Optional[int] = None) -> Optional[Clip]:
        """Topmost clip under a timeline frame (highest track wins), or the given track."""
        hits = [c for c in self.clips if c.kind == kind and c.contains(frame) and c.path
                and (track is None or c.track == track)]
        return max(hits, key=lambda c: c.track) if hits else None

    @property
    def duration(self) -> int:
        return max((c.rec_out for c in self.clips), default=0)

    def media_paths(self) -> List[str]:
        seen, out = set(), []
        for c in self.clips:
            if c.path and c.path not in seen:
                seen.add(c.path)
                out.append(c.path)
        return out


@dataclass
class Segment:
    """A piece of source media to place on a new timeline, in source frames."""
    path: str
    src_in: int
    src_out: int
    name: str = ""
    source_tc_start: int = 0
    ref: Any = None           # Resolve MediaPoolItem when live
    src_rate: Optional[Fraction] = None   # rate of src_* frames; None means the timeline rate

    @property
    def duration(self) -> int:
        """In source frames."""
        return self.src_out - self.src_in

    def seconds(self, timeline_fps: Fraction) -> float:
        return float(Fraction(self.duration) / (self.src_rate or timeline_fps))

    def timeline_frames(self, timeline_fps: Fraction) -> int:
        r = self.src_rate or timeline_fps
        return int(round(Fraction(self.duration) * timeline_fps / r))
