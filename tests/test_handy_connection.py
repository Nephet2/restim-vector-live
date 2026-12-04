"""Stale keep-alive handling for the Handy cloud connection (offline)."""
from http.client import RemoteDisconnected
from io import BytesIO
import unittest
from unittest.mock import Mock, patch

from vector1a import handy
from vector1a.handy import HandyAPI


def ok():
    result = BytesIO(b'{"result":{"mode":4}}')
    result.status = 200
    return result


def api_with(connection):
    api = HandyAPI("private-device", "private-app-key")
    api._proxy = False
    return api


class ConnectionReuseTests(unittest.TestCase):
    def test_idle_connection_is_reopened_before_the_next_request(self):
        first, second = Mock(), Mock()
        first.getresponse.side_effect = lambda: ok()
        second.getresponse.side_effect = lambda: ok()
        api = api_with(first)
        clock = [100.]
        with patch("vector1a.handy.monotonic", side_effect=lambda: clock[0]), \
             patch("vector1a.handy.HTTPSConnection", side_effect=[first, second]) as factory:
            api.call("mode", {"mode": 4})
            clock[0] += 1
            api.call("mode", {"mode": 4})
            self.assertEqual(factory.call_count, 1)
            clock[0] += handy.IDLE_REUSE_SECONDS + 1
            api.call("mode", {"mode": 4})
        self.assertEqual(factory.call_count, 2)
        first.close.assert_called_once()
        self.assertEqual(second.request.call_count, 1)

    def test_mode_switch_retries_once_on_a_new_connection(self):
        stale, fresh = Mock(), Mock()
        stale.getresponse.side_effect = RemoteDisconnected("closed")
        fresh.getresponse.side_effect = lambda: ok()
        api = api_with(stale)
        with patch("vector1a.handy.HTTPSConnection", side_effect=[stale, fresh]):
            api.call("mode", {"mode": 4})
        self.assertEqual(fresh.request.call_count, 1)
        trace = " ".join(api.trace)
        self.assertIn("RemoteDisconnected", trace)
        self.assertIn("Retrying PUT /mode", trace)

    def test_retry_happens_only_once(self):
        connections = [Mock(), Mock(), Mock()]
        for connection in connections:
            connection.getresponse.side_effect = TimeoutError()
        api = api_with(connections[0])
        with patch("vector1a.handy.HTTPSConnection", side_effect=connections):
            with self.assertRaisesRegex(ValueError, "unavailable"):
                api.call("hsp/setup")
        self.assertEqual(sum(c.request.call_count for c in connections), 2)

    def test_motion_and_stop_are_never_replayed(self):
        for path in ("hsp/play", "hsp/add", "hsp/stop", "hamp/stop", "hamp/velocity"):
            connection = Mock()
            connection.getresponse.side_effect = RemoteDisconnected("closed")
            api = api_with(connection)
            with patch("vector1a.handy.HTTPSConnection", return_value=connection):
                with self.assertRaises(ValueError):
                    api.call(path, {})
            self.assertEqual(connection.request.call_count, 1, path)


if __name__ == "__main__":
    unittest.main()
