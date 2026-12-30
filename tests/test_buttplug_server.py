"""Unit + live loopback WebSocket tests for Buttplug/Intiface + OSR TCode input server."""
import base64
import json
import os
import socket
import struct
import time

import pytest

from vector1a.buttplug_server import (
    ButtplugWebSocketServer,
    handle_buttplug_messages,
    parse_tcode_l0,
)


def _send_masked_text(sock: socket.socket, text: str) -> None:
    payload = text.encode("utf-8")
    mask = os.urandom(4)
    header = bytearray([0x81])
    n = len(payload)
    if n < 126:
        header.append(0x80 | n)
    else:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", n))
    header.extend(mask)
    masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
    sock.sendall(bytes(header) + masked)


def _recv_server_text(sock: socket.socket) -> str:
    head = sock.recv(2)
    assert len(head) == 2
    length = head[1] & 0x7F
    if length == 126:
        length = struct.unpack("!H", sock.recv(2))[0]
    data = bytearray()
    while len(data) < length:
        data.extend(sock.recv(length - len(data)))
    return data.decode("utf-8")


def test_parse_tcode_l0():
    pos, dur = parse_tcode_l0("L0500I250")
    assert pos == pytest.approx(500 / 999.0, abs=1e-4)
    assert dur == 250
    pos2, dur2 = parse_tcode_l0("L09999I120")
    assert pos2 == pytest.approx(1.0)
    assert dur2 == 120
    assert parse_tcode_l0("R0500") is None


def test_handle_buttplug_v3_sequence():
    received = []
    replies, ver = handle_buttplug_messages(
        [{"RequestServerInfo": {"Id": 1, "ClientName": "FapTap", "MessageVersion": 3}}],
        3,
        lambda p, d: received.append((p, d)),
    )
    assert ver == 3
    assert replies[0]["ServerInfo"]["ServerName"] == "Vector 1A (Intiface Bridge)"

    replies, ver = handle_buttplug_messages(
        [{"StartScanning": {"Id": 2}}], ver, lambda p, d: received.append((p, d))
    )
    assert replies[0] == {"Ok": {"Id": 2}}
    assert replies[1]["DeviceAdded"]["DeviceName"] == "Vector 1A (Linear / TCode)"
    assert "LinearCmd" in replies[1]["DeviceAdded"]["DeviceMessages"]

    replies, ver = handle_buttplug_messages(
        [{"LinearCmd": {"Id": 3, "DeviceIndex": 0, "Vectors": [{"Index": 0, "Duration": 180, "Position": 0.75}]}}],
        ver,
        lambda p, d: received.append((p, d)),
    )
    assert replies == [{"Ok": {"Id": 3}}]
    assert received == [(0.75, 180)]


def test_live_websocket_intiface_and_osr_loopback():
    received = []
    srv = ButtplugWebSocketServer(on_l0=lambda p, d: received.append((p, d)))
    # Pick an ephemeral free TCP port
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()

    srv.start("127.0.0.1", port)
    try:
        cli = socket.create_connection(("127.0.0.1", port), timeout=2.0)
        cli.settimeout(2.0)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        cli.sendall(
            f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode("ascii")
        )
        resp = cli.recv(1024).decode("ascii")
        assert "101 Switching Protocols" in resp

        _send_masked_text(cli, json.dumps([{"RequestServerInfo": {"Id": 1, "ClientName": "FapTap", "MessageVersion": 3}}]))
        info = json.loads(_recv_server_text(cli))
        assert info[0]["ServerInfo"]["MessageVersion"] == 3

        _send_masked_text(cli, json.dumps([{"StartScanning": {"Id": 2}}]))
        scan = json.loads(_recv_server_text(cli))
        assert scan[1]["DeviceAdded"]["DeviceIndex"] == 0

        _send_masked_text(cli, json.dumps([{"LinearCmd": {"Id": 3, "DeviceIndex": 0, "Vectors": [{"Index": 0, "Duration": 220, "Position": 0.42}]}}]))
        ok = json.loads(_recv_server_text(cli))
        assert ok == [{"Ok": {"Id": 3}}]

        # Also send a raw OSR TCode frame on the same WebSocket
        _send_masked_text(cli, "L0999I150\n")
        deadline = time.monotonic() + 1.0
        while len(received) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        cli.close()
        assert received[0] == (0.42, 220)
        assert received[1][0] == pytest.approx(1.0)
        assert received[1][1] == 150
    finally:
        srv.stop()
