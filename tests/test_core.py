from fractions import Fraction

from benchtop.timecode import frames_to_tc, seconds_to_frames, tc_to_frames, to_fps
from benchtop.tools.silence import auto_threshold, cuts_from_silences, keep_ranges, merge


def test_fps_exact():
    assert to_fps(23.976) == Fraction(24000, 1001)
    assert to_fps("29.97") == Fraction(30000, 1001)
    assert to_fps("24000/1001") == Fraction(24000, 1001)
    assert to_fps(25) == 25


def test_timecode_round_trip():
    for fps in (24, 25, Fraction(24000, 1001), Fraction(30000, 1001), 60):
        for f in (0, 1, 23, 86400, 123457):
            assert tc_to_frames(frames_to_tc(f, fps), fps) == f
    assert frames_to_tc(86400, 24) == "01:00:00:00"
    assert seconds_to_frames(1.5, 24) == 36


def test_merge_and_keeps():
    assert merge([(0, 1), (0.5, 2), (3, 4)]) == [(0, 2), (3, 4)]
    cuts = cuts_from_silences([(0.0, 0.5), (3.0, 4.2), (7.9, 8.1)], 8.1, padding=0.1)
    # head and tail silence are cut flush; inner silence keeps 0.1 s of air each side
    assert cuts[0] == (0.0, 0.4)
    assert abs(cuts[1][0] - 3.1) < 1e-9 and abs(cuts[1][1] - 4.1) < 1e-9
    keeps = keep_ranges(8.1, cuts, min_keep=0.2)
    assert keeps[0][0] == 0.4 and abs(keeps[0][1] - 3.1) < 1e-9


def test_short_keeps_dropped():
    keeps = keep_ranges(10, [(1, 2), (2.1, 5)], min_keep=0.3)
    assert all(b - a >= 0.3 for a, b in keeps)
    assert (2, 2.1) not in keeps


def test_auto_threshold_sits_between_floor_and_speech():
    env = [0.001] * 50 + [0.4] * 50
    thr = auto_threshold(env)
    assert -60 < thr < -8
    assert thr > 20 * __import__("math").log10(0.001)


def test_drop_frame_boundaries():
    for fps, base, skip in ((29.97, 30, 2), (59.94, 60, 4)):
        minute = base * 60
        ten = minute * 10 - 9 * skip
        for frame, label in (
            (0, "00:00:00;00"),
            (minute - 1, f"00:00:59;{base - 1}"),
            (minute, f"00:01:00;{skip:02d}"),
            (ten - 1, f"00:09:59;{base - 1}"),
            (ten, "00:10:00;00"),
            (6 * ten, "01:00:00;00"),
            (6 * ten + minute, f"01:01:00;{skip:02d}"),
        ):
            assert tc_to_frames(label, fps) == frame
            assert frames_to_tc(frame, fps, drop_frame=True) == label
            assert tc_to_frames(frames_to_tc(-frame, fps, drop_frame=True), fps) == -frame
        assert frames_to_tc(minute, fps) == "00:01:00:00"
        assert tc_to_frames("00:01:00:00", fps) == minute


def test_invalid_drop_frame_labels():
    from unittest import TestCase

    check = TestCase()
    for fps, label in ((29.97, "00:01:00;01"), (59.94, "00:09:00;03"), (25, "00:00:00;00")):
        with check.assertRaises(ValueError):
            tc_to_frames(label, fps)
    with check.assertRaises(ValueError):
        frames_to_tc(0, 30, drop_frame=True)


def test_resolve_uses_timeline_timecode_mode():
    from unittest.mock import Mock

    from benchtop.resolve_bridge import Live

    bridge = Live(Mock())
    timeline = Mock()
    timeline.GetSetting.return_value = "29.97"
    bridge.timeline_obj = Mock(return_value=timeline)
    clip = Mock()
    clip.GetStart.return_value = 1799
    for start, expected in (("00:00:00;00", "00:01:00;02"), ("00:00:00:00", "00:01:00:00")):
        timeline.SetCurrentTimecode.reset_mock()
        timeline.GetStartTimecode.return_value = start
        bridge.show_on_color_page(clip)
        timeline.SetCurrentTimecode.assert_called_once_with(expected)
