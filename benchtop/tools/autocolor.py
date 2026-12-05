"""Auto Color (AC-0).

Reads each shot, picks its input transform, balances exposure and white balance, sets a gentle
contrast, matches shots within a scene, and checks the result before you see it. Every correction
is a CDL on a labeled node, so a colorist can see and change what Auto Color did.

Studio: grades go on a new color version of each clip ("Benchtop Auto Color"), so your original
        grade stays one click away. With the labeled template installed, each job has its own
        node; without it, each shot gets one LUT on one node.
Free:   writes a folder: per-shot LUTs, a CDL collection, the templates if installed, and a
        QC report with before/after previews.
"""
from __future__ import annotations

import csv
import datetime
import glob
import html
import os
import re
import shutil
from typing import Dict, List, Optional

from .. import media
from ..color import build, grade as G, qc as Q, rules as R, trees as T
from ..color.cdl import edl_comments, write_ccc
from ..color.perceive import ShotProfile, perceive
from ..color.spaces import WORKING
from ..jobs import Job
from ..timeline.edl import write_edl

DEFAULTS = {
    "working": "davinci",       # davinci | acescct
    "output": "rec709-g24",
    "strength": 1.0,            # 0.5..1: how much of each correction to apply
    "match": True,
    "cameras": {},              # shot key or file path -> camera id, when you set one by hand
    "outputDir": "",
    "watch": True,              # Studio: build each shot's nodes one at a time on the Color page
}
REVEAL_SECONDS = 0.45
VERSION_NAME = "Benchtop Auto Color"
TEMPLATE_NAMES = {"off": "Benchtop AC0.drx", "light": "Benchtop AC0 NR Light.drx", "medium": "Benchtop AC0 NR Medium.drx"}

_LAST: Dict[str, dict] = {}


def settings(params: dict) -> dict:
    p = dict(DEFAULTS)
    p.update({k: v for k, v in (params or {}).items() if v is not None and v != ""})
    p["strength"] = max(0.3, min(1.0, float(p.get("strength", 1.0))))
    if p["working"] not in WORKING:
        p["working"] = "davinci"
    return p


def cameras() -> List[dict]:
    return [{"id": c["id"], "label": c["label"]} for c in R.load().get("camera", [])]


def template_dirs() -> List[str]:
    dirs = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "color", "templates"),
            os.path.join(media.data_dir(), "autocolor", "templates")]
    if os.environ.get("BENCHTOP_TEMPLATE_DIR"):
        dirs.append(os.environ["BENCHTOP_TEMPLATE_DIR"])
    return dirs


def find_tree_template(tree: "T.Tree") -> Optional[str]:
    for d in reversed(template_dirs()):
        p = os.path.join(d, tree.template)
        if os.path.isfile(p):
            return p
    return None


def tree_for(tp: dict, nr: str) -> tuple:
    """The template to apply for a shot's tree, falling back to the classic nine nodes. (tree, path or None)"""
    path = find_tree_template(tp["tree"])
    if path:
        return tp["tree"], path
    classic = find_template(nr)
    return (T.CLASSIC, classic) if classic else (tp["tree"], None)


def find_template(nr: str = "off") -> Optional[str]:
    for d in reversed(template_dirs()):        # yours first
        p = os.path.join(d, TEMPLATE_NAMES.get(nr, TEMPLATE_NAMES["off"]))
        if os.path.isfile(p):
            return p
    return find_template("off") if nr != "off" else None


def _safe(name: str) -> str:
    return re.sub(r"[^\w\-]+", "_", name).strip("_") or "Timeline"


def _work_dir(timeline: str) -> str:
    d = os.path.join(media.data_dir(), "autocolor", _safe(timeline))
    os.makedirs(d, exist_ok=True)
    return d


def _resolve_meta(clip) -> Dict[str, str]:
    mpi = clip.media_ref
    out: Dict[str, str] = {}
    if mpi is None:
        return out
    for getter in ("GetMetadata", "GetClipProperty"):
        fn = getattr(mpi, getter, None)
        if fn is None:
            continue
        try:
            d = fn() or {}
        except Exception:  # noqa: BLE001
            continue
        for k in ("Camera Type", "Camera Manufacturer", "Gamma Notes", "Color Space Notes", "Camera Notes",
                  "Input Color Space", "Gamma", "Description", "Comments"):
            if d.get(k):
                out[k] = str(d[k])
    return out


# ---------------------------------------------------------------------------- analyze
def analyze(session, params: dict, job: Job) -> dict:
    p = settings(params)
    rules = R.load()
    tl = session.timeline(params)
    clips = [c for c in tl.clips if c.kind == "video" and c.path]
    if not clips:
        raise ValueError("No video clips with camera media on this timeline.")
    mode = "free" if (params.get("timelineFile") or not session.live) else "studio"
    shots: List[ShotProfile] = []
    for i, c in enumerate(sorted(clips, key=lambda c: (c.track, c.rec_in))):
        job.update(0.05 + 0.6 * i / len(clips), f"Reading {c.name}")
        key = f"V{c.track}-{c.rec_in}"
        rate = float(c.rate(tl.fps))
        s = ShotProfile(key=key, name=c.name, path=c.path, track=c.track, rec_in=c.rec_in, rec_out=c.rec_out,
                        src_in=c.src_in, src_out=c.src_out, rate=rate)
        override = (p["cameras"] or {}).get(key) or (p["cameras"] or {}).get(c.path)
        perceive(s, rules, _resolve_meta(c), override)
        s.clip = c  # type: ignore[attr-defined]
        shots.append(s)

    grades: Dict[str, G.ShotGrade] = {}
    for s in shots:
        if s.error or not s.camera:
            continue
        grades[s.key] = G.balance(s, rules, p["working"], p["strength"])
    job.update(0.72, "Matching scenes")
    groups = G.match(shots, grades, rules, p["strength"]) if p["match"] else [[k] for k in grades]

    job.update(0.8, "Checking")
    reports = {s.key: Q.check(s, grades[s.key], rules, mode) for s in shots if s.key in grades}
    Q.scene_match(shots, grades, groups, rules, reports)
    retried = False
    for s in shots:
        if s.key in reports and reports[s.key]["status"] == "fail" and Q.soften(grades[s.key], reports[s.key]):
            reports[s.key] = Q.check(s, grades[s.key], rules, mode)
            retried = True
    if retried:
        Q.scene_match(shots, grades, groups, rules, reports)

    job.update(0.85, "Choosing node trees")
    plans = {s.key: T.plan(s, grades[s.key], rules) for s in shots if s.key in grades}
    T.share_per_scene(plans, groups)

    pv_dir = os.path.join(_work_dir(tl.name), "previews")
    os.makedirs(pv_dir, exist_ok=True)
    _cleanup_old_previews(pv_dir)
    out_shots = []
    for i, s in enumerate(shots):
        job.update(0.88 + 0.1 * i / len(shots), "Previews")
        row = s.to_dict()
        g = grades.get(s.key)
        if g is not None and s.thumb_frame is not None:
            row["previews"] = build.previews(pv_dir, s.key, s.thumb_frame, g)
            row["grade"] = g.to_dict()
            row["qc"] = reports[s.key]
            row["scene"] = next((n for n, grp in enumerate(groups, 1) if s.key in grp), 0)
            tp = plans[s.key]
            tree, path = tree_for(tp, g.nr)
            nodes = tp["nodes"] if tree is tp["tree"] else T.fill(tree, s, g, tp["content"], rules)
            row["tree"] = {"id": tree.id, "name": tree.name, "chosen": tp["tree"].name, "installed": bool(path),
                           "content": tp["content"].to_dict(), "nodes": T.describe(tree, nodes)}
        elif not s.error and not s.camera:
            row["error"] = "Looks like log, but the camera isn't in its metadata. Pick it from the list."
            row["needsCamera"] = True
        out_shots.append(row)
    status = {"ok": 0, "warn": 0, "fail": 0}
    for r in reports.values():
        status[r["status"]] += 1
    _LAST[tl.name] = {"params": p, "shots": shots, "grades": grades, "reports": reports, "groups": groups,
                      "timeline": tl, "mode": mode, "plans": plans, "rules": rules}
    return {"timeline": tl.name, "shots": out_shots, "graded": len(grades), "skipped": len(shots) - len(grades),
            "scenes": len([g for g in groups if g]), "status": status, "working": WORKING[p["working"]]["label"],
            "template": bool(find_template()) or any(find_tree_template(t) for t in T.TREES.values()),
            "trees": {k: bool(find_tree_template(t)) for k, t in T.TREES.items()}, "wrote": pv_dir, "kind": "folder", "mode": mode}


# ---------------------------------------------------------------------------- apply
def apply(session, params: dict, job: Job) -> dict:
    p = settings(params)
    tl_name = session.timeline(params).name
    cached = _LAST.get(tl_name)
    if not cached or cached["params"] != p:
        analyze(session, params, job)
        cached = _LAST[tl_name]
    if cached["mode"] == "studio" and session.live and not params.get("timelineFile"):
        return _apply_live(session, cached, job)
    return _export(cached, p, params, job)


def _apply_live(session, c: dict, job: Job) -> dict:
    live = session.live
    working = c["params"]["working"]
    managed = live.color_managed()
    # Resolve only applies LUTs that sit in its own LUT folder, so they are written there when it can be.
    root = live.lut_root() if hasattr(live, "lut_root") else None
    luts = os.path.join(root, "Benchtop", _safe(c["timeline"].name)) if root else os.path.join(_work_dir(c["timeline"].name), "luts")
    os.makedirs(luts, exist_ok=True)
    out_lut = None if managed else build.output_lut(os.path.join(luts, f"Output_Rec709_{working}.cube"), working)
    input_cache: Dict[str, str] = {}
    done, labeled, single, failed = [], 0, 0, []
    warnings: List[str] = []
    if managed:
        warnings.append("This project uses Resolve color management, so Auto Color left the input and output transforms "
                        "to Resolve. Set each camera's input color space in the media pool.")
    shots = [s for s in c["shots"] if s.key in c["grades"]]
    rules = c.get("rules") or R.load()
    plans_c = c.get("plans") or {}
    # 1. write every LUT, then have Resolve rescan its LUT folder before anything is set
    plans = {}
    for s in shots:
        g = c["grades"][s.key]
        cam_key = f"{g.curve}_{g.gamut}_{working}"
        if not managed and cam_key not in input_cache:
            input_cache[cam_key] = build.input_lut(os.path.join(luts, f"Input_{cam_key}.cube"), g.curve, g.gamut, working)
        tp = plans_c.get(s.key) or T.plan(s, g, rules)
        tree, template = tree_for(tp, g.nr)
        nodes = dict(tp["nodes"] if tree is tp["tree"] else T.fill(tree, s, g, tp["content"], rules))
        if managed:
            nodes["INPUT CST"] = {"off": "Resolve color management does this"}
            nodes["OUTPUT CST"] = {"off": "Resolve color management does this"}
        else:
            nodes["INPUT CST"] = {"lut": input_cache[cam_key], "say": f"{g.curve} to {WORKING[working]['label']}"}
            nodes["OUTPUT CST"] = {"lut": out_lut, "say": "Rec.709 gamma 2.4"}
        plan = {"version": VERSION_NAME, "template": template, "nodes": nodes, "tree": tree.name,
                "colors": {n.label: n.color for n in tree.nodes if n.color},
                "reveal": REVEAL_SECONDS if c["params"].get("watch", True) else 0}
        if not template:
            plan["fallback_lut"] = build.full_lut(os.path.join(luts, f"{_safe(s.key)}.cube"), g) if not managed else None
            plan["fallback_cdl"] = g.chain()
        plans[s.key] = plan
    live.refresh_luts()
    # 2. build each shot's tree, node by node, and check that each grade actually landed
    for i, s in enumerate(shots):
        base = 0.05 + 0.9 * i / max(1, len(shots))
        span = 0.9 / max(1, len(shots))
        if plans[s.key]["reveal"] and hasattr(live, "show_on_color_page"):
            live.show_on_color_page(s.clip.ref)  # type: ignore[attr-defined]

        def step(label, n, total, e, s=s, base=base, span=span):
            job.update(base + span * n / total, f"{s.name} · {label}" + (f" · {e['say']}" if e.get("say") else ""))

        job.update(base, f"{s.name} · {plans[s.key]['tree']} tree")
        res = live.apply_auto_color(s.clip.ref, plans[s.key], step)  # type: ignore[attr-defined]
        if not res.get("ok", True):
            failed.append(s.name)
            continue
        if res.get("labeled"):
            labeled += 1
        else:
            single += 1
        done.append({"key": s.key, "name": s.name, "tree": plans[s.key]["tree"], **res})
    if failed:
        where = "Resolve's LUT folder" if root else "a folder Resolve doesn't read LUTs from"
        warnings.insert(0, f"Resolve didn't take the grade on {len(failed)} shot{'s' if len(failed) != 1 else ''} "
                           f"({', '.join(failed[:3])}{'…' if len(failed) > 3 else ''}). The LUTs are in {where}: {luts}")
    if single and not labeled:
        warnings.append("No node trees installed, so each shot got one LUT on one node. Install the Benchtop trees "
                        "(docs/node-trees.md) to get every correction on its own labeled node.")
    report = _write_report(os.path.join(_work_dir(c["timeline"].name), "report"), c)
    return {"timeline": c["timeline"].name, "applied": len(done), "failed": len(failed), "labeled": labeled, "singleNode": single,
            "version": VERSION_NAME, "warnings": warnings, "wrote": report, "kind": "folder", "shots": done}


def _export(c: dict, p: dict, params: dict, job: Job) -> dict:
    tl = c["timeline"]
    working = p["working"]
    base = p.get("outputDir") or (os.path.dirname(params["timelineFile"]) if params.get("timelineFile") else _work_dir(tl.name))
    out = os.path.join(base, f"{_safe(tl.name)} - Auto Color")
    luts = os.path.join(out, "LUTs")
    os.makedirs(luts, exist_ok=True)
    build.output_lut(os.path.join(luts, f"00_Output_Rec709_{working}.cube"), working)
    inputs = set()
    ccc, events = {}, []
    shots = [s for s in c["shots"] if s.key in c["grades"]]
    for i, s in enumerate(shots):
        job.update(0.05 + 0.85 * i / max(1, len(shots)), f"LUT for {s.name}")
        g = c["grades"][s.key]
        name = f"{_safe(s.key)}_{_safe(os.path.splitext(s.name)[0])}"
        build.full_lut(os.path.join(luts, f"{name}.cube"), g)
        build.grade_lut(os.path.join(luts, "working-space", f"{name}_grade.cube"), g)
        if (g.curve, g.gamut) not in inputs:
            inputs.add((g.curve, g.gamut))
            build.input_lut(os.path.join(luts, f"00_Input_{g.curve}_{g.gamut}_{working}.cube"), g.curve, g.gamut, working)
        ccc[name] = g.chain()
        clip = s.clip  # type: ignore[attr-defined]
        events.append({"path": s.path, "src_in": clip.source_tc_start + clip.src_in,
                       "src_out": clip.source_tc_start + clip.src_out, "rec_in": tl.start_frame + s.rec_in,
                       "rec_out": tl.start_frame + s.rec_out, "shot": name, "comments": edl_comments(g.chain())})
    write_ccc(os.path.join(out, "AutoColor.ccc"), ccc)
    write_edl(os.path.join(out, "AutoColor_CDL.edl"), f"{tl.name} AUTO COLOR", events, tl.fps)
    tpl = find_template()
    if tpl:
        tdir = os.path.join(out, "Templates")
        os.makedirs(tdir, exist_ok=True)
        for nr in TEMPLATE_NAMES:
            t = find_template(nr)
            if t:
                shutil.copy2(t, os.path.join(tdir, os.path.basename(t)))
    report = _write_report(out, c)
    _write_steps(os.path.join(out, "How to apply.txt"), bool(tpl))
    return {"timeline": tl.name, "applied": len(shots), "wrote": out, "kind": "folder", "report": report,
            "luts": len(shots), "template": bool(tpl)}


def _write_steps(path: str, template: bool) -> None:
    lines = [
        "Auto Color: applying the grade in Resolve",
        "",
        "One LUT per shot (Resolve Free and Studio):",
        "  1. Color page, select a clip.",
        "  2. Right-click its first node > LUT > browse to LUTs/ and pick the file with that shot's number.",
        "     Shot numbers are V<track>-<timeline frame>, the same as in report.html.",
        "  3. Add a node after it for your own work.",
        "",
    ]
    if template:
        lines += [
            "Labeled nodes:",
            "  1. Gallery > right-click > Import, choose Templates/Benchtop AC0.drx.",
            "  2. Apply it to a clip, put 00_Input_*.cube on INPUT CST and 00_Output_*.cube on OUTPUT CST,",
            "     then type the CDL values from report.csv into BALANCE, CONTRAST and MATCH.",
            "",
        ]
    else:
        lines += ["Labeled nodes need the Benchtop AC0 template (see docs/auto-color-plan.md on GitHub).", ""]
    lines += [
        "Other files:",
        "  AutoColor.ccc        ASC CDL collection, one correction per shot, for apps that read CDLs",
        "  AutoColor_CDL.edl    the same CDLs as *ASC_SOP comments on an EDL of the timeline",
        "  LUTs/working-space/  each shot's correction alone, in the working space, for your own CST pipeline",
    ]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _write_report(folder: str, c: dict) -> str:
    os.makedirs(folder, exist_ok=True)
    e = html.escape
    rows, csv_rows = [], []
    for s in c["shots"]:
        g = c["grades"].get(s.key)
        r = c["reports"].get(s.key)
        cam = (s.camera or {}).get("label", "Unknown")
        if g is None:
            rows.append(f'<tr><td class="k">{e(s.key)}</td><td>{e(s.name)}</td><td colspan="5" class="dim">{e(s.error or "Camera needed")}</td></tr>')
            csv_rows.append([s.key, s.name, cam, "", "", "", "", "skipped", s.error or "camera needed"])
            continue
        pv = os.path.join(_work_dir(c["timeline"].name), "previews")
        imgs = ""
        for kind in ("before", "after"):
            src = os.path.join(pv, f"{''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in s.key)}_{kind}.png")
            if os.path.exists(src):
                dst = os.path.join(folder, "previews", os.path.basename(src))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if os.path.abspath(src) != os.path.abspath(dst):
                    shutil.copy2(src, dst)
                imgs += f'<img src="previews/{e(os.path.basename(src))}" alt="{kind}">'
        checks = "".join(f'<span class="chip {c2["level"]}">{e(c2["check"])}</span>' for c2 in r["checks"])
        notes = "<br>".join(e(n) for n in g.notes)
        rows.append(f'<tr><td class="k">{e(s.key)}</td><td><b>{e(s.name)}</b><div class="dim">{e(cam)} · {e(s.detected_by)}</div></td>'
                    f'<td class="pv">{imgs}</td><td class="mono">{g.exposure_stops:+.2f}</td>'
                    f'<td class="mono">{" ".join(f"{x:+.2f}" for x in g.wb_stops)}</td><td class="mono">{g.slope:.3f}</td>'
                    f'<td><span class="chip {r["status"]}">{r["status"].upper()}</span> {checks}<div class="dim">{notes}</div></td></tr>')
        csv_rows.append([s.key, s.name, cam, f"{g.exposure_stops:+.3f}", " ".join(f"{x:+.3f}" for x in g.wb_stops),
                         f"{g.slope:.4f}", " ".join(f"{x:+.3f}" for x in g.match_stops), r["status"],
                         "; ".join(f"{c2['check']}: {c2['note']}" for c2 in r["checks"])])
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{e(c["timeline"].name)} · Auto Color</title>
<style>
body{{margin:0;padding:40px 44px;background:#07080c;color:#e6e9ef;font:14px/1.45 -apple-system,"Segoe UI",Roboto,sans-serif}}
h1{{font-size:26px;margin:0 0 4px}} .meta{{color:#8a93a3;font-size:12px;letter-spacing:.08em;text-transform:uppercase;margin-bottom:24px}}
table{{width:100%;border-collapse:separate;border-spacing:0 8px}} th{{text-align:left;font-size:11px;letter-spacing:.1em;text-transform:uppercase;color:#8a93a3;font-weight:500;padding:0 12px}}
td{{background:#0f121a;padding:12px;vertical-align:middle;border-top:1px solid rgba(255,255,255,.08);border-bottom:1px solid rgba(255,255,255,.08)}}
.k{{font-weight:700;color:#00aeef;white-space:nowrap}} .pv img{{width:160px;border-radius:6px;margin-right:6px;display:inline-block}}
.mono{{font-family:"JetBrains Mono",ui-monospace,Menlo,monospace;font-size:12px;white-space:nowrap}} .dim{{color:#8a93a3;font-size:12px}}
.chip{{display:inline-block;font-size:11px;padding:2px 8px;border-radius:99px;margin:0 4px 4px 0;border:1px solid rgba(255,255,255,.12)}}
.chip.ok{{color:#4fe0a6}} .chip.warn{{color:#ffb547;border-color:#ffb54766}} .chip.fail{{color:#ff5c7a;border-color:#ff5c7a66}}
</style></head><body>
<h1>{e(c["timeline"].name)} · Auto Color</h1>
<div class="meta">{len(c["grades"])} graded · {e(WORKING[c["params"]["working"]]["label"])} · {e(stamp)}</div>
<table><thead><tr><th>Shot</th><th>Clip</th><th>Before / after</th><th>Exposure</th><th>WB (R G B stops)</th><th>Contrast</th><th>QC</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></body></html>"""
    with open(os.path.join(folder, "report.html"), "w", encoding="utf-8") as f:
        f.write(doc)
    with open(os.path.join(folder, "report.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Shot", "Clip", "Camera", "Exposure (stops)", "WB R G B (stops)", "Contrast", "Match R G B (stops)", "QC", "Checks"])
        w.writerows(csv_rows)
    return folder


def run(session, action: str, params: dict, job: Job) -> dict:
    if action == "apply":
        return apply(session, params, job)
    return analyze(session, params, job)


def _cleanup_old_previews(folder: str) -> None:
    for f in glob.glob(os.path.join(folder, "*.png")):
        try:
            os.remove(f)
        except OSError:
            pass
