"""Node trees: the structure a colorist builds, and what Auto Color puts on each node.

Resolve's scripting can't add nodes or wire them, so each tree is a saved grade (.drx) built once
by hand on the Color page (docs/node-trees.md). Auto Color picks a tree per shot from what it sees,
applies it, then fills each labeled node with its own correction, so every step can be bypassed and
read on its own:

  serial     NR > INPUT CST > EXPOSURE > BALANCE > CONTRAST > SAT > MATCH > LOOK > COLORIST > OUTPUT CST
  interview  ... CONTRAST > [SKIN | BACKGROUND] parallel > SAT > MATCH > VIGNETTE > LOOK ...
  exterior   ... CONTRAST > SAT > [HIGHLIGHTS / SKY] layer > MATCH > LOOK ...

Qualifiers and windows live in the template. Auto Color only sets the primaries inside them, and
leaves a secondary node switched off when the shot doesn't need it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np

from . import spaces as S
from .cdl import CDL
from .grade import ShotGrade
from .perceive import ShotProfile

# Resolve's node colour names
TRANSFORM, PRIMARY, SECONDARY, MATCHC, LOOKC = "Navy", "Blue", "Orange", "Teal", "Purple"


@dataclass
class NodeSpec:
    label: str
    role: str                 # what the node does, shown in the app and the report
    color: str = ""
    group: str = ""           # "parallel" or "layer" when the node sits in a split
    kind: str = "cdl"         # cdl | lut | nr | empty


@dataclass
class Tree:
    id: str
    name: str
    template: str             # file name of the saved grade
    nodes: List[NodeSpec]

    def labels(self) -> List[str]:
        return [n.label for n in self.nodes]


_HEAD = [NodeSpec("NR", "Temporal and spatial noise reduction, before anything else", TRANSFORM, kind="nr"),
         NodeSpec("INPUT CST", "Camera log to the working space", TRANSFORM, kind="lut"),
         NodeSpec("EXPOSURE", "Overall exposure, one offset for all channels", PRIMARY),
         NodeSpec("BALANCE", "White balance, red and blue against green", PRIMARY),
         NodeSpec("CONTRAST", "Contrast around mid grey", PRIMARY)]
_TAIL = [NodeSpec("LOOK", "Empty, for a show look", LOOKC, kind="empty"),
         NodeSpec("COLORIST", "Empty, for your own work", "", kind="empty"),
         NodeSpec("OUTPUT CST", "Working space to Rec.709", TRANSFORM, kind="lut")]
_SAT = NodeSpec("SAT", "Saturation", PRIMARY)
_MATCH = NodeSpec("MATCH", "Pulls the shot toward the rest of its scene", MATCHC)

TREES: Dict[str, Tree] = {
    "serial": Tree("serial", "Serial", "Benchtop Serial.drx", _HEAD + [_SAT, _MATCH] + _TAIL),
    "interview": Tree("interview", "Interview", "Benchtop Interview.drx", _HEAD + [
        NodeSpec("SKIN", "Skin, qualified: hue toward the skin line", SECONDARY, "parallel"),
        NodeSpec("BACKGROUND", "Everything but skin: a touch darker and less saturated", SECONDARY, "parallel"),
        _SAT, _MATCH,
        NodeSpec("VIGNETTE", "Soft oval window, outside darkened", SECONDARY)] + _TAIL),
    "exterior": Tree("exterior", "Exterior", "Benchtop Exterior.drx", _HEAD + [
        _SAT,
        NodeSpec("HIGHLIGHTS", "Top of the range, qualified: rolled off", SECONDARY, "layer"),
        NodeSpec("SKY", "Sky, qualified: deeper and richer", SECONDARY, "layer"),
        _MATCH] + _TAIL),
}
# the original nine-node template: BALANCE carries exposure as well
CLASSIC = Tree("classic", "Classic", "Benchtop AC0.drx", [
    NodeSpec("NR", "", TRANSFORM, kind="nr"), NodeSpec("INPUT CST", "", TRANSFORM, kind="lut"),
    NodeSpec("BALANCE", "Exposure and white balance", PRIMARY), NodeSpec("CONTRAST", "", PRIMARY),
    NodeSpec("MATCH", "", MATCHC), NodeSpec("SKIN", "", SECONDARY, kind="empty"), NodeSpec("LOOK", "", LOOKC, kind="empty"),
    NodeSpec("COLORIST", "", kind="empty"), NodeSpec("OUTPUT CST", "", TRANSFORM, kind="lut")])


# ---------------------------------------------------------------------------- seeing
@dataclass
class Content:
    skin: float = 0.0          # share of the centre of frame that reads as skin
    sky: float = 0.0           # share of the top third that reads as sky
    clipped: float = 0.0       # share of pixels in the top 3% of the display range
    sat: float = 0.0           # mean chroma of the corrected image, midtones only
    skin_cbcr: Optional[List[float]] = None
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"skin": round(self.skin, 3), "sky": round(self.sky, 3), "clipped": round(self.clipped, 4),
                "sat": round(self.sat, 3)}


_YCC = np.array([[0.2126, 0.7152, 0.0722], [-0.1146, -0.3854, 0.5], [0.5, -0.4542, -0.0458]])  # Rec.709 Y Cb Cr


def _display(shot: ShotProfile, g: ShotGrade, cdl: CDL) -> List[np.ndarray]:
    cam = shot.camera
    out = []
    for f in shot.frames:
        wk = S.to_working(f, cam["curve"], cam["gamut"], g.working)
        out.append(np.clip(S.display_rec709(cdl.apply(wk), g.working)[0], 0, 1))
    return out


def skin_mask(ycc: np.ndarray) -> np.ndarray:
    """Classic Cb/Cr skin box (Chai & Ngan), widened a little for graded footage, with a luma floor."""
    y, cb, cr = ycc[..., 0], ycc[..., 1] * 255 + 128, ycc[..., 2] * 255 + 128
    return (y > 0.12) & (y < 0.95) & (cb > 77) & (cb < 130) & (cr > 133) & (cr < 175)


def see(shot: ShotProfile, g: ShotGrade, primaries: CDL) -> Content:
    """What's in the shot, measured on the image after the primaries."""
    c = Content()
    if not shot.frames or not shot.camera:
        return c
    disp = _display(shot, g, primaries)
    skins, skies, clip, sats, cbcr = [], [], [], [], []
    for d in disp:
        h, w = d.shape[:2]
        ycc = d @ _YCC.T
        centre = ycc[h // 6: h - h // 6, w // 5: w - w // 5]
        m = skin_mask(centre)
        skins.append(float(m.mean()))
        if m.sum() > 50:
            cbcr.append(centre[m][:, 1:].mean(axis=0))
        top = d[: h // 3]
        r, gg, b = top[..., 0], top[..., 1], top[..., 2]
        skies.append(float(((b > r + 0.06) & (b >= gg - 0.02) & (top.mean(axis=-1) > 0.45)).mean()))
        clip.append(float((ycc[..., 0] > 0.97).mean()))
        mid = (ycc[..., 0] > 0.15) & (ycc[..., 0] < 0.85)     # judge colour where there's light to carry it
        ch = np.hypot(ycc[..., 1], ycc[..., 2])
        sats.append(float(ch[mid].mean() if mid.sum() > 100 else ch.mean()))
    c.skin, c.sky, c.clipped, c.sat = float(np.median(skins)), float(np.median(skies)), float(np.median(clip)), float(np.mean(sats))
    if cbcr:
        c.skin_cbcr = [float(x) for x in np.mean(cbcr, axis=0)]
    return c


def choose(content: Content, rules: dict) -> Tree:
    t = rules.get("trees", {})
    # a face fills a modest share of the centre; half the frame in skin hues is brick, wood or warm light
    face = float(t.get("skin_min", 0.04)) <= content.skin <= float(t.get("skin_max", 0.35))
    if face and content.sky < float(t.get("sky_over_skin", 0.25)):
        return TREES["interview"]
    if content.sky >= float(t.get("sky_min", 0.12)) or content.clipped >= float(t.get("clip_min", 0.01)):
        return TREES["exterior"]
    return TREES["serial"]


# ---------------------------------------------------------------------------- filling
SKIN_LINE = np.array([-0.545, 0.839])          # skin-tone line on the vectorscope (about 123 degrees), Cb/Cr
_RGB_FROM_CBCR = np.linalg.inv(_YCC)[:, 1:]      # RGB change for a Cb/Cr change at fixed luma


def _stops(working: str, s: float) -> float:
    return s * S.log_offset_per_stop(working)


def fill(tree: Tree, shot: ShotProfile, g: ShotGrade, content: Content, rules: dict) -> Dict[str, dict]:
    """What goes on each node of the tree: {"cdl": CDL} on, or {"off": reason}."""
    t = rules.get("trees", {})
    per = S.log_offset_per_stop(g.working)
    out: Dict[str, dict] = {}
    for n in tree.nodes:
        L = n.label
        if L == "NR":
            out[L] = {"nr": g.nr} if g.nr != "off" else {"off": "Clean enough, no noise reduction"}
        elif n.kind == "lut":
            out[L] = {"lut": True}
        elif n.kind == "empty":
            out[L] = {"empty": True}
        elif L == "EXPOSURE":
            out[L] = {"cdl": CDL.offset_only([g.exposure_stops * per] * 3), "say": f"{g.exposure_stops:+.2f} stops"}
        elif L == "BALANCE":
            stops = [g.exposure_stops + s for s in g.wb_stops] if tree.id == "classic" else list(g.wb_stops)
            out[L] = {"cdl": CDL.offset_only([s * per for s in stops]),
                      "say": "R {:+.2f}  G {:+.2f}  B {:+.2f}".format(*g.wb_stops)}
        elif L == "CONTRAST":
            out[L] = {"cdl": g.nodes["CONTRAST"], "say": f"{g.slope:.2f} around mid grey"}
        elif L == "MATCH":
            m = g.nodes.get("MATCH", CDL())
            out[L] = {"cdl": m, "say": "R {:+.2f}  G {:+.2f}  B {:+.2f}".format(*g.match_stops)} if not m.is_identity() \
                else {"off": "Only shot in its scene"}
        elif L == "SAT":
            want = float(t.get("target_chroma", 0.10))
            s = float(np.clip((want / max(content.sat, 1e-3)) ** 0.5, float(t.get("sat_min", 0.88)), float(t.get("sat_max", 1.25))))
            out[L] = {"cdl": CDL(sat=s), "say": f"{s:.2f}"} if abs(s - 1) > 0.02 else {"off": "Saturation already sits right"}
        elif L == "SKIN":
            if content.skin_cbcr is None or content.skin > float(t.get("skin_max", 0.35)):
                out[L] = {"off": "No skin found"}
                continue
            v = np.array(content.skin_cbcr)
            along = float(v @ SKIN_LINE)
            off_line = v - along * SKIN_LINE
            pull = float(t.get("skin_pull", 0.6))
            d_rgb = -_RGB_FROM_CBCR @ (off_line * pull)          # display-referred change at fixed luma
            # a display change of d at mid grey is about d / 0.18 stops of that channel; offsets are in stops
            lim = float(t.get("skin_max_stops", 0.25))
            stops = np.clip(np.log2(np.clip(0.45 + d_rgb, 1e-3, None) / 0.45), -lim, lim)
            out[L] = {"cdl": CDL.offset_only([float(s) * per for s in stops]),
                      "say": f"{np.degrees(np.arctan2(v[1], v[0])):.0f}° pulled toward 123°"}
        elif L == "BACKGROUND":
            ds = float(t.get("bg_stops", -0.2))
            out[L] = {"cdl": CDL(offset=[ds * per] * 3, sat=float(t.get("bg_sat", 0.9))), "say": f"{ds:+.2f} stops, sat 0.90"}
        elif L == "VIGNETTE":
            ds = float(t.get("vignette_stops", -0.33))
            out[L] = {"cdl": CDL.offset_only([ds * per] * 3), "say": f"{ds:+.2f} stops outside"}
        elif L == "HIGHLIGHTS":
            if content.clipped < float(t.get("clip_min", 0.01)) * 0.3:
                out[L] = {"off": "Highlights already sit under white"}
                continue
            pivot = float(S.CURVES[S.WORKING[g.working]["curve"]][1](np.array(1.0)))     # linear 1.0 = display white
            out[L] = {"cdl": CDL.contrast(float(t.get("rolloff_slope", 0.8)), pivot), "say": "rolled off above white"}
        elif L == "SKY":
            if content.sky < float(t.get("sky_min", 0.12)) * 0.5:
                out[L] = {"off": "No sky found"}
                continue
            out[L] = {"cdl": CDL(offset=[_stops(g.working, -0.3)] * 3, sat=1.12), "say": "-0.30 stops, sat 1.12"}
        else:
            out[L] = {"empty": True}
    return out


def plan(shot: ShotProfile, g: ShotGrade, rules: dict) -> dict:
    """Pick the tree for one shot and fill it."""
    primaries = g.chain()
    content = see(shot, g, primaries)
    tree = choose(content, rules)
    nodes = fill(tree, shot, g, content, rules)
    return {"tree": tree, "content": content, "nodes": nodes}


def share_per_scene(plans: Dict[str, dict], groups: List[List[str]]) -> None:
    """One saturation per scene: shots that cut together shouldn't swing in saturation."""
    for grp in groups:
        vals = [plans[k]["nodes"]["SAT"]["cdl"].sat for k in grp if k in plans and "cdl" in plans[k]["nodes"].get("SAT", {})]
        ons = [k for k in grp if k in plans and "SAT" in plans[k]["nodes"]]
        if len(ons) < 2:
            continue
        s = float(np.mean(vals)) if vals else 1.0
        for k in ons:
            plans[k]["nodes"]["SAT"] = {"cdl": CDL(sat=s), "say": f"{s:.2f}, shared by its scene"} if abs(s - 1) > 0.02 \
                else {"off": "Saturation already sits right for this scene"}


def describe(tree: Tree, nodes: Dict[str, dict]) -> List[dict]:
    """The tree as the app shows it: label, what it does, on or off, and the value."""
    rows = []
    for i, n in enumerate(tree.nodes, 1):
        v = nodes.get(n.label, {})
        rows.append({"n": i, "label": n.label, "role": n.role, "group": n.group, "color": n.color,
                     "on": "off" not in v and "empty" not in v, "say": v.get("say") or v.get("off") or
                     ("from the camera" if n.label == "INPUT CST" else "to Rec.709" if n.label == "OUTPUT CST" else
                      v.get("nr", "") and f"{v['nr']}" or "")})
    return rows
