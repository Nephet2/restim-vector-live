"""Pawprints movement levels (offline). Replays the 2026-12-04 hardware capture; no Bluetooth."""
import collections
import csv
import json
import tempfile
import unittest
from pathlib import Path

from vector1a.pawprints import decode_d0
from vector1a.pawprints_motion import (MotionTracker, PawprintsControl, LEVELS, DWELL, CAPTURE_THRESHOLDS,
                                       DEFAULT_THRESHOLDS, level_of, validate_thresholds)

TMP = Path(tempfile.mkdtemp())
FIXTURE = Path(__file__).with_name('fixtures') / 'pawprints-capture-20261204.csv'


def capture():
    rows = list(csv.DictReader(open(FIXTURE)))
    return [(float(r['time']), r['phase'], {'accel': int(r['accel']), 'x': int(r['x']), 'y': int(r['y']),
                                             'z': int(r['z']), 'button': r['button'] == '1'}) for r in rows]


def sample(accel=0, x=0, y=0, z=62, button=False):
    return {'accel': accel, 'x': x, 'y': y, 'z': z, 'button': button}


def run(tracker, samples, start=0.0, step=0.1):
    t = start
    history = []
    for s in samples:
        history.append((t, s))
        tracker.update(history[-600:])
        t += step
    return t


class CaptureReplayTests(unittest.TestCase):
    def setUp(self):
        self.rows = capture()
        self.tracker = MotionTracker(CAPTURE_THRESHOLDS)
        self.by_phase = collections.defaultdict(collections.Counter)
        history = []
        start = self.rows[0][0]
        for t, phase, s in self.rows:
            history.append((t, s))
            self.tracker.update(history[-600:])
            if t - start > 3:                       # skip the pairing jiggle at connect
                self.by_phase[phase][self.tracker.state] += 1

    def majority(self, phase):
        return self.by_phase[phase].most_common(1)[0][0]

    def test_still_phases_read_still(self):
        self.assertEqual(self.majority('still_flat'), 'still')
        self.assertEqual(self.majority('still_held'), 'still')
        flat = self.by_phase['still_flat']
        self.assertGreaterEqual(flat['still'] / sum(flat.values()), .9)

    def test_slow_tilts_and_turns_are_not_still(self):
        for phase in ('tilt_y', 'turn_z'):
            counts = self.by_phase[phase]
            self.assertLess(counts['still'] / sum(counts.values()), .2, phase)

    def test_shaking_reads_vigorous(self):
        self.assertEqual(self.majority('shake_hard'), 'vigorous')
        gentle = self.by_phase['shake_gentle']
        # 10 s phases: the 1 s dwell plus his start-up time after each prompt cost about 2 s per phase.
        self.assertGreater((gentle['moving'] + gentle['vigorous']) / sum(gentle.values()), .6)


class TrackerTests(unittest.TestCase):
    def test_levels_order(self):
        self.assertEqual(LEVELS, ('still', 'shifting', 'moving', 'vigorous'))

    def test_starts_unknown_then_still(self):
        tr = MotionTracker(CAPTURE_THRESHOLDS)
        self.assertIsNone(tr.state)
        run(tr, [sample()] * 15)
        self.assertEqual(tr.state, 'still')

    def test_brief_jolt_is_at_most_shifting_and_settles(self):
        tr = MotionTracker(CAPTURE_THRESHOLDS)
        t = run(tr, [sample()] * 30)
        seen = set()
        for i, s in enumerate([sample(accel=127)] * 3 + [sample()] * 40):
            run(tr, [s], start=t + i * .1)
            seen.add(tr.state)
        self.assertNotIn('moving', seen)
        self.assertNotIn('vigorous', seen)
        self.assertEqual(tr.state, 'still')

    def test_sustained_movement_changes_after_dwell(self):
        tr = MotionTracker(CAPTURE_THRESHOLDS)
        t = run(tr, [sample()] * 30)
        changed_at = None
        for i in range(40):
            run(tr, [sample(accel=100)], start=t + i * .1)
            if tr.state == 'vigorous' and changed_at is None:
                changed_at = i * .1
        self.assertIsNotNone(changed_at)
        self.assertGreaterEqual(changed_at, DWELL - 1e-9)

    def test_orientation_change_counts_as_movement(self):
        tr = MotionTracker(CAPTURE_THRESHOLDS)
        t = run(tr, [sample()] * 30)
        tilt = [sample(x=int(62 * (i % 10) / 10), z=62 - int(62 * (i % 10) / 10)) for i in range(40)]
        run(tr, tilt, start=t)
        self.assertNotEqual(tr.state, 'still')

    def test_state_and_still_seconds(self):
        tr = MotionTracker(CAPTURE_THRESHOLDS)
        run(tr, [sample()] * 50)
        snap = tr.snapshot()
        self.assertEqual(snap['state'], 'still')
        self.assertGreater(snap['state_seconds'], 3)
        self.assertEqual(snap['still_seconds'], snap['state_seconds'])
        self.assertIsNotNone(snap['score'])

    def test_gap_in_samples_restarts_window(self):
        tr = MotionTracker(CAPTURE_THRESHOLDS)
        t = run(tr, [sample(accel=100)] * 30)
        self.assertEqual(tr.state, 'vigorous')
        run(tr, [sample()] * 15, start=t + 10)     # reconnected after 10 s
        self.assertEqual(tr.state, 'still')

    def test_reprocessing_same_history_is_idempotent(self):
        tr = MotionTracker(CAPTURE_THRESHOLDS)
        history = [(i * .1, sample()) for i in range(20)]
        tr.update(history)
        n = tr.samples_seen
        tr.update(history)
        self.assertEqual(tr.samples_seen, n)


class FakeSensor:
    def __init__(self):
        self.fresh, self.history, self.connects, self.thread = True, [], 0, None

    def snapshot(self):
        return {'fresh': self.fresh, 'connected': self.fresh, 'status': 'Connected', 'battery': 70,
                'button': False, 'presses': 0, 'readings': len(self.history)}

    def recent(self):
        return list(self.history)

    def connect(self): self.connects += 1
    def disconnect(self): self.fresh = False


class ControlTests(unittest.TestCase):
    def test_snapshot_carries_motion_when_fresh(self):
        sensor = FakeSensor()
        sensor.history = [(i * .1, decode_d0(bytes([0xD0, 4, i & 255, 0, 0, 0, 0, 62, 0]))) for i in range(30)]
        snap = PawprintsControl(sensor, path=TMP / "pawprints-motion.json").snapshot()
        self.assertTrue(snap['fresh'])
        self.assertEqual(snap['motion']['state'], 'still')
        self.assertEqual(snap['sensor']['battery'], 70)

    def test_stale_sensor_has_no_motion(self):
        sensor = FakeSensor()
        sensor.history = [(i * .1, decode_d0(bytes([0xD0, 4, i, 0, 0, 0, 0, 62, 0]))) for i in range(30)]
        sensor.fresh = False
        snap = PawprintsControl(sensor, path=TMP / "pawprints-motion.json").snapshot()
        self.assertFalse(snap['fresh'])
        self.assertIsNone(snap['motion'])

    def test_snapshot_is_json_safe(self):
        import json
        sensor = FakeSensor()
        sensor.history = [(i * .1, decode_d0(bytes([0xD0, 4, i, 1, 9, 3, 2, 62, 0]))) for i in range(30)]
        json.dumps(PawprintsControl(sensor, path=TMP / "pawprints-motion.json").snapshot())


class ThresholdTests(unittest.TestCase):
    """User settable levels (2026-12-04): his chosen scale for where he wears it is still < 2, shifting < 6,
    moving < 10, vigorous above."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.path = self.dir / 'pawprints-motion.json'

    def test_defaults_are_his_scale(self):
        self.assertEqual(DEFAULT_THRESHOLDS, (2.0, 6.0, 10.0))
        self.assertEqual([level_of(v) for v in (1, 3, 7, 12)], list(LEVELS))
        self.assertEqual(level_of(5, CAPTURE_THRESHOLDS), 'still')

    def test_validate(self):
        self.assertEqual(validate_thresholds(['1.5', 4, 9]), (1.5, 4.0, 9.0))
        for bad in ((2, 2, 10), (6, 2, 10), (0, 2, 3), (1, 2), (1, 2, 'x'), (1, 2, float('nan')), (1, 2, 500)):
            with self.assertRaises(ValueError, msg=bad):
                validate_thresholds(bad)

    def test_control_uses_saves_and_loads(self):
        sensor = FakeSensor()
        control = PawprintsControl(sensor, path=self.path)
        self.assertEqual(control.thresholds, DEFAULT_THRESHOLDS)
        control.set_thresholds((1, 3, 5))
        self.assertEqual(json.loads(self.path.read_text())['thresholds'], [1.0, 3.0, 5.0])
        again = PawprintsControl(sensor, path=self.path)
        self.assertEqual(again.thresholds, (1.0, 3.0, 5.0))
        self.assertEqual(again.tracker.thresholds, (1.0, 3.0, 5.0))

    def test_bad_value_is_refused_and_nothing_changes(self):
        control = PawprintsControl(FakeSensor(), path=self.path)
        with self.assertRaises(ValueError):
            control.set_thresholds((5, 3, 1))
        self.assertEqual(control.thresholds, DEFAULT_THRESHOLDS)
        self.assertFalse(self.path.exists())

    def test_bad_file_falls_back_to_defaults(self):
        self.path.write_text('{"thresholds": [9, 1, 3]}')
        self.assertEqual(PawprintsControl(FakeSensor(), path=self.path).thresholds, DEFAULT_THRESHOLDS)
        self.path.write_text('not json')
        self.assertEqual(PawprintsControl(FakeSensor(), path=self.path).thresholds, DEFAULT_THRESHOLDS)

    def test_new_thresholds_change_the_level(self):
        sensor = FakeSensor()
        sensor.history = [(i * .1, decode_d0(bytes([0xD0, 4, i, 0, 4, 0, 0, 62, 0]))) for i in range(30)]
        control = PawprintsControl(sensor, path=self.path)       # accel 4: shifting on his scale
        self.assertEqual(control.snapshot()['motion']['state'], 'shifting')
        control.set_thresholds(CAPTURE_THRESHOLDS)
        sensor.history += [(3 + i * .1, decode_d0(bytes([0xD0, 4, 30 + i, 0, 4, 0, 0, 62, 0]))) for i in range(20)]
        self.assertEqual(control.snapshot()['motion']['state'], 'still')
        self.assertEqual(control.snapshot()['thresholds'], list(CAPTURE_THRESHOLDS))


if __name__ == '__main__':
    unittest.main()
