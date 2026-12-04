"""MFP live L0 + look-ahead as the Handy Follow source (offline)."""
from math import pi, sin
import unittest

from vector1a.handy_control import HandyControl
from pathlib import Path
from tempfile import TemporaryDirectory

from vector1a.handy_live import LABEL, VIDEO_CLOCK, LiveLookahead, load_follow_source, save_follow_source
from tests.test_handy import output_fixture


def wave(t):
    return .5 + .45 * sin(2 * pi * .6 * t)


class LiveLookaheadTests(unittest.TestCase):
    def test_interpolates_and_reports_reversals(self):
        live = LiveLookahead()
        for i, value in enumerate((0., .5, 1., .5, 0., .5)):
            live.receive(value, 0, 10 + i * .1)
        self.assertAlmostEqual(live.value_at(10.05), .25)
        self.assertEqual(live.value_at(5), 0.)
        self.assertEqual(live.value_at(99), .5)
        self.assertEqual([round(t, 2) for t in live.reversals(10, 11)], [10.2, 10.4])

    def test_interval_targets_and_superseded_commands(self):
        live = LiveLookahead()
        live.receive(.2, 0, 10.)
        live.receive(.8, 500, 10.)   # reach .8 at 10.5
        self.assertAlmostEqual(live.value_at(10.25), .5)
        live.receive(.4, 100, 10.2)  # newer command replaces the later target
        self.assertAlmostEqual(live.value_at(10.3), .4)

    def test_pause_gap_is_not_interpolated_and_stale_frame_is_none(self):
        live = LiveLookahead()
        live.receive(0., 0, 10.)
        self.assertIsNotNone(live.frame(10.5, 3.))
        self.assertIsNone(live.frame(12., 3.))
        live.receive(1., 0, 20.)
        self.assertEqual(live.value_at(15.), 1.)
        self.assertIsNone(LiveLookahead().frame(1., 3.))


class LiveFollowTests(unittest.TestCase):
    def run_session(self, lookahead=3., rtt_ms=930, seconds=12.):
        with output_fixture() as output:
            output.api.rtt_ms = rtt_ms
            now = [100.]
            live = LiveLookahead(clock=lambda: now[0])
            control = HandyControl(output, lambda: live.frame(now[0], lookahead), clock=lambda: now[0])
            control.select("follow")
            control.configure(low=0, high=100, gradient=False)
            history = []
            started = False
            epochs = []
            steps = round(seconds / .02)
            for i in range(-250, steps):  # MFP has been playing for 5 s already
                now[0] = 100 + i * .02
                live.receive(wave(now[0]), 0, now[0])  # MFP at 50 Hz, already 3 s early
                if i >= 0 and i % 5 == 0:
                    if not started and now[0] >= 100.5:
                        control.start()
                        started = True
                    control.tick()
                    epochs.append(output.stream_epoch)
            calls = list(output.api.calls)
            return output, control, calls

    def test_handy_points_match_mfp_position_one_lookahead_earlier(self):
        output, control, calls = self.run_session()
        self.assertEqual(output.error, "")
        self.assertIn("MFP live L0", control.detail)
        plays = [b for p, b in calls if p == "hsp/play"]
        self.assertEqual(len(plays), 1)
        epoch = output.stream_epoch
        points = list(plays[0]["add"]["points"])
        points += [pt for p, b in calls if p == "hsp/add" for pt in b["points"]]
        self.assertGreater(points[-1]["t"], 8000)
        errors = [abs(pt["x"] / 100 - wave(epoch + pt["t"] / 1000 - 3.)) for pt in points]
        self.assertLess(max(errors), .03)

    def test_short_lookahead_is_limited_to_known_motion(self):
        output, control, calls = self.run_session(lookahead=1.2, rtt_ms=300)
        epoch = output.stream_epoch
        points = [pt for p, b in calls if p in ("hsp/add", "hsp/play")
                  for pt in (b.get("add", b)["points"])]
        errors = [abs(pt["x"] / 100 - wave(epoch + pt["t"] / 1000 - 1.2)) for pt in points]
        self.assertLess(max(errors), .03)

    def test_stroke_range_applies_to_live_source(self):
        with output_fixture() as output:
            now = [100.]
            live = LiveLookahead(clock=lambda: now[0])
            control = HandyControl(output, lambda: live.frame(now[0], 3.), clock=lambda: now[0])
            control.select("follow")
            control.configure(low=20, high=60, gradient=False)
            control.start(preview=True)
            for i in range(200):
                now[0] = 100 + i * .02
                live.receive(1., 0, now[0])
                control.tick()
            self.assertAlmostEqual(control.target, .6)


class FollowSourceSettingTests(unittest.TestCase):
    def test_round_trip_and_safe_default(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "handy-follow.json"
            self.assertEqual(load_follow_source(path), VIDEO_CLOCK)
            save_follow_source(LABEL, path)
            self.assertEqual(load_follow_source(path), LABEL)
            path.write_text('{"source": "something else"}', encoding="utf-8")
            self.assertEqual(load_follow_source(path), VIDEO_CLOCK)


if __name__ == "__main__":
    unittest.main()
