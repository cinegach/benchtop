"""Talking to a running DaVinci Resolve Studio.

Resolve Studio exposes its scripting API to outside apps when
Preferences > System > General > External scripting using is set to Local.
Resolve Free 21.1+ does not offer Python scripting at all, so Benchtop works with Free through
timeline files instead (see benchtop/modes.py).

Everything Resolve-specific lives here so the tools stay testable with benchtop/mock_resolve.py.
"""
from __future__ import annotations

import importlib
import os
import platform
import sys
import time
from fractions import Fraction
from typing import Any, Callable, Dict, List, Optional

from .timecode import to_fps
from .timeline.model import Clip, Marker, Segment, Timeline

# Resolve's marker colors, as the API spells them
MARKER_COLORS = ["Blue", "Cyan", "Green", "Yellow", "Red", "Pink", "Purple", "Fuchsia",
                 "Rose", "Lavender", "Sky", "Mint", "Lemon", "Sand", "Cocoa", "Cream"]


def _api_paths() -> Dict[str, str]:
    system = platform.system()
    if system == "Darwin":
        return {
            "api": "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting",
            "lib": "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so",
        }
    if system == "Windows":
        pd = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
        pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        return {
            "api": os.path.join(pd, "Blackmagic Design", "DaVinci Resolve", "Support", "Developer", "Scripting"),
            "lib": os.path.join(pf, "Blackmagic Design", "DaVinci Resolve", "fusionscript.dll"),
        }
    return {"api": "/opt/resolve/Developer/Scripting", "lib": "/opt/resolve/libs/Fusion/fusionscript.so"}


def load_script_module():
    """Import Blackmagic's DaVinciResolveScript module, or None if Resolve isn't installed."""
    try:
        return importlib.import_module("DaVinciResolveScript")
    except ImportError:
        pass
    paths = _api_paths()
    os.environ.setdefault("RESOLVE_SCRIPT_API", paths["api"])
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", paths["lib"])
    modules = os.path.join(os.environ["RESOLVE_SCRIPT_API"], "Modules")
    if os.path.isdir(modules) and modules not in sys.path:
        sys.path.append(modules)
    try:
        return importlib.import_module("DaVinciResolveScript")
    except Exception:  # noqa: BLE001 - a broken install raises anything
        return None


def resolve_installed() -> bool:
    paths = _api_paths()
    return os.path.exists(paths["lib"]) or os.path.isdir(paths["api"])


def connect(injected: Any = None) -> Optional[Any]:
    """The Resolve object, or None. `injected` is the `resolve` global when run from Workspace > Scripts."""
    if injected is not None:
        return injected
    dvr = load_script_module()
    if dvr is None:
        return None
    try:
        return dvr.scriptapp("Resolve")
    except Exception:  # noqa: BLE001
        return None


class Live:
    """Thin wrapper around a connected Resolve, with the operations Benchtop's tools need."""

    def __init__(self, resolve: Any):
        self.resolve = resolve

    # ------------------------------------------------------------------ status
    def alive(self) -> bool:
        try:
            return self.resolve.GetProjectManager() is not None
        except Exception:  # noqa: BLE001
            return False

    def product(self) -> str:
        try:
            return f"{self.resolve.GetProductName()} {self.resolve.GetVersionString()}".strip()
        except Exception:  # noqa: BLE001
            return "DaVinci Resolve"

    @property
    def project(self):
        return self.resolve.GetProjectManager().GetCurrentProject()

    @property
    def media_pool(self):
        return self.project.GetMediaPool()

    def timeline_obj(self):
        p = self.project
        return p.GetCurrentTimeline() if p else None

    def summary(self) -> dict:
        p = self.project
        tl = p.GetCurrentTimeline() if p else None
        out = {"project": p.GetName() if p else "", "timeline": tl.GetName() if tl else ""}
        if tl:
            out["fps"] = str(tl.GetSetting("timelineFrameRate"))
            out["videoTracks"] = tl.GetTrackCount("video")
            out["audioTracks"] = tl.GetTrackCount("audio")
            out["markers"] = len(tl.GetMarkers() or {})
        return out

    # ------------------------------------------------------------------ reading
    def read_timeline(self) -> Timeline:
        tlo = self.timeline_obj()
        if tlo is None:
            raise RuntimeError("Open a timeline in Resolve first.")
        fps = to_fps(tlo.GetSetting("timelineFrameRate") or 24)
        start = int(tlo.GetStartFrame())
        tl = Timeline(
            name=tlo.GetName(), fps=fps,
            width=int(tlo.GetSetting("timelineResolutionWidth") or 1920),
            height=int(tlo.GetSetting("timelineResolutionHeight") or 1080),
            start_frame=start, source_format="resolve",
        )
        for kind in ("video", "audio"):
            for t in range(1, int(tlo.GetTrackCount(kind) or 0) + 1):
                for item in tlo.GetItemListInTrack(kind, t) or []:
                    clip = self._clip(item, kind, t, start, fps)
                    if clip:
                        tl.clips.append(clip)
        for frame, m in sorted((tlo.GetMarkers() or {}).items()):
            tl.markers.append(Marker(frame=int(frame), name=m.get("name", ""), note=m.get("note", ""),
                                     color=m.get("color", "Blue"), duration=int(m.get("duration", 1) or 1)))
        return tl

    def _clip(self, item, kind: str, track: int, tl_start: int, fps: Fraction) -> Optional[Clip]:
        mpi = item.GetMediaPoolItem()
        path, rate, tc0 = "", None, 0
        if mpi is not None:
            props = mpi.GetClipProperty() or {}
            path = props.get("File Path", "") or ""
            try:
                rate = to_fps(props.get("FPS") or fps)
            except (ValueError, ZeroDivisionError):
                rate = fps
            tc = props.get("Start TC") or ""
            if tc and ":" in tc:
                from .timecode import tc_to_frames
                try:
                    tc0 = tc_to_frames(tc, rate)
                except ValueError:
                    tc0 = 0
        rec_in = int(item.GetStart()) - tl_start
        dur = int(item.GetDuration())
        src_in = _source_start(item)
        src_len = int(round(Fraction(dur) * (rate or fps) / fps))
        return Clip(
            name=item.GetName(), path=path, src_in=src_in, src_out=src_in + src_len, rec_in=rec_in,
            track=track, kind=kind, source_tc_start=tc0, color=_safe(item.GetClipColor, ""),
            ref=item, media_ref=mpi, src_rate=rate if rate and rate != fps else None, rec_duration=dur,
        )

    def media_pool_items(self) -> List[Any]:
        out: List[Any] = []

        def walk(folder):
            out.extend(folder.GetClipList() or [])
            for sub in folder.GetSubFolderList() or []:
                walk(sub)

        walk(self.media_pool.GetRootFolder())
        return out

    # ------------------------------------------------------------------ writing
    def unique_timeline_name(self, base: str) -> str:
        p = self.project
        names = {p.GetTimelineByIndex(i).GetName() for i in range(1, int(p.GetTimelineCount() or 0) + 1)}
        if base not in names:
            return base
        n = 2
        while f"{base} {n}" in names:
            n += 1
        return f"{base} {n}"

    def build_timeline(self, name: str, segments: List[Segment], markers: List[Marker] = (),
                       progress: Optional[Callable[[float], None]] = None) -> str:
        """New timeline with segments back to back on V1/A1. Returns its name."""
        mp = self.media_pool
        name = self.unique_timeline_name(name)
        new = mp.CreateEmptyTimeline(name)
        if new is None:
            raise RuntimeError("Resolve refused to create a timeline.")
        self.project.SetCurrentTimeline(new)
        start = int(new.GetStartFrame())
        segs = [s for s in segments if s.duration > 0 and s.ref is not None]
        if not segs:
            return name
        fps = to_fps(new.GetSetting("timelineFrameRate") or 24)

        def info(seg: Segment, rec: int, inclusive: bool) -> dict:
            return {"mediaPoolItem": seg.ref, "startFrame": seg.src_in,
                    "endFrame": seg.src_out - (1 if inclusive else 0), "recordFrame": start + rec}

        # endFrame has been exclusive in recent builds and inclusive in older ones: measure it.
        first = segs[0]
        placed = mp.AppendToTimeline([info(first, 0, False)]) or []
        inclusive = False
        want = first.timeline_frames(fps)
        if placed and int(placed[0].GetDuration()) == want + 1:
            new.DeleteClips(placed)
            inclusive = True
            mp.AppendToTimeline([info(first, 0, True)])
        rec = want
        batch: List[dict] = []
        for i, seg in enumerate(segs[1:], 1):
            batch.append(info(seg, rec, inclusive))
            rec += seg.timeline_frames(fps)
            if len(batch) >= 50:
                mp.AppendToTimeline(batch)
                batch = []
                if progress:
                    progress(i / len(segs))
        if batch:
            mp.AppendToTimeline(batch)
        for m in markers:
            new.AddMarker(int(m.frame), m.color, m.name, m.note, max(1, int(m.duration)), "")
        return name

    def add_markers(self, markers: List[Marker]) -> int:
        tlo = self.timeline_obj()
        n = 0
        for m in markers:
            if tlo.AddMarker(int(m.frame), m.color, m.name, m.note, max(1, int(m.duration)), "benchtop"):
                n += 1
        return n

    def clear_benchtop_markers(self) -> None:
        tlo = self.timeline_obj()
        try:
            tlo.DeleteMarkerByCustomData("benchtop")
        except Exception:  # noqa: BLE001
            pass

    def relink(self, item, folder: str) -> bool:
        try:
            return bool(self.media_pool.RelinkClips([item], folder))
        except Exception:  # noqa: BLE001
            return False

    # ------------------------------------------------------------------ color
    def color_managed(self) -> bool:
        """True when the project uses Resolve color management (RCM or ACES), so Resolve owns input/output."""
        try:
            mode = str(self.project.GetSetting("colorScienceMode") or "")
        except Exception:  # noqa: BLE001
            return False
        return "managed" in mode.lower() or "aces" in mode.lower()

    @staticmethod
    def lut_root() -> Optional[str]:
        """Resolve's master LUT folder. Resolve only applies LUTs from here (or its custom LUT paths)."""
        env = os.environ.get("BENCHTOP_RESOLVE_LUT_DIR")
        if env:
            return env
        system = platform.system()
        if system == "Darwin":
            d = "/Library/Application Support/Blackmagic Design/DaVinci Resolve/LUT"
        elif system == "Windows":
            d = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "Blackmagic Design", "DaVinci Resolve", "Support", "LUT")
        else:
            d = "/opt/resolve/LUT"
            if not os.path.isdir(d):
                d = os.path.expanduser("~/.local/share/DaVinciResolve/LUT")
        return d if os.path.isdir(d) and os.access(d, os.W_OK) else None

    def refresh_luts(self) -> None:
        try:
            self.project.RefreshLUTList()
        except Exception:  # noqa: BLE001
            pass

    def show_on_color_page(self, item) -> None:
        """Bring the Color page up on this shot so the build happens where it can be seen."""
        _call(self.resolve, "OpenPage", "color")
        tl = self.timeline_obj()
        start = _call(item, "GetStart")
        if tl is not None and start is not None:
            try:
                from .timecode import frames_to_tc
                fps = to_fps(_call(tl, "GetSetting", "timelineFrameRate") or 24)
                start_tc = _call(tl, "GetStartTimecode") or ""
                target = frames_to_tc(int(start) + 1, fps, drop_frame=";" in start_tc)
                _call(tl, "SetCurrentTimecode", target)
            except Exception:  # noqa: BLE001
                pass

    def apply_auto_color(self, item, plan: dict, step=None) -> dict:
        """Put an Auto Color plan on one timeline item, in its own color version.

        plan: version, template (.drx or None), nodes {label: {"cdl": CDL} | {"lut": path} | {"off": why} |
              {"empty": True} | {"nr": level}}, colors {label: node colour}, reveal (seconds per node, 0 = all at once),
              fallback_lut / fallback_cdl for when no template is installed.
        step(label, i, total, entry) is called as each node is filled, so the app can follow along.
        """
        name = plan["version"]
        if not _call(item, "LoadVersionByName", name, 0):
            _call(item, "AddVersion", name, 0)
            _call(item, "LoadVersionByName", name, 0)
        graph = _call(item, "GetNodeGraph")
        template = plan.get("template")
        if template and graph is not None:
            applied = _call(graph, "ApplyGradeFromDRX", template, 0)
            if not applied:
                applied = _call(self.timeline_obj(), "ApplyGradeFromDRX", template, 0, item)
            graph = _call(item, "GetNodeGraph") or graph
            labels: Dict[str, int] = {}
            for i in range(1, int(_call(graph, "GetNumNodes") or 0) + 1):
                lab = str(_call(graph, "GetNodeLabel", i) or "").strip().upper()
                if lab:
                    labels[lab] = i
            nodes = plan.get("nodes", {})
            if applied and labels and any(k in labels for k in nodes):
                return self._build(item, graph, labels, plan, step)
        # no template: one node carries the whole thing
        lut = plan.get("fallback_lut")
        ok = True
        if lut:
            ok = self._set_lut(item, graph, 1, lut)
        elif plan.get("fallback_cdl") is not None:
            ok = bool(_call(item, "SetCDL", plan["fallback_cdl"].resolve_args(1)))
        return {"labeled": False, "nodes": 1, "ok": ok, "built": []}

    def _build(self, item, graph, labels: Dict[str, int], plan: dict, step) -> dict:
        nodes, colors = plan.get("nodes", {}), plan.get("colors", {})
        reveal = float(plan.get("reveal", 0) or 0)
        can_toggle = hasattr(graph, "SetNodeEnabled")
        if can_toggle and reveal:
            for i in labels.values():               # start dark, so each node visibly comes on
                _call(graph, "SetNodeEnabled", i, False)
            if reveal:
                time.sleep(min(reveal, 1.0))
        built, set_ok, lut_ok = [], 0, True
        order = sorted(labels.items(), key=lambda kv: kv[1])
        for n, (label, idx) in enumerate(order, 1):
            e = nodes.get(label, {"empty": True})
            if colors.get(label) is not None:
                _call(graph, "SetNodeColor", idx, colors[label])
            on = True
            if "cdl" in e:
                if _call(item, "SetCDL", e["cdl"].resolve_args(idx)):
                    set_ok += 1
                else:
                    on = False
            elif e.get("lut"):
                good = self._set_lut(item, graph, idx, e["lut"]) if isinstance(e["lut"], str) else False
                lut_ok = lut_ok and good
                on = good
            elif "off" in e:
                on = False
            if can_toggle:
                _call(graph, "SetNodeEnabled", idx, on)
            built.append({"label": label, "node": idx, "on": on, "say": e.get("say") or e.get("off") or ""})
            if step:
                step(label, n, len(order), built[-1])
            if reveal and on and ("cdl" in e or e.get("lut")):
                time.sleep(reveal)
        return {"labeled": True, "nodes": len(labels), "cdls": set_ok, "ok": lut_ok, "built": built}

    @staticmethod
    def _set_lut(item, graph, node: int, path: str) -> bool:
        """Set a LUT and read it back: Resolve returns False, or silently keeps nothing, for a LUT outside its LUT folders."""
        if graph is not None and _call(graph, "SetLUT", node, path):
            return bool(_call(graph, "GetLUT", node)) if hasattr(graph, "GetLUT") else True
        return bool(_call(item, "SetLUT", node, path))

    # ------------------------------------------------------------------ rendering
    def render_range(self, name: str, target_dir: str, mark_in: int, mark_out: int, fmt: str, codec: str,
                     extra: Optional[dict] = None) -> str:
        """Queue one render of timeline frames [mark_in, mark_out] (relative). Returns the job id."""
        p = self.project
        tlo = self.timeline_obj()
        start = int(tlo.GetStartFrame())
        p.SetCurrentRenderFormatAndCodec(fmt, codec)
        settings = {"SelectAllFrames": False, "MarkIn": start + int(mark_in), "MarkOut": start + int(mark_out),
                    "TargetDir": target_dir, "CustomName": name}
        settings.update(extra or {})
        if not p.SetRenderSettings(settings):
            raise RuntimeError(f"Resolve rejected the render settings for {name}")
        job = p.AddRenderJob()
        if not job:
            raise RuntimeError(f"Resolve could not queue {name}")
        return job

    def render_whole(self, name: str, target_dir: str, fmt: str, codec: str, extra: Optional[dict] = None) -> str:
        p = self.project
        p.SetCurrentRenderFormatAndCodec(fmt, codec)
        settings = {"SelectAllFrames": True, "TargetDir": target_dir, "CustomName": name}
        settings.update(extra or {})
        if not p.SetRenderSettings(settings):
            raise RuntimeError("Resolve rejected the render settings")
        job = p.AddRenderJob()
        if not job:
            raise RuntimeError("Resolve could not queue the render")
        return job

    def run_jobs(self, job_ids: List[str], progress: Optional[Callable[[float], None]] = None,
                 cancelled: Optional[Callable[[], bool]] = None) -> Dict[str, dict]:
        p = self.project
        p.StartRendering(job_ids, False)
        while p.IsRenderingInProgress():
            if cancelled and cancelled():
                p.StopRendering()
                raise RuntimeError("Cancelled")
            if progress:
                pct = [float((p.GetRenderJobStatus(j) or {}).get("CompletionPercentage", 0)) for j in job_ids]
                progress(sum(pct) / (100.0 * max(1, len(pct))))
            time.sleep(0.5)
        return {j: (p.GetRenderJobStatus(j) or {}) for j in job_ids}

    def job_output(self, job_id: str) -> str:
        for j in self.project.GetRenderJobList() or []:
            if j.get("JobId") == job_id:
                return os.path.join(j.get("TargetDir", ""), j.get("OutputFilename", ""))
        return ""


def _source_start(item) -> int:
    for getter in ("GetSourceStartFrame", "GetLeftOffset"):
        fn = getattr(item, getter, None)
        if fn is None:
            continue
        try:
            v = fn()
            if v is not None:
                return int(v)
        except Exception:  # noqa: BLE001
            continue
    return 0


def _call(obj, method: str, *args):
    """Call a Resolve API method that may not exist in this build; None when it doesn't or fails."""
    fn = getattr(obj, method, None) if obj is not None else None
    if fn is None:
        return None
    try:
        return fn(*args)
    except Exception:  # noqa: BLE001
        return None


def _safe(fn, default):
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return default
