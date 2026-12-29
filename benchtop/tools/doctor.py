"""Media doctor.

Finds offline media, tells you why (a drive that isn't plugged in, a moved folder), searches the
folders you point at, and relinks what it finds.

Studio: scans the whole media pool and relinks in place.
Free:   scans an exported timeline file and writes a relinked copy to import.
"""
from __future__ import annotations

import csv
import io
import os
import platform
import re
import time
from collections import defaultdict
from typing import Dict, List, Optional

from ..jobs import Job

SKIP_DIRS = {".git", "node_modules", ".Trash", ".Trashes", ".Spotlight-V100", ".fseventsd", "$RECYCLE.BIN",
             "System Volume Information", "Library", "CacheClip", ".cache", "__pycache__", "Proxy", "OptimizedMedia"}
MEDIA_EXT = {".mov", ".mp4", ".m4v", ".mxf", ".braw", ".r3d", ".ari", ".arx", ".crm", ".avi", ".mkv", ".mts", ".m2ts",
             ".wav", ".aif", ".aiff", ".mp3", ".m4a", ".flac", ".dng", ".exr", ".dpx", ".tif", ".tiff", ".png", ".jpg",
             ".jpeg", ".psd", ".nev", ".webm", ".mpg", ".mpeg", ".3gp", ".bwf"}

DEFAULTS = {"searchFolders": [], "maxSeconds": 90, "allowOtherFormats": False, "mapping": {}}


def settings(params: dict) -> dict:
    p = dict(DEFAULTS)
    p.update({k: v for k, v in (params or {}).items() if v is not None and v != ""})
    return p


_SEQ = re.compile(r"^(.*?)([\[\.\-_]?)(\d{3,})(\.\w+)$")


def missing_drive(path: str) -> Optional[str]:
    """Name of the drive a path lives on, when that drive isn't connected."""
    p = path.replace("\\", "/")
    if p.startswith("/Volumes/"):
        vol = p.split("/")[2]
        return None if os.path.isdir(f"/Volumes/{vol}") else vol
    if p.startswith("/media/") or p.startswith("/mnt/"):
        parts = p.split("/")
        depth = 4 if p.startswith("/media/") else 3
        if len(parts) <= depth:
            return None
        root = "/".join(parts[:depth])
        return None if os.path.isdir(root) else parts[depth - 1]
    m = re.match(r"^([A-Za-z]):/", p)
    if m and platform.system() == "Windows":
        return None if os.path.isdir(f"{m.group(1)}:/") else f"{m.group(1).upper()}:"
    return None


def default_search_folders() -> List[str]:
    out = []
    if platform.system() == "Darwin" and os.path.isdir("/Volumes"):
        for v in sorted(os.listdir("/Volumes")):
            full = f"/Volumes/{v}"
            if os.path.isdir(full) and not os.path.islink(full) and v != "Macintosh HD":
                out.append(full)
    elif platform.system() == "Windows":
        for letter in "DEFGHIJKLMNOPQRSTUVWXYZ":
            if os.path.isdir(f"{letter}:/"):
                out.append(f"{letter}:/")
    home = os.path.expanduser("~")
    for sub in ("Movies", "Videos", "Desktop", "Downloads"):
        d = os.path.join(home, sub)
        if os.path.isdir(d):
            out.append(d)
    return out


def build_index(folders: List[str], deadline: float, job: Optional[Job] = None) -> Dict[str, Dict[str, List[str]]]:
    by_name: Dict[str, List[str]] = defaultdict(list)
    by_stem: Dict[str, List[str]] = defaultdict(list)
    seen = 0
    for root in folders:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for fn in filenames:
                ext = os.path.splitext(fn)[1].lower()
                if ext not in MEDIA_EXT:
                    continue
                full = os.path.join(dirpath, fn)
                by_name[fn.lower()].append(full)
                by_stem[os.path.splitext(fn)[0].lower()].append(full)
            seen += 1
            if seen % 200 == 0:
                if job:
                    job.update(None, f"Searching {dirpath[-60:]}")
                if time.time() > deadline:
                    return {"name": by_name, "stem": by_stem, "partial": True}
    return {"name": by_name, "stem": by_stem, "partial": False}


def score(original: str, candidate: str) -> int:
    """How many trailing path parts two paths share (file name included)."""
    a = original.replace("\\", "/").lower().split("/")[::-1]
    b = candidate.replace("\\", "/").lower().split("/")[::-1]
    n = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        n += 1
    return n


def match(path: str, index: dict, other_formats: bool) -> dict:
    name = os.path.basename(path.replace("\\", "/"))
    cands = list(index["name"].get(name.lower(), []))
    kind = "exact"
    if not cands and other_formats:
        cands = list(index["stem"].get(os.path.splitext(name)[0].lower(), []))
        kind = "other-format"
    if not cands:
        return {"status": "missing"}
    ranked = sorted(cands, key=lambda c: -score(path, c))
    best = ranked[0]
    tie = len(ranked) > 1 and score(path, ranked[1]) == score(path, best)
    return {"status": "ambiguous" if tie else "found", "found": best, "candidates": ranked[:6], "match": kind}


def scan(session, params: dict, job: Job) -> dict:
    p = settings(params)
    from_file = bool(params.get("timelineFile"))
    if session.live and not from_file:
        items = []
        for it in session.live.media_pool_items():
            props = it.GetClipProperty() or {}
            path = props.get("File Path", "") or ""
            if path:
                items.append({"name": it.GetName(), "path": path, "ref": it})
        scope = "media pool"
    else:
        tl = session.timeline(params)
        items = [{"name": os.path.basename(x), "path": x, "ref": None} for x in tl.media_paths()]
        scope = os.path.basename(tl.source_file)
    rows, offline = [], []
    for it in items:
        if _exists(it["path"]):
            continue
        offline.append(it)
    folders = list(p.get("searchFolders") or []) or default_search_folders()
    if getattr(session, "demo", False) and not p.get("searchFolders"):
        from ..demo import demo_dir
        folders = [demo_dir()]
    index = build_index(folders, time.time() + float(p["maxSeconds"]), job) if offline else {"name": {}, "stem": {}}
    for i, it in enumerate(offline):
        job.update(0.8 + 0.2 * i / max(1, len(offline)), f"Matching {it['name']}")
        m = match(it["path"], index, bool(p.get("allowOtherFormats")))
        drive = missing_drive(it["path"])
        row = {"name": it["name"], "path": it["path"], "drive": drive, **m}
        rows.append(row)
        it["row"] = row
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in ("found", "ambiguous", "missing")}
    drives = sorted({r["drive"] for r in rows if r.get("drive")})
    session._doctor_cache = {"items": offline}
    return {"scope": scope, "total": len(items), "offline": len(offline), "counts": counts, "drives": drives,
            "rows": rows, "searched": folders, "partial": bool(index.get("partial"))}


def _exists(path: str) -> bool:
    if os.path.exists(path):
        return True
    m = _SEQ.match(os.path.basename(path))  # image sequences are stored as a pattern
    if m and ("%" in path or "[" in path):
        return os.path.isdir(os.path.dirname(path))
    return False


def apply(session, params: dict, job: Job) -> dict:
    """mapping: {original path: chosen path}. Defaults to every confident match from the scan."""
    mapping: Dict[str, str] = dict(params.get("mapping") or {})
    if not mapping:
        res = scan(session, params, job)
        mapping = {r["path"]: r["found"] for r in res["rows"] if r["status"] == "found"}
    if not mapping:
        return {"relinked": 0, "kind": "none", "message": "Nothing to relink."}
    from_file = bool(params.get("timelineFile"))
    if session.live and not from_file:
        cache = getattr(session, "_doctor_cache", None) or {}
        refs = {it["path"]: it["ref"] for it in cache.get("items", [])}
        if not refs:
            for it in session.live.media_pool_items():
                path = (it.GetClipProperty() or {}).get("File Path", "")
                if path in mapping:
                    refs[path] = it
        done, failed = 0, []
        for i, (old, new) in enumerate(mapping.items()):
            job.update(i / len(mapping), f"Relinking {os.path.basename(old)}")
            ref = refs.get(old)
            if ref is not None and session.live.relink(ref, os.path.dirname(new)):
                done += 1
            else:
                failed.append(old)
        return {"relinked": done, "failed": failed, "kind": "pool"}
    tl_file = params["timelineFile"]
    base, ext = os.path.splitext(tl_file)
    target = f"{base} - Relinked{ext}"
    if ext.lower() == ".otio":
        from ..timeline.otio import rewrite_paths
    else:
        from ..timeline.fcpxml import rewrite_paths
    n = rewrite_paths(tl_file, target, mapping)
    return {"relinked": n, "wrote": target, "kind": "file", "next": "In Resolve: File > Import > Timeline, pick this file."}



def missing_csv(rows: List[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["name", "path", "drive"])
    for r in rows:
        if r.get("status") == "missing":
            w.writerow([r.get("name", ""), r.get("path", ""), r.get("drive") or ""])
    return buf.getvalue()


def run(session, action: str, params: dict, job: Job) -> dict:
    if action == "apply":
        return apply(session, params, job)
    return scan(session, params, job)
