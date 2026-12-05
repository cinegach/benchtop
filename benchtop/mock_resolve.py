"""A stand-in for Resolve Studio's scripting API.

Used by the tests, by `python -m benchtop --demo` (so the hub can be developed and screenshotted
without Resolve), and by contributors who don't own Studio. It implements only the calls
benchtop/resolve_bridge.py makes. If you add a call there, add it here.
"""
from __future__ import annotations

import json
import os
import uuid
from typing import Dict, List, Optional



class MockMediaPoolItem:
    def __init__(self, path: str, fps: float = 24, frames: int = 2400, start_tc: str = "00:00:00:00"):
        self.path, self.fps, self.frames, self.start_tc = path, fps, frames, start_tc

    def GetName(self):
        return os.path.basename(self.path)

    def GetClipProperty(self, key: Optional[str] = None):
        props = {"File Path": self.path, "FPS": self.fps, "Frames": str(self.frames),
                 "Start TC": self.start_tc, "Clip Name": self.GetName()}
        return props if key is None else props.get(key, "")

    def GetMetadata(self, key: Optional[str] = None):
        meta = getattr(self, "metadata", {}) or {}
        return dict(meta) if key is None else meta.get(key, "")


class MockGraph:
    """A clip's node graph. A mock .drx is a JSON file: {"labels": ["NR", "INPUT CST", ...]}."""

    def __init__(self):
        self.labels = [""]
        self.luts: Dict[int, str] = {}
        self.enabled: Dict[int, bool] = {}
        self.colors: Dict[int, str] = {}
        self.log: List[tuple] = []          # (call, node, value), in order, so tests can check the build

    def SetNodeEnabled(self, i, on):
        if not 1 <= i <= len(self.labels):
            return False
        self.enabled[i] = bool(on)
        self.log.append(("enable", i, bool(on)))
        return True

    def GetNodeEnabled(self, i):
        return self.enabled.get(i, True)

    def SetNodeColor(self, i, color):
        if not 1 <= i <= len(self.labels):
            return False
        self.colors[i] = color
        return True

    def GetNodeColor(self, i):
        return self.colors.get(i, "")

    def SetNodeLabel(self, i, label):
        if not 1 <= i <= len(self.labels):
            return False
        self.labels[i - 1] = label
        return True

    def GetNumNodes(self):
        return len(self.labels)

    def GetNodeLabel(self, i):
        return self.labels[i - 1] if 1 <= i <= len(self.labels) else ""

    def SetLUT(self, i, path):
        if not (1 <= i <= len(self.labels)) or not os.path.isfile(path):
            return False
        root = os.environ.get("BENCHTOP_RESOLVE_LUT_DIR")
        if root and not os.path.abspath(path).startswith(os.path.abspath(root) + os.sep):
            return False   # real Resolve refuses LUTs outside its LUT folders
        self.luts[i] = path
        return True

    def GetLUT(self, i):
        return self.luts.get(i, "") if isinstance(self.luts, dict) else ""

    def ApplyGradeFromDRX(self, path, mode=0):
        try:
            with open(path, encoding="utf-8") as f:
                self.labels = list(json.load(f)["labels"])
        except (OSError, ValueError, KeyError):
            return False
        self.luts, self.enabled, self.colors = {}, {}, {}
        return True


class MockTimelineItem:
    def __init__(self, mpi: Optional[MockMediaPoolItem], start: int, duration: int, src_in: int, color: str = ""):
        self.mpi, self.start, self.duration, self.src_in, self.color = mpi, start, duration, src_in, color

    def GetName(self):
        return self.mpi.GetName() if self.mpi else "Title"

    def GetMediaPoolItem(self):
        return self.mpi

    def GetStart(self):
        return self.start

    def GetEnd(self):
        return self.start + self.duration

    def GetDuration(self):
        return self.duration

    def GetSourceStartFrame(self):
        return self.src_in

    def GetClipColor(self):
        return self.color

    # color: versions, each with its own node graph and CDLs
    def _versions(self):
        if not hasattr(self, "versions"):
            self.versions = {"Version 1": {"graph": MockGraph(), "cdl": {}}}
            self.current_version = "Version 1"
        return self.versions

    def AddVersion(self, name, kind=0):
        v = self._versions()
        if name in v:
            return False
        v[name] = {"graph": MockGraph(), "cdl": {}}
        return True

    def LoadVersionByName(self, name, kind=0):
        if name not in self._versions():
            return False
        self.current_version = name
        return True

    def GetVersionNameList(self, kind=0):
        return list(self._versions())

    def GetNodeGraph(self, layer=1):
        return self._versions()[self.current_version]["graph"]

    def SetCDL(self, cdl):
        v = self._versions()[self.current_version]
        idx = int(cdl.get("NodeIndex", 0))
        if not 1 <= idx <= v["graph"].GetNumNodes():
            return False
        v["cdl"][idx] = dict(cdl)
        v["graph"].log.append(("cdl", idx, dict(cdl)))
        return True

    def SetLUT(self, idx, path):
        return self.GetNodeGraph().SetLUT(idx, path)


class MockTimeline:
    def __init__(self, name: str, fps: float = 24, start: int = 86400, width: int = 1920, height: int = 1080,
                 end_exclusive: bool = True):
        self.name, self.fps, self.start, self.width, self.height = name, fps, start, width, height
        self.tracks: Dict[str, Dict[int, List[MockTimelineItem]]] = {"video": {1: []}, "audio": {1: []}}
        self.markers: Dict[int, dict] = {}
        self.end_exclusive = end_exclusive

    def GetName(self):
        return self.name

    def GetSetting(self, key):
        return {"timelineFrameRate": str(self.fps), "timelineResolutionWidth": str(self.width),
                "timelineResolutionHeight": str(self.height)}.get(key, "")

    def GetStartFrame(self):
        return self.start

    def GetEndFrame(self):
        return self.start + max((i.start + i.duration - self.start for t in self.tracks["video"].values() for i in t), default=0)

    def GetTrackCount(self, kind):
        return len(self.tracks.get(kind, {}))

    def GetItemListInTrack(self, kind, idx):
        return list(self.tracks.get(kind, {}).get(idx, []))

    def GetMarkers(self):
        return dict(self.markers)

    def AddMarker(self, frame, color, name, note, duration, custom=""):
        if frame in self.markers:
            return False
        self.markers[int(frame)] = {"color": color, "name": name, "note": note, "duration": duration, "customData": custom}
        return True

    def DeleteMarkerByCustomData(self, custom):
        for f in [f for f, m in self.markers.items() if m.get("customData") == custom]:
            del self.markers[f]
        return True

    def DeleteClips(self, items, ripple=False):
        for kind in self.tracks:
            for t in self.tracks[kind]:
                self.tracks[kind][t] = [i for i in self.tracks[kind][t] if i not in items]
        return True

    # helpers for building fixtures
    def add(self, mpi: MockMediaPoolItem, rec: int, src_in: int, duration: int, track: int = 1, audio: bool = True,
            color: str = ""):
        self.tracks["video"].setdefault(track, []).append(MockTimelineItem(mpi, self.start + rec, duration, src_in, color))
        if audio:
            self.tracks["audio"].setdefault(track, []).append(MockTimelineItem(mpi, self.start + rec, duration, src_in))


class MockFolder:
    def __init__(self, name="Master"):
        self.name, self.clips, self.subs = name, [], []

    def GetClipList(self):
        return list(self.clips)

    def GetSubFolderList(self):
        return list(self.subs)

    def GetName(self):
        return self.name


class MockMediaPool:
    def __init__(self, project: "MockProject"):
        self.project = project
        self.root = MockFolder()
        self.relinked: List[tuple] = []

    def GetRootFolder(self):
        return self.root

    def CreateEmptyTimeline(self, name):
        tl = MockTimeline(name, fps=self.project.fps, end_exclusive=self.project.end_exclusive)
        self.project.timelines.append(tl)
        return tl

    def AppendToTimeline(self, infos):
        tl = self.project.current
        out = []
        for info in infos:
            mpi = info["mediaPoolItem"]
            dur = info["endFrame"] - info["startFrame"] + (0 if tl.end_exclusive else 1)
            rec = info.get("recordFrame", tl.GetEndFrame())
            item = MockTimelineItem(mpi, rec, dur, info["startFrame"])
            tl.tracks["video"].setdefault(info.get("trackIndex", 1), []).append(item)
            tl.tracks["audio"].setdefault(info.get("trackIndex", 1), []).append(MockTimelineItem(mpi, rec, dur, info["startFrame"]))
            out.append(item)
        return out

    def RelinkClips(self, items, folder):
        ok = True
        for it in items:
            cand = os.path.join(folder, os.path.basename(it.path))
            if os.path.exists(cand):
                it.path = cand
                self.relinked.append((it, folder))
            else:
                ok = False
        return ok


class MockProject:
    def __init__(self, name="Demo Project", fps=24, end_exclusive=True):
        self.name, self.fps, self.end_exclusive = name, fps, end_exclusive
        self.timelines: List[MockTimeline] = []
        self.current: Optional[MockTimeline] = None
        self.pool = MockMediaPool(self)
        self.render_settings: dict = {}
        self.format = ("mov", "ProRes422HQ")
        self.jobs: List[dict] = []

    def GetName(self):
        return self.name

    def GetSetting(self, key=None):
        settings = {"colorScienceMode": getattr(self, "color_mode", "davinciYRGB")}
        return settings if key is None else settings.get(key, "")

    def RefreshLUTList(self):
        return True

    def GetMediaPool(self):
        return self.pool

    def GetCurrentTimeline(self):
        return self.current

    def SetCurrentTimeline(self, tl):
        self.current = tl
        return True

    def GetTimelineCount(self):
        return len(self.timelines)

    def GetTimelineByIndex(self, i):
        return self.timelines[i - 1]

    def SetCurrentRenderFormatAndCodec(self, fmt, codec):
        self.format = (fmt, codec)
        return True

    def SetRenderSettings(self, s):
        self.render_settings.update(s)
        return True

    def AddRenderJob(self):
        jid = uuid.uuid4().hex[:8]
        ext = self.format[0]
        self.jobs.append({"JobId": jid, "TargetDir": self.render_settings.get("TargetDir", ""),
                          "OutputFilename": f"{self.render_settings.get('CustomName', 'render')}.{ext}",
                          "settings": dict(self.render_settings), "format": self.format})
        return jid

    def StartRendering(self, ids, interactive=False):
        for j in self.jobs:
            if j["JobId"] in ids and j["TargetDir"]:
                os.makedirs(j["TargetDir"], exist_ok=True)
                with open(os.path.join(j["TargetDir"], j["OutputFilename"]), "wb") as f:
                    f.write(b"mock render")
        return True

    def IsRenderingInProgress(self):
        return False

    def StopRendering(self):
        return True

    def GetRenderJobStatus(self, jid):
        return {"JobStatus": "Complete", "CompletionPercentage": 100}

    def GetRenderJobList(self):
        return list(self.jobs)


class MockProjectManager:
    def __init__(self, project):
        self.project = project

    def GetCurrentProject(self):
        return self.project


class MockResolve:
    def __init__(self, project: Optional[MockProject] = None, product="DaVinci Resolve Studio", version="21.2.1"):
        self.project = project or MockProject()
        self.product, self.version = product, version

    def GetProjectManager(self):
        return MockProjectManager(self.project)

    def OpenPage(self, page):
        self.page = page
        return True

    def GetProductName(self):
        return self.product

    def GetVersionString(self):
        return self.version


def demo_resolve(media: Dict[str, str], fps: int = 24) -> MockResolve:
    """A small edit built on real sample media files (see benchtop.demo)."""
    proj = MockProject("Coffee Shop Doc", fps=fps)
    tl = MockTimeline("Interview Assembly v3", fps=fps)
    proj.timelines.append(tl)
    proj.current = tl
    items = {k: MockMediaPoolItem(p, fps=fps, frames=int(fps * 60), start_tc="14:22:05:00") for k, p in media.items()}
    proj.pool.root.clips = list(items.values())
    broll = MockFolder("B-Roll")
    proj.pool.root.subs.append(broll)
    rec = 0
    for key in ("interview_a", "interview_b"):
        if key in items:
            n = int(fps * 24)
            tl.add(items[key], rec, int(fps * 2), n)
            rec += n
    if "broll" in items:
        broll.clips.append(items["broll"])
        tl.add(items["broll"], int(fps * 8), 0, int(fps * 4), track=2, audio=False, color="Orange")
        tl.add(items["broll"], int(fps * 30), int(fps * 6), int(fps * 3), track=2, audio=False, color="Orange")
    for i, (sec, note) in enumerate([(9, "Sky replace"), (31, "Remove boom shadow"), (40, "Screen insert")]):
        tl.AddMarker(int(sec * fps), "Red", f"VFX {i + 1}", note, int(fps * 2))
    tl.AddMarker(int(18 * fps), "Blue", "Music hit", "", 1)
    day2 = MockFolder("Day 2")
    proj.pool.root.subs.append(day2)
    day2.clips += [MockMediaPoolItem("/Volumes/SHOOT_B/Day2/A014_C003_0412.mov", fps=fps),
                   MockMediaPoolItem("/Volumes/SHOOT_B/Day2/A015_C001_0412.mov", fps=fps)]
    return MockResolve(proj)
