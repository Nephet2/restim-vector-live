"""DG-Lab Pawprints reader (offline; no Bluetooth). Byte layouts from the official
V1.1 protocol: github.com/dungeonlab-open/dglab-bluetooth-protocol, paw-prints/README.md."""
import asyncio
import unittest
from unittest.mock import patch

from vector1a import pawprints
from vector1a.pawprints import Pawprints, decode_d0, decode_status, d0_voltage


def d0(seq=7, button=0, accel=12, x=0, y=0, z=0, volt=0, colour=4, pad=0):
    return bytes([0xD0, colour, seq, button, accel, x & 0xff, y & 0xff, z & 0xff, volt]) + bytes(pad)


class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t


class DecodeTests(unittest.TestCase):
    def test_commands_match_documented_layout(self):
        self.assertEqual(len(pawprints.start_command(4)), 17)
        self.assertEqual(pawprints.start_command(4)[:3], bytes([0x50, 0x04, 0x00]))
        self.assertEqual(pawprints.start_command(4)[3:], bytes(14))
        # D0 raw data is a trigger mode inside the 0x50 command (as Civet's 50 01 D0 start):
        # 50 | colour | D0 | 01 | 13 x 00. A bare 15-byte D0 write produced no data on hardware.
        self.assertEqual(pawprints.raw_command(4), bytes([0x50, 0x04, 0xD0, 0x01]) + bytes(13))
        self.assertEqual(len(pawprints.raw_command(4)), 17)
        from vector1a.civet import START as CIVET_START
        self.assertEqual(pawprints.raw_command(1)[:3], CIVET_START[:3])
        with self.assertRaises(ValueError):
            pawprints.start_command(7)    # indicator colour range is 0x01-0x06

    def test_d0_fields(self):
        r = decode_d0(d0(seq=9, button=1, accel=200, x=-20, y=45, z=-128, volt=0))
        self.assertEqual(r['seq'], 9)
        self.assertTrue(r['button'])
        self.assertEqual(r['accel'], 200)
        self.assertEqual((r['x'], r['y'], r['z']), (-20, 45, -128))
        self.assertEqual((r['x_raw'], r['y_raw'], r['z_raw']), (236, 45, 128))

    def test_any_nonzero_button_byte_is_pressed(self):
        self.assertTrue(decode_d0(d0(button=0x7f))['button'])
        self.assertFalse(decode_d0(d0(button=0))['button'])

    def test_padded_packet_accepted(self):
        self.assertEqual(decode_d0(d0(accel=5, pad=8))['accel'], 5)

    def test_rejects_wrong_header_or_short(self):
        with self.assertRaises(ValueError): decode_d0(bytes([0x51, 4, 3, 80]))
        with self.assertRaises(ValueError): decode_d0(d0()[:8])

    def test_voltage_mapping(self):
        self.assertEqual(d0_voltage(0), 0.0)
        self.assertAlmostEqual(d0_voltage(120), 1.05)   # round(15)*0.07
        self.assertAlmostEqual(d0_voltage(232), 2.03)
        self.assertEqual(d0_voltage(233), 2.1)
        self.assertEqual(d0_voltage(255), 2.1)

    def test_status_packet(self):
        self.assertEqual(decode_status(bytes([0x51, 4, 3, 80])), {'colour': 4, 'device_type': 3, 'battery': 80})
        self.assertIsNone(decode_status(d0()))


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.p = Pawprints(clock=self.clock)
        self.p.connected = True

    def test_snapshot_fresh_and_values(self):
        self.p.receive(None, d0(seq=1, accel=30, x=10))
        s = self.p.snapshot()
        self.assertTrue(s['fresh'])
        self.assertEqual(s['accel'], 30)
        self.assertEqual(s['x'], 10)
        self.assertEqual(s['readings'], 1)

    def test_stale_after_timeout(self):
        self.p.receive(None, d0(seq=1))
        self.clock.t += pawprints.STALE_SECONDS + 0.01
        self.assertFalse(self.p.snapshot()['fresh'])

    def test_not_fresh_when_disconnected(self):
        self.p.receive(None, d0(seq=1))
        self.p.connected = False
        self.assertFalse(self.p.snapshot()['fresh'])

    def test_sequence_gaps_counted_with_wrap(self):
        for seq in (254, 255, 0, 3):   # 255->0 is a wrap, 0->3 drops two
            self.p.receive(None, d0(seq=seq))
        self.assertEqual(self.p.snapshot()['dropped'], 2)

    def test_status_packet_sets_battery_not_reading(self):
        self.p.receive(None, bytes([0x51, 4, 3, 64]))
        s = self.p.snapshot()
        self.assertEqual(s['battery'], 64)
        self.assertEqual(s['device_type'], 3)
        self.assertEqual(s['readings'], 0)
        self.assertEqual(s['bad_packets'], 0)

    def test_unknown_packets_counted_as_other(self):
        self.p.receive(None, bytes([0x5A, 4, 1, 2]))
        self.p.receive(None, bytes([0xD0, 1]))
        s = self.p.snapshot()
        self.assertEqual(s['other_packets'], 1)
        self.assertEqual(s['bad_packets'], 1)

    def test_recent_window_bounded(self):
        for i in range(pawprints.HISTORY + 20):
            self.p.receive(None, d0(seq=i & 0xff, accel=i & 0xff))
        recent = self.p.recent()
        self.assertEqual(len(recent), pawprints.HISTORY)
        self.assertEqual(recent[-1][1]['accel'], (pawprints.HISTORY + 19) & 0xff)

    def test_button_press_counted_on_edges(self):
        for b in (0, 1, 1, 0, 1):
            self.p.receive(None, d0(button=b))
        self.assertEqual(self.p.snapshot()['presses'], 2)


class NameTests(unittest.TestCase):
    def test_both_firmware_names_match(self):
        self.assertTrue(pawprints.is_pawprints('47L120300'))
        self.assertTrue(pawprints.is_pawprints('47L120100'))
        self.assertFalse(pawprints.is_pawprints('47L124000'))   # Civet
        self.assertFalse(pawprints.is_pawprints(''))

    def test_failed_scan_lists_dg_lab_names(self):
        from types import SimpleNamespace as NS
        found = [(NS(name=None), NS(local_name='47L124000', service_uuids=[])),
                 (NS(name='Phone'), NS(local_name=None, service_uuids=[])),
                 (NS(name=None), NS(local_name=None, service_uuids=[pawprints.SERVICE.upper()]))]
        text = pawprints.seen_summary(iter(found))
        self.assertIn('3 device(s), 1 without a name', text)
        self.assertIn('1 advertising the DG-Lab sensor service', text)
        self.assertIn('DG-Lab names: 47L124000', text)
        self.assertIn('no DG-Lab', pawprints.seen_summary([]))

    def test_missing_bleak_explains(self):
        original = __import__
        def imp(name, *a, **k):
            if name == 'bleak': raise ModuleNotFoundError('No module named bleak')
            return original(name, *a, **k)
        with patch('builtins.__import__', side_effect=imp):
            with self.assertRaisesRegex(RuntimeError, 'Python 3.13 x64'):
                asyncio.run(Pawprints()._run())


class ProbeTests(unittest.TestCase):
    """tools/pawprints_probe.py helpers (no Bluetooth, no input())."""
    def test_collect_new_only_returns_newer_readings(self):
        from tools.pawprints_probe import collect_new
        history = [(1.0, decode_d0(d0(seq=1, accel=3))), (1.1, decode_d0(d0(seq=2, accel=4)))]
        rows, last = collect_new(history, None, 'still')
        self.assertEqual([r['accel'] for r in rows], [3, 4])
        self.assertEqual(last, 1.1)
        history.append((1.2, decode_d0(d0(seq=3, accel=5, button=1))))
        rows, last = collect_new(history, last, 'button')
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['phase'], rows[0]['button'], rows[0]['accel']), ('button', 1, 5))

    def test_summarize_per_phase(self):
        from tools.pawprints_probe import collect_new, summarize
        rows, _ = collect_new([(i / 10, decode_d0(d0(accel=a, x=-a))) for i, a in enumerate((10, 20, 30))], None, 'p')
        st = summarize(rows)['p']
        self.assertEqual(st['samples'], 3)
        self.assertEqual(st['accel'][:3], (10.0, 20.0, 30.0))
        self.assertEqual(st['x'][0], -30.0)


if __name__ == '__main__':
    unittest.main()
