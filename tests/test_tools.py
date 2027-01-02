import csv
import glob
import json
import os
import urllib.request

import pytest

from conftest import needs_ffmpeg
from benchtop import media, tools
from benchtop.jobs import Job
from benchtop.mock_resolve import MockMediaPoolItem, MockProject, MockResolve, MockTimeline
from benchtop.resolve_bridge import Live
from benchtop.session import Session
from benchtop.timeline import Segment, read_timeline_file
from benchtop.timeline.fcpxml import write_fcpxml


class FileSession:
    """Free mode: no Resolve, timeline files only."""
    live = None
    demo = False

    def timeline(self, params):
        return read_timeline_file(params["timelineFile"])


class LiveSession:
    demo = False

    def __init__(self, resolve):
        self.live = Live(resolve)

    def timeline(self, params):
        return self.live.read_timeline()


def _studio(path, end_exclusive=True):
    proj = MockProject("P", fps=24, end_exclusive=end_exclusive)
    tl = MockTimeline("Edit", fps=24, end_exclusive=end_exclusive)
    proj.timelines.append(tl)
    proj.current = tl
    mpi = MockMediaPoolItem(path, fps=24, frames=194, start_tc="01:00:00:00")
    proj.pool.root.clips.append(mpi)
    tl.add(mpi, 0, 0, 194)
    return MockResolve(proj), proj


@needs_ffmpeg
def test_silence_free_mode_writes_importable_cut(speech_clip, tmp_path):
    src = str(tmp_path / "edit.fcpxml")
    write_fcpxml(src, "Edit", [Segment(speech_clip, 0, 194, source_tc_start=86400)], 24, start_frame=86400)
    res = tools.run("silence", FileSession(), "apply", {"timelineFile": src, "preset": "natural", "threshold": -40}, Job("s", "a"))
    assert res["kind"] == "file" and os.path.exists(res["wrote"])
    assert 0.9 < res["removed"] < 1.0          # the 1.2 s gap minus 0.12 s breathing room each side; the 0.4 s gap stays
    cut = read_timeline_file(res["wrote"]).video(1)
    assert len(cut) == 2
    assert cut[0].src_in == 0 and cut[1].rec_in == cut[0].duration
    assert cut[0].source_tc_start == 86400


@needs_ffmpeg
@pytest.mark.parametrize("exclusive", [True, False])
def test_silence_studio_builds_timeline(speech_clip, exclusive):
    resolve, proj = _studio(speech_clip, end_exclusive=exclusive)
    res = tools.run("silence", LiveSession(resolve), "apply", {"preset": "tight", "threshold": -40}, Job("s", "a"))
    assert res["kind"] == "timeline" and res["wrote"] == "Edit - Cut"
    new = proj.current
    items = new.GetItemListInTrack("video", 1)
    assert len(items) == 3
    pos = new.GetStartFrame()
    for it in items:  # back to back, no gaps or overlaps, whichever endFrame convention Resolve uses
        assert it.GetStart() == pos
        pos += it.GetDuration()


@needs_ffmpeg
def test_silence_markers_mode(speech_clip):
    resolve, proj = _studio(speech_clip)
    res = tools.run("silence", LiveSession(resolve), "apply", {"output": "markers", "threshold": -40, "preset": "tight"}, Job("s", "a"))
    assert res["kind"] == "markers"
    assert len(proj.current.GetMarkers()) == res["cutCount"] >= 2


@needs_ffmpeg
def test_vfx_pull_free(speech_clip, tmp_path):
    src = str(tmp_path / "edit.fcpxml")
    from benchtop.timeline import Marker
    write_fcpxml(src, "Edit", [Segment(speech_clip, 0, 194, source_tc_start=86400)], 24, start_frame=86400,
                 markers=[Marker(24, "VFX 1", "sky", duration=24), Marker(120, "VFX 2", "screen", duration=12)])
    res = tools.run("vfx", FileSession(), "apply", {"timelineFile": src, "markerColor": "any", "handles": 8,
                                                  "plates": "prores4444", "outputDir": str(tmp_path)}, Job("v", "a"))
    assert res["count"] == 2 and res["plates"] == 2
    folder = res["wrote"]
    rows = list(csv.DictReader(open(glob.glob(os.path.join(folder, "*_pull_list.csv"))[0])))
    assert rows[0]["Shot"] == "SH010" and rows[1]["Shot"] == "SH020"
    assert rows[0]["Source TC In (w/ handles)"] == "01:00:00:16"     # 24 - 8 handles
    assert rows[0]["Frames w/ Handles"] == "40"
    edl = open(glob.glob(os.path.join(folder, "*.edl"))[0]).read()
    assert "01:00:00:16 01:00:02:08" in edl
    plate = media.probe(os.path.join(folder, "plates", "SH010.mov"))
    assert plate["codec"] == "prores" and abs(plate["duration"] - 40 / 24) < 0.1
    assert os.path.exists(os.path.join(folder, "thumbs", "SH010.jpg"))


@needs_ffmpeg
def test_deliverables(speech_clip, tmp_path):
    res = tools.run("deliver", FileSession(), "apply",
                    {"masterFile": speech_clip, "presets": ["vertical", "square", "wav", "poster"], "title": "Promo",
                     "outputDir": str(tmp_path / "out")}, Job("d", "a"))
    names = sorted(m["name"] for m in res["made"])
    assert names == ["Promo_Audio_WAV_v1.wav", "Promo_Poster_JPG_v1.jpg", "Promo_Square_1080x1080_v1.mp4", "Promo_Vertical_1080x1920_v1.mp4"]
    v = media.probe(str(tmp_path / "out" / "Promo_Vertical_1080x1920_v1.mp4"))
    assert (v["width"], v["height"]) == (1080, 1920) and v["has_audio"]


def test_doctor_free(tmp_path):
    moved = tmp_path / "Backup" / "Day2"
    moved.mkdir(parents=True)
    (moved / "A001_C001.mov").write_bytes(b"x")
    src = str(tmp_path / "edit.fcpxml")
    write_fcpxml(src, "Edit", [Segment("/Volumes/GONE/Day2/A001_C001.mov", 0, 24), Segment("/Volumes/GONE/Day2/B.mov", 0, 24)], 24)
    sess = FileSession()
    scan = tools.run("doctor", sess, "scan", {"timelineFile": src, "searchFolders": [str(tmp_path)]}, Job("d", "s"))
    assert scan["offline"] == 2 and scan["counts"] == {"found": 1, "ambiguous": 0, "missing": 1}
    assert scan["drives"] == ["GONE"]
    res = tools.run("doctor", sess, "apply", {"timelineFile": src, "searchFolders": [str(tmp_path)]}, Job("d", "a"))
    assert res["relinked"] == 1
    paths = read_timeline_file(res["wrote"]).media_paths()
    assert str(moved / "A001_C001.mov").replace("\\", "/") in [x.replace("\\", "/") for x in paths]


def test_doctor_prefers_matching_folders(tmp_path):
    for d in ("Day1", "Day2"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "C.mov").write_bytes(b"x")
    from benchtop.tools.doctor import build_index, match
    idx = build_index([str(tmp_path)], 1e12)
    m = match("/Volumes/X/Day2/C.mov", idx, False)
    assert m["status"] == "found" and m["found"].endswith(os.path.join("Day2", "C.mov"))


@needs_ffmpeg
def test_demo_session_and_server():
    from benchtop.server import Hub, serve
    hub = Hub(Session(demo=True))
    httpd = serve(hub)
    port = httpd.server_address[1]
    try:
        def call(path, body=None, token=hub.token):
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/{path}", method="POST" if body is not None else "GET",
                                         data=json.dumps(body).encode() if body is not None else None,
                                         headers={"X-Benchtop-Token": token, "Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(req, timeout=10).read())
        st = call("status")
        assert st["mode"] == "demo" and st["timeline"] == "Interview Assembly v3"
        with pytest.raises(urllib.error.HTTPError) as e:
            call("status", token="wrong")
        assert e.value.code == 403
        page = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
        assert hub.token in page and "__BENCHTOP_TOKEN__" not in page
        job = call("tools/vfx/analyze", {})
        import time
        for _ in range(50):
            j = call(f"jobs/{job['id']}")
            if j["state"] != "running":
                break
            time.sleep(0.1)
        assert j["state"] == "done" and j["result"]["count"] == 3
    finally:
        httpd.shutdown()


@pytest.mark.parametrize("fps,tc,tc0,end", [
    (29.97, "01:00:00;00", 107892, "01:01:00;02"),
    (59.94, "01:00:00;00", 215784, "01:01:00;04"),
    (29.97, "01:00:00:00", 108000, "01:01:00:00"),
])
def test_vfx_pull_source_timecode(fps, tc, tc0, end):
    from benchtop.tools import vfx_pull

    timeline = MockTimeline("Edit", fps=fps, start=0)
    source = MockMediaPoolItem("take.mov", fps=fps, start_tc=tc)
    timeline.add(source, 0, 0, round(fps) * 60)
    project = MockProject(fps=fps)
    project.SetCurrentTimeline(timeline)
    tl = Live(MockResolve(project)).read_timeline()
    params = vfx_pull.settings({"source": "track", "track": 1, "handles": 0})
    row, = vfx_pull.describe(tl, params, vfx_pull.find_shots(tl, params))
    assert row["tc0"] == tc0
    assert row["src_tc_in"] == row["cut_tc_in"] == tc
    assert row["src_tc_out"] == row["cut_tc_out"] == end
    assert row["rec_tc_in"] == "00:00:00:00"


def test_probe_semicolon_at_integer_rate(monkeypatch):
    from subprocess import CompletedProcess

    data = {"streams": [{"codec_type": "video", "r_frame_rate": "30/1",
                         "tags": {"timecode": "01:00:00;00"}}]}
    monkeypatch.setattr(media, "ffprobe", lambda: "ffprobe")
    monkeypatch.setattr(media, "_run", lambda *a, **kw: CompletedProcess([], 0, json.dumps(data)))
    info = media.probe("take.mov")
    assert info["timecode"] == "01:00:00;00"
    assert info["tc_start_frames"] == 108000
