"""VFX pull list.

Mark your VFX shots (markers of one color, a clip color, or a dedicated track) and get a
vendor-ready pull: shot codes, source timecodes with handles, a CSV, an EDL, a printable pull
sheet with thumbnails, and (optionally) the plates.

Studio: plates render through Resolve's render queue, exactly as the timeline plays them.
        Use an ungraded timeline (or bypass grades) when you want clean plates.
Free:   plates are cut from the camera files with ffmpeg, ungraded. Raw formats ffmpeg can't
        read (BRAW, R3D, ARRIRAW) are listed for you to render in Resolve with the EDL.
"""
from __future__ import annotations

import csv
import datetime
import html
import os
import re
from typing import List

from .. import media
from ..jobs import Job
from ..timecode import fps_label, frames_to_tc
from ..timeline.edl import write_edl
from ..timeline.model import Clip, Timeline

DEFAULTS = {
    "source": "markers",        # markers | clipColor | track
    "markerColor": "Red",
    "clipColor": "Orange",
    "track": 2,
    "handles": 8,
    "prefix": "SH",
    "startNumber": 10,
    "step": 10,
    "digits": 3,
    "plates": "none",           # none | prores4444 | exr
    "outputDir": "",
    "title": "",
}

RAW_EXT = {".braw", ".r3d", ".ari", ".arx", ".crm", ".nev"}
# These codes also name thumbnails and plates, including on Windows.
MARKER_CODE = re.compile(r"(?!COM[1-9]$|LPT[1-9]$)[A-Z]+[_-]?[0-9]+", re.ASCII | re.IGNORECASE)


def settings(params: dict) -> dict:
    p = dict(DEFAULTS)
    p.update({k: v for k, v in (params or {}).items() if v is not None and v != ""})
    return p


def shot_code(p: dict, index: int) -> str:
    n = int(p["startNumber"]) + index * int(p["step"])
    return f"{p['prefix']}{n:0{int(p['digits'])}d}"


def find_shots(tl: Timeline, p: dict) -> List[dict]:
    shots = []
    if p["source"] == "markers":
        want = (p.get("markerColor") or "any").lower()
        for m in tl.markers:
            if want != "any" and m.color.lower() != want:
                continue
            clip = tl.clip_at(m.frame, "video")
            if clip is None:
                continue
            if m.duration > 1:
                a = max(m.frame, clip.rec_in)
                b = min(m.frame + m.duration, clip.rec_out)
            else:
                a, b = clip.rec_in, clip.rec_out
            shots.append({"clip": clip, "rec_in": a, "rec_out": b, "note": m.note or m.name, "marker": m.name})
    elif p["source"] == "clipColor":
        want = (p.get("clipColor") or "").lower()
        for c in tl.video():
            if c.path and c.color.lower() == want:
                shots.append({"clip": c, "rec_in": c.rec_in, "rec_out": c.rec_out, "note": "", "marker": ""})
    else:
        for c in tl.video(int(p["track"])):
            if c.path:
                shots.append({"clip": c, "rec_in": c.rec_in, "rec_out": c.rec_out, "note": "", "marker": ""})
    shots.sort(key=lambda s: s["rec_in"])
    return shots


def describe(tl: Timeline, p: dict, shots: List[dict]) -> List[dict]:
    """Every number a vendor needs, per shot. Source frames are in the clip's own rate."""
    h = int(p["handles"])
    rows = []
    # Reserve explicit codes before assigning ordinal fallbacks to avoid shared filenames.
    marker_codes = {}
    used = set()
    for i, s in enumerate(shots):
        code = s["marker"]
        if MARKER_CODE.fullmatch(code) and code.casefold() not in used:
            marker_codes[i] = code
            used.add(code.casefold())

    for i, s in enumerate(shots):
        code = marker_codes.get(i)
        if code is None:
            index = i
            code = shot_code(p, index)
            while code.casefold() in used:
                index += 1
                following = shot_code(p, index)
                if following == code:
                    raise ValueError("The shot code step must be nonzero when codes collide.")
                code = following
            used.add(code.casefold())
        c: Clip = s["clip"]
        rate = c.rate(tl.fps)
        src_a = c.to_source(s["rec_in"], tl.fps)
        src_b = c.to_source(s["rec_out"], tl.fps)
        hs = int(round(h * rate / tl.fps))
        src_a_h, src_b_h = max(0, src_a - hs), src_b + hs
        rows.append({
            "shot": code,
            "clip": c.name,
            "path": c.path,
            "src_in": src_a, "src_out": src_b,
            "src_in_h": src_a_h, "src_out_h": src_b_h,
            "src_tc_in": frames_to_tc(c.source_tc_start + src_a_h, rate),
            "src_tc_out": frames_to_tc(c.source_tc_start + src_b_h, rate),
            "cut_tc_in": frames_to_tc(c.source_tc_start + src_a, rate),
            "cut_tc_out": frames_to_tc(c.source_tc_start + src_b, rate),
            "rec_in": s["rec_in"], "rec_out": s["rec_out"],
            "rec_tc_in": frames_to_tc(tl.start_frame + s["rec_in"], tl.fps),
            "rec_tc_out": frames_to_tc(tl.start_frame + s["rec_out"], tl.fps),
            "frames": s["rec_out"] - s["rec_in"],
            "frames_h": (s["rec_out"] - s["rec_in"]) + 2 * h,
            "handles": h,
            "fps": fps_label(rate),
            "note": s["note"],
            "rate": rate,
            "tc0": c.source_tc_start,
        })
    return rows


def run(session, action: str, params: dict, job: Job) -> dict:
    p = settings(params)
    tl = session.timeline(params)
    shots = find_shots(tl, p)
    rows = describe(tl, p, shots)
    preview = [{k: r[k] for k in ("shot", "clip", "src_tc_in", "src_tc_out", "rec_tc_in", "frames", "frames_h", "note")}
               for r in rows]
    colors: dict = {}
    for m in tl.markers:
        colors[m.color] = colors.get(m.color, 0) + 1
    if action == "analyze":
        return {"timeline": tl.name, "shots": preview, "count": len(rows), "markerColors": colors}
    if not rows:
        raise RuntimeError("No shots found. Check the marker color, clip color or track.")

    title = p.get("title") or tl.name
    stamp = datetime.date.today().isoformat()
    base_dir = p.get("outputDir") or (os.path.dirname(tl.source_file) if tl.source_file else os.path.expanduser("~/Desktop"))
    out = os.path.join(base_dir, f"{_safe(title)}_VFX_Pull_{stamp}")
    os.makedirs(os.path.join(out, "thumbs"), exist_ok=True)

    # thumbnails from the source files (middle of the cut range)
    for i, r in enumerate(rows):
        job.update(0.05 + 0.35 * i / len(rows), f"Thumbnail {r['shot']}")
        mid = (r["src_in"] + r["src_out"]) / 2 / float(r["rate"])
        thumb = os.path.join(out, "thumbs", f"{r['shot']}.jpg")
        r["thumb"] = f"thumbs/{r['shot']}.jpg" if media.have_ffmpeg() and media.grab_frame(r["path"], mid, thumb) else ""

    for pr, r in zip(preview, rows, strict=False):
        pr["thumb"] = os.path.join(out, r["thumb"]) if r.get("thumb") else ""
    _write_csv(os.path.join(out, f"{_safe(title)}_pull_list.csv"), rows)
    write_edl(os.path.join(out, f"{_safe(title)}_vfx_pull.edl"), f"{title} VFX PULL",
              [{"path": r["path"], "src_in": r["tc0"] + r["src_in_h"], "src_out": r["tc0"] + r["src_out_h"],
                "rec_in": tl.start_frame + r["rec_in"] - r["handles"], "rec_out": tl.start_frame + r["rec_out"] + r["handles"],
                "shot": r["shot"], "note": r["note"]} for r in rows], tl.fps)

    plates, skipped = [], []
    if p["plates"] != "none":
        plates, skipped = _plates(session, tl, p, rows, out, job, bool(params.get("timelineFile")))
    _write_sheet(os.path.join(out, f"{_safe(title)}_pull_sheet.html"), title, tl, p, rows, stamp, plates)
    return {"timeline": tl.name, "shots": preview, "count": len(rows), "markerColors": colors, "wrote": out, "kind": "folder",
            "plates": len(plates), "skipped": skipped}


def _plates(session, tl: Timeline, p: dict, rows: List[dict], out: str, job: Job, from_file: bool):
    plate_dir = os.path.join(out, "plates")
    os.makedirs(plate_dir, exist_ok=True)
    done, skipped = [], []
    if session.live and not from_file and not getattr(session, "demo", False):
        fmt, codec = ("exr", "RGBHalf") if p["plates"] == "exr" else ("mov", "ProRes4444")
        jobs = []
        for r in rows:
            jid = session.live.render_range(r["shot"], plate_dir, r["rec_in"] - r["handles"], r["rec_out"] - 1 + r["handles"], fmt, codec)
            jobs.append(jid)
        job.update(0.5, f"Rendering {len(jobs)} plates in Resolve")
        session.live.run_jobs(jobs, job.sub(0.5, 0.98), job.cancelled)
        return [r["shot"] for r in rows], []
    for i, r in enumerate(rows):
        job.update(0.4 + 0.58 * i / len(rows), f"Plate {r['shot']}")
        if os.path.splitext(r["path"])[1].lower() in RAW_EXT or not os.path.exists(r["path"]):
            skipped.append(r["shot"])
            continue
        start = r["src_in_h"] / float(r["rate"])
        n = r["src_out_h"] - r["src_in_h"]
        if p["plates"] == "exr":
            d = os.path.join(plate_dir, r["shot"])
            os.makedirs(d, exist_ok=True)
            args = ["-ss", f"{start:.6f}", "-i", r["path"], "-frames:v", str(n), "-c:v", "exr", "-pix_fmt", "gbrpf32le",
                    "-start_number", str(r["tc0"] + r["src_in_h"]), os.path.join(d, f"{r['shot']}.%07d.exr")]
        else:
            args = ["-ss", f"{start:.6f}", "-i", r["path"], "-frames:v", str(n), "-map", "0:v:0", "-c:v", "prores_ks",
                    "-profile:v", "4", "-pix_fmt", "yuva444p10le", "-timecode", r["src_tc_in"],
                    os.path.join(plate_dir, f"{r['shot']}.mov")]
        try:
            media.run_ffmpeg(args, n / float(r["rate"]), None, job.cancelled)
            done.append(r["shot"])
        except media.MediaError:
            skipped.append(r["shot"])
    return done, skipped


def _write_csv(path: str, rows: List[dict]) -> None:
    cols = [("Shot", "shot"), ("Clip", "clip"), ("Source TC In (w/ handles)", "src_tc_in"),
            ("Source TC Out (w/ handles)", "src_tc_out"), ("Cut TC In", "cut_tc_in"), ("Cut TC Out", "cut_tc_out"),
            ("Record TC In", "rec_tc_in"), ("Record TC Out", "rec_tc_out"), ("Cut Frames", "frames"),
            ("Frames w/ Handles", "frames_h"), ("Handles", "handles"), ("FPS", "fps"), ("Notes", "note"),
            ("Source Path", "path")]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([c[0] for c in cols])
        for r in rows:
            w.writerow([r[k] for _, k in cols])


def _safe(name: str) -> str:
    return re.sub(r"[^\w\-]+", "_", name).strip("_") or "Timeline"


def _write_sheet(path: str, title: str, tl: Timeline, p: dict, rows: List[dict], stamp: str, plates: List[str]) -> None:
    e = html.escape
    body = []
    for r in rows:
        img = f'<img src="{e(r["thumb"])}" alt="">' if r.get("thumb") else '<div class="noimg">no preview</div>'
        body.append(f"""
      <tr>
        <td class="shot">{e(r['shot'])}</td>
        <td class="thumb">{img}</td>
        <td><div class="clip">{e(r['clip'])}</div><div class="mono dim">{e(r['path'])}</div></td>
        <td class="mono">{e(r['src_tc_in'])}<br>{e(r['src_tc_out'])}</td>
        <td class="mono">{e(r['rec_tc_in'])}<br>{e(r['rec_tc_out'])}</td>
        <td class="mono num">{r['frames']}<span class="dim"> +{2 * r['handles']}</span></td>
        <td class="note">{e(r['note'])}</td>
      </tr>""")
    total = sum(r["frames"] for r in rows)
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{e(title)} Pull Sheet</title>
<style>
  :root {{ --bg:#07080c; --panel:#0f121a; --line:rgba(255,255,255,.08); --text:#e6e9ef; --dim:#8a93a3; --accent:#00aeef; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:40px 44px; background:var(--bg); color:var(--text);
         font:14px/1.45 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }}
  h1 {{ font-size:26px; margin:0 0 4px; letter-spacing:-.01em; }}
  .meta {{ color:var(--dim); font-size:12px; letter-spacing:.08em; text-transform:uppercase; margin-bottom:24px; }}
  .meta b {{ color:var(--accent); font-weight:600; }}
  table {{ width:100%; border-collapse:separate; border-spacing:0 8px; }}
  th {{ text-align:left; font-size:11px; letter-spacing:.1em; text-transform:uppercase; color:var(--dim); font-weight:500; padding:0 12px; }}
  td {{ background:var(--panel); padding:12px; vertical-align:middle; border-top:1px solid var(--line); border-bottom:1px solid var(--line); }}
  td:first-child {{ border-left:1px solid var(--line); border-radius:12px 0 0 12px; }}
  td:last-child {{ border-right:1px solid var(--line); border-radius:0 12px 12px 0; }}
  .shot {{ font-weight:700; font-size:16px; color:var(--accent); white-space:nowrap; }}
  .thumb img, .noimg {{ width:192px; height:108px; object-fit:cover; border-radius:8px; display:block; background:#000; }}
  .noimg {{ display:flex; align-items:center; justify-content:center; color:var(--dim); font-size:11px; }}
  .clip {{ font-weight:600; }}
  .mono {{ font-family:"JetBrains Mono", ui-monospace, Menlo, Consolas, monospace; font-size:12px; }}
  .dim {{ color:var(--dim); }}
  .num {{ white-space:nowrap; }}
  .note {{ max-width:240px; }}
  @media print {{
    body {{ background:#fff; color:#111; padding:16px; }}
    td {{ background:#fff; border-color:#ddd; }}
    .shot {{ color:#0077aa; }}
    .meta b {{ color:#0077aa; }}
    tr {{ page-break-inside:avoid; }}
  }}
</style></head><body>
<h1>{e(title)} · Pull Sheet</h1>
<div class="meta"><b>{len(rows)}</b> shots &nbsp;·&nbsp; <b>{total}</b> cut frames &nbsp;·&nbsp; handles <b>{int(p['handles'])}</b>
 &nbsp;·&nbsp; {e(fps_label(tl.fps))} fps &nbsp;·&nbsp; {e(stamp)}{' &nbsp;·&nbsp; plates <b>' + str(len(plates)) + '</b>' if plates else ''}</div>
<table>
  <thead><tr><th>Shot</th><th>Frame</th><th>Clip</th><th>Source TC (handles)</th><th>Record TC</th><th>Frames</th><th>Notes</th></tr></thead>
  <tbody>{''.join(body)}
  </tbody>
</table>
</body></html>
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
