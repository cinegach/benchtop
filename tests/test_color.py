"""Auto Color: the colour maths, the rulebook, and the tool end to end against the mock Resolve."""
import json
import os
import subprocess

import numpy as np
import pytest

from conftest import needs_ffmpeg
from benchtop import tools
from benchtop.color import cdl as C, rules as R, spaces as S
from benchtop.color.grade import NODE_LABELS, balance, match
from benchtop.color.perceive import ShotProfile, detect_camera
from benchtop.color.qc import check
from benchtop.jobs import Job
from benchtop.mock_resolve import MockMediaPoolItem, MockProject, MockResolve, MockTimeline
from benchtop.resolve_bridge import Live
from benchtop.timeline import Segment
from benchtop.timeline.fcpxml import write_fcpxml

# 18% grey in each camera's encoding, from the manufacturers' white papers
GREY = {"slog3": 0.4106, "logc3": 0.3910, "logc4": 0.2784, "vlog": 0.4233, "clog3": 0.3434, "bmdfilm5": 0.3836,
        "log3g10": 0.3333, "applelog": 0.4883, "samsunglog": 0.5279, "dlog": 0.3988, "flog2": 0.3910, "nlog": 0.3637,
        "davinci_intermediate": 0.3360, "acescct": 0.4136}


@pytest.mark.parametrize("curve", sorted(GREY))
def test_curves_hit_published_grey_and_round_trip(curve):
    dec, enc = S.CURVES[curve]
    assert float(enc(np.array(0.18))) == pytest.approx(GREY[curve], abs=6e-4)
    lin = np.geomspace(1e-3, 20, 200)
    assert np.allclose(dec(enc(lin)), lin, rtol=1e-4)


def test_curves_and_gamuts_match_colour_science():
    colour = pytest.importorskip("colour")
    names = {"slog3": "S-Log3", "logc3": "ARRI LogC3", "logc4": "ARRI LogC4", "vlog": "V-Log", "clog3": "Canon Log 3",
             "bmdfilm5": "Blackmagic Film Generation 5", "log3g10": "Log3G10", "applelog": "Apple Log Profile",
             "dlog": "D-Log", "flog2": "F-Log2", "nlog": "N-Log", "davinci_intermediate": "DaVinci Intermediate"}
    x = np.linspace(0, 1, 501)
    for k, n in names.items():
        ref = colour.cctf_decoding(x, function=n)
        assert np.allclose(S.CURVES[k][0](x), ref, rtol=1e-6, atol=1e-9), k
    spaces = {"rec709": "ITU-R BT.709", "sgamut3cine": "S-Gamut3.Cine", "awg4": "ARRI Wide Gamut 4", "dwg": "DaVinci Wide Gamut",
              "bmdwg5": "Blackmagic Wide Gamut", "cinemagamut": "Cinema Gamut", "ap1": "ACEScg", "rec2020": "ITU-R BT.2020"}
    for k, n in spaces.items():
        assert np.allclose(S.rgb_to_xyz(k), colour.RGB_COLOURSPACES[n].matrix_RGB_to_XYZ, atol=1e-6), k


def test_rec709_source_survives_the_round_trip():
    v = np.random.default_rng(3).random((500, 3)) * 0.98
    for working in ("davinci", "acescct"):
        out, oog = S.display_rec709(S.to_working(v, "rec709", "rec709", working), working)
        assert np.abs(out - v).max() < 1e-9 and not oog.any()


def test_cdl_combine_is_exact_and_cube_round_trips(tmp_path):
    a = C.CDL.offset_only([0.02, -0.01, 0.03])
    b = C.CDL.contrast(1.1, 0.336)
    c = C.CDL.offset_only([0.0, 0.01, -0.02])
    img = np.random.default_rng(1).random((64, 3))
    assert np.allclose(C.combine([a, b, c]).apply(img), c.apply(b.apply(a.apply(img))))
    # contrast pivots on grey
    assert np.allclose(b.apply(np.array([[0.336] * 3])), 0.336)
    path = C.write_cube(str(tmp_path / "t.cube"), lambda rgb: rgb * 0.5, 9)
    size, rows = C.read_cube(path)
    assert size == 9 and rows.shape == (729, 3) and np.allclose(rows[1], [0.0625, 0, 0])   # red changes fastest
    args = a.resolve_args(3)
    assert args["NodeIndex"] == "3" and args["Offset"] == "0.020000 -0.010000 0.030000"


@pytest.mark.parametrize("text,want", [
    ("DJI Mavic 3 Cine D-Log D-Gamut", "dji-dlog"), ("Sony FX6 S-Log3 S-Gamut3.Cine", "sony-slog3-cine"),
    ("C0012_SLOG3_CINE.MP4", "sony-slog3-cine"), ("FX3 S-Log3", "sony-slog3"), ("A001C003_220412 Log C3", "arri-logc3"),
    ("ALEXA 35 LogC4", "arri-logc4"), ("Canon C70 Canon Log 3", "canon-clog3"), ("iPhone 15 Pro Apple Log", "apple-log"),
    ("GH5 V-Log L", "panasonic-vlog"), ("Samsung Galaxy S25 Samsung Log", "samsung-log"),
    ("holiday clip", None),
])
def test_camera_detection(text, want):
    cam, _ = detect_camera(R.load(), {"metadata": text})
    assert (cam["id"] if cam else None) == want


def test_your_rules_override_and_go_first(tmp_path, monkeypatch):
    extra = tmp_path / "rules.toml"
    extra.write_text('[balance]\nwb_strength = 0.5\n\n[[camera]]\nid = "house-cam"\nlabel = "House"\ncurve = "slog3"\n'
                     'gamut = "sgamut3"\nhints = ["house"]\n')
    r = R.load(str(extra))
    assert r["balance"]["wb_strength"] == 0.5 and r["balance"]["max_wb_stops"] == 1.0
    assert r["camera"][0]["id"] == "house-cam" and len(r["camera"]) > 5
    assert R.noise_level(r, 5.0, 10) == "medium" and R.noise_level(r, 0.5, 8) == "off"


def _scene(h=90, w=160):
    y = np.linspace(0.04, 0.4, h)[:, None, None] * np.ones((h, w, 3))
    y[20:40, 10:50] = 0.18
    y[50:80, 70:110] = [0.30, 0.12, 0.06]
    y[10:30, 110:150] = [0.05, 0.08, 0.20]
    y[70:88, 10:40] = 1.5
    return y


def _shot(key, stops, cast, rec_in, rules, seed=0):
    lin = S.apply_matrix(S.matrix("rec709", "sgamut3cine"), _scene() * 2 ** stops * np.array(cast))
    cv = np.clip(S.CURVES["slog3"][1](lin) + np.random.default_rng(seed).normal(0, 1 / 1023, lin.shape), 0, 1)
    s = ShotProfile(key=key, name=key, path="x", rec_in=rec_in, rec_out=rec_in + 48)
    s.frames = [cv, cv]
    s.camera = next(c for c in rules["camera"] if c["id"] == "sony-slog3-cine")
    s.bit_depth = 10
    return s


def test_balance_and_match_pull_a_scene_together():
    rules = R.load()
    shots = [_shot("a", -1.2, (1.25, 1.0, 0.8), 0, rules, 1), _shot("b", 0.0, (1, 1, 1), 48, rules, 2),
             _shot("c", 0.8, (0.85, 1.0, 1.2), 96, rules, 3)]
    grades = {s.key: balance(s, rules, "davinci") for s in shots}
    assert grades["a"].exposure_stops > 0.6 and grades["c"].exposure_stops < -0.4
    assert grades["a"].wb_stops[2] > grades["a"].wb_stops[0]           # warm shot gets cooled
    groups = match(shots, grades, rules)
    assert groups == [["a", "b", "c"]]
    cards = []
    for s in shots:
        out = grades[s.key].chain().apply(S.to_working(s.frames[0], "slog3", "sgamut3cine", "davinci"))
        cards.append(S.display_rec709(out, "davinci")[0][30, 30])
    cards = np.array(cards)
    assert np.ptp(cards[:, 1]) < 0.05                                    # the grey card lands at one level
    assert np.max(np.abs(cards - cards.mean(axis=1, keepdims=True))) < 0.025   # and close to neutral
    for s in shots:
        assert check(s, grades[s.key], rules, "studio")["status"] in ("ok", "warn")
    assert set(grades["a"].nodes) == {"BALANCE", "CONTRAST", "MATCH"}


def test_low_key_shot_is_exposed_for_its_subject_not_brightened():
    rules = R.load()
    y = np.full((90, 160, 3), 0.004)                 # moody studio: mostly near-black
    y[10:80, 60:100] = 0.012                         # dark sweater and background
    y[15:30, 70:90] = [0.20, 0.16, 0.13]             # key-lit face at about grey
    y[20:24, 20:24] = 2.0                            # a practical lamp
    lin = S.apply_matrix(S.matrix("rec709", "sgamut3cine"), y)
    s = ShotProfile(key="k", name="k", path="x", rec_in=0, rec_out=48)
    s.frames = [np.clip(S.CURVES["slog3"][1](lin), 0, 1)] * 2
    s.camera = next(c for c in rules["camera"] if c["id"] == "sony-slog3-cine")
    s.bit_depth = 10
    g = balance(s, rules, "davinci")
    assert g.low_key and abs(g.exposure_stops) < 0.4                   # an average-based exposure would push it up 2 stops
    exp = next(c for c in check(s, g, rules, "studio")["checks"] if c["check"] == "Exposure")
    assert exp["level"] == "ok"


def test_qc_flags_a_grade_that_clips():
    rules = R.load()
    s = _shot("a", 0.0, (1, 1, 1), 0, rules)
    g = balance(s, rules, "davinci")
    g.nodes["BALANCE"] = C.CDL.offset_only([4 * S.log_offset_per_stop("davinci")] * 3)   # +4 stops
    rep = check(s, g, rules, "free")
    assert rep["status"] == "fail" and any(c["check"] == "Highlights" and c["level"] == "fail" for c in rep["checks"])


# ---------------------------------------------------------------------------- end to end
def _log_clip(path, stops, cast, desc):
    rgb = S.CURVES["slog3"][1](S.apply_matrix(S.matrix("rec709", "sgamut3cine"), _scene(180, 320) * 2 ** stops * np.array(cast)))
    raw = (np.clip(rgb, 0, 1) * 65535).astype("<u2").tobytes()
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb48le", "-s", "320x180",
                    "-framerate", "24", "-i", "-", "-frames:v", "1", path + ".png"], input=raw, check=True)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-loop", "1", "-framerate", "24", "-i", path + ".png",
                    "-t", "2", "-c:v", "mpeg4", "-q:v", "2", "-metadata", f"comment={desc}", "-metadata", "timecode=01:00:00:00", path],
                   check=True)
    return path


def _studio(tmp_path):
    a = _log_clip(str(tmp_path / "A001.mov"), -0.8, (1.15, 1.0, 0.85), "FX6 S-Log3 S-Gamut3.Cine")
    b = _log_clip(str(tmp_path / "A002.mov"), 0.5, (0.9, 1.0, 1.1), "FX6 S-Log3 S-Gamut3.Cine")
    proj = MockProject("P", fps=24)
    tl = MockTimeline("Grade me", fps=24)
    proj.timelines.append(tl)
    proj.current = tl
    for i, p in enumerate((a, b)):
        mpi = MockMediaPoolItem(p, fps=24, frames=48, start_tc="01:00:00:00")
        proj.pool.root.clips.append(mpi)
        tl.add(mpi, i * 48, 0, 48, audio=False)
    return MockResolve(proj), tl, (a, b)


class _Live:
    demo = False

    def __init__(self, resolve):
        self.live = Live(resolve)

    def timeline(self, params):
        return self.live.read_timeline()


@needs_ffmpeg
def test_studio_puts_cdls_on_labeled_nodes_in_a_new_version(tmp_path, monkeypatch):
    tdir = tmp_path / "templates"
    tdir.mkdir()
    (tdir / "Benchtop AC0.drx").write_text(json.dumps({"labels": NODE_LABELS}))
    monkeypatch.setenv("BENCHTOP_TEMPLATE_DIR", str(tdir))
    resolve, tl, _ = _studio(tmp_path)
    sess = _Live(resolve)
    res = tools.run("color", sess, "analyze", {}, Job("color", "analyze"))
    assert res["graded"] == 2 and res["mode"] == "studio" and res["template"]
    assert all(s["camera"] == "sony-slog3-cine" for s in res["shots"])
    assert all(os.path.exists(s["previews"]["after"]) for s in res["shots"])
    out = tools.run("color", sess, "apply", {}, Job("color", "apply"))
    assert out["applied"] == 2 and out["labeled"] == 2
    item = tl.tracks["video"][1][0]
    assert item.current_version == "Benchtop Auto Color" and "Version 1" in item.versions
    v = item.versions["Benchtop Auto Color"]
    idx = {lab: i for i, lab in enumerate(NODE_LABELS, 1)}
    assert set(v["cdl"]) == {idx["BALANCE"], idx["CONTRAST"], idx["MATCH"]}
    assert set(v["graph"].luts) == {idx["INPUT CST"], idx["OUTPUT CST"]}
    assert os.path.exists(os.path.join(out["wrote"], "report.html"))


@needs_ffmpeg
def test_studio_without_template_uses_one_lut_per_shot(tmp_path):
    resolve, tl, _ = _studio(tmp_path)
    sess = _Live(resolve)
    out = tools.run("color", sess, "apply", {}, Job("color", "apply"))
    assert out["singleNode"] == 2 and out["labeled"] == 0 and out["warnings"]
    item = tl.tracks["video"][1][1]
    lut = item.versions["Benchtop Auto Color"]["graph"].luts[1]
    size, rows = C.read_cube(lut)
    assert size == 65 and rows.min() >= 0 and rows.max() <= 1


@needs_ffmpeg
def test_studio_writes_luts_where_resolve_reads_them(tmp_path, monkeypatch):
    # real Resolve refuses a LUT outside its LUT folders; the mock does the same when this is set
    root = tmp_path / "ResolveLUT"
    root.mkdir()
    monkeypatch.setenv("BENCHTOP_RESOLVE_LUT_DIR", str(root))
    resolve, tl, _ = _studio(tmp_path)
    out = tools.run("color", _Live(resolve), "apply", {}, Job("color", "apply"))
    assert out["applied"] == 2 and out["failed"] == 0
    lut = tl.tracks["video"][1][0].versions["Benchtop Auto Color"]["graph"].luts[1]
    assert lut.startswith(str(root / "Benchtop"))


@needs_ffmpeg
def test_studio_reports_shots_resolve_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCHTOP_RESOLVE_LUT_DIR", str(tmp_path / "elsewhere"))   # a folder that doesn't exist
    from benchtop.resolve_bridge import Live as ResolveLink
    monkeypatch.setattr(ResolveLink, "lut_root", staticmethod(lambda: None))
    resolve, tl, _ = _studio(tmp_path)
    out = tools.run("color", _Live(resolve), "apply", {}, Job("color", "apply"))
    assert out["failed"] == 2 and out["applied"] == 0 and "didn't take the grade" in out["warnings"][0]


@needs_ffmpeg
def test_free_mode_exports_luts_ccc_and_report(tmp_path):
    a = _log_clip(str(tmp_path / "A001.mov"), -0.5, (1.1, 1, 0.9), "S-Log3 S-Gamut3.Cine")
    src = str(tmp_path / "edit.fcpxml")
    write_fcpxml(src, "Edit", [Segment(a, 0, 48, source_tc_start=86400)], 24, start_frame=86400)

    class Free:
        live = None
        demo = False

        def timeline(self, params):
            from benchtop.timeline import read_timeline_file
            return read_timeline_file(params["timelineFile"])

    res = tools.run("color", Free(), "apply", {"timelineFile": src}, Job("color", "apply"))
    out = res["wrote"]
    assert out.endswith("Edit - Auto Color") and res["applied"] == 1
    files = os.listdir(os.path.join(out, "LUTs"))
    assert any(f.startswith("00_Input_slog3") for f in files) and any(f.startswith("V1-0_") for f in files)
    assert C.parse_ccc_ids(os.path.join(out, "AutoColor.ccc"))[0].startswith("V1-0_")
    edl = open(os.path.join(out, "AutoColor_CDL.edl")).read()
    assert "*ASC_SOP" in edl and "01:00:00:00" in edl
    assert os.path.exists(os.path.join(out, "report.html")) and os.path.exists(os.path.join(out, "How to apply.txt"))


# ---------------------------------------------------------------------------- node trees
from benchtop.color import trees as T  # noqa: E402


def test_tree_choice_follows_what_is_in_frame():
    rules = R.load()
    assert T.choose(T.Content(skin=0.12), rules).id == "interview"
    assert T.choose(T.Content(sky=0.3), rules).id == "exterior"
    assert T.choose(T.Content(clipped=0.05), rules).id == "exterior"
    assert T.choose(T.Content(), rules).id == "serial"


def test_skin_node_pulls_toward_the_skin_line():
    # a face that has gone green-yellow: Cb/Cr well off the 123 degree line
    g = balance(_flat_shot(), R.load(), "davinci")
    c = T.Content(skin=0.2, skin_cbcr=[-0.08, 0.02])
    nodes = T.fill(T.TREES["interview"], None, g, c, R.load())
    off = nodes["SKIN"]["cdl"].offset
    # pulling toward the line here needs more red and less green
    assert off[0] > 0 and off[1] < 0
    assert all(abs(x) <= 0.25 * S.log_offset_per_stop("davinci") + 1e-9 for x in off)


def test_every_correction_lands_on_its_own_node():
    g = balance(_flat_shot(), R.load(), "davinci")
    g.exposure_stops, g.wb_stops = 0.5, [0.2, 0.0, -0.2]
    nodes = T.fill(T.TREES["serial"], None, g, T.Content(sat=0.10), R.load())
    per = S.log_offset_per_stop("davinci")
    assert np.allclose(nodes["EXPOSURE"]["cdl"].offset, [0.5 * per] * 3)
    assert np.allclose(nodes["BALANCE"]["cdl"].offset, [0.2 * per, 0, -0.2 * per])
    assert "off" in nodes["SAT"] and "off" in nodes["NR"]
    classic = T.fill(T.CLASSIC, None, g, T.Content(), R.load())
    assert np.allclose(classic["BALANCE"]["cdl"].offset, [0.7 * per, 0.5 * per, 0.3 * per])


def _flat_shot():
    cam = next(c for c in R.load()["camera"] if c["id"] == "sony-slog3-cine")
    f = np.full((60, 80, 3), 0.42)
    return ShotProfile(key="k", name="n", path="", camera=cam, frames=[f], thumb_frame=f)


@needs_ffmpeg
def test_studio_builds_each_shots_tree_node_by_node(tmp_path, monkeypatch):
    from benchtop.tools import autocolor
    tdir = tmp_path / "templates"
    tdir.mkdir()
    for t in T.TREES.values():
        (tdir / t.template).write_text(json.dumps({"labels": t.labels()}))
    monkeypatch.setenv("BENCHTOP_TEMPLATE_DIR", str(tdir))
    monkeypatch.setattr(autocolor, "REVEAL_SECONDS", 0.001)
    resolve, tl, _ = _studio(tmp_path)
    sess = _Live(resolve)
    res = tools.run("color", sess, "analyze", {}, Job("color", "analyze"))
    assert all(s["tree"]["installed"] and s["tree"]["nodes"] for s in res["shots"])
    job = Job("color", "apply")
    seen = []
    orig = job.update
    job.update = lambda p, msg="": (seen.append(msg), orig(p, msg))[1]
    out = tools.run("color", sess, "apply", {}, job)
    assert out["applied"] == 2 and out["labeled"] == 2 and resolve.page == "color"
    item = tl.tracks["video"][1][0]
    tree = T.TREES[next(k for k, t in T.TREES.items() if t.name == out["shots"][0]["tree"])]
    graph = item.versions["Benchtop Auto Color"]["graph"]
    idx = {lab: i for i, lab in enumerate(tree.labels(), 1)}
    cdls = item.versions["Benchtop Auto Color"]["cdl"]
    assert idx["EXPOSURE"] in cdls and idx["BALANCE"] in cdls and idx["CONTRAST"] in cdls
    assert set(graph.luts) == {idx["INPUT CST"], idx["OUTPUT CST"]}
    # every node starts off, then they come on in tree order
    first_on = [e for e in graph.log if e[0] == "enable"]
    assert all(not e[2] for e in first_on[:len(idx)])
    turned_on = [e[1] for e in first_on[len(idx):] if e[2]]
    assert turned_on == sorted(turned_on)
    assert graph.colors[idx["INPUT CST"]] == "Navy" and graph.colors[idx["BALANCE"]] == "Blue"
    assert any("BALANCE" in m for m in seen)
