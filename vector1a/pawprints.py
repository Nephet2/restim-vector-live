"""DG Lab Pawprints telemetry (button, acceleration, X/Y/Z angle, external voltage). Read only.

Protocol: official Pawprint V1.1 doc, github.com/dungeonlab-open/dglab-bluetooth-protocol
(paw-prints/README.md). Same GATT service as the Civet. Documented: the 0x50 start command
(must be sent right after connecting) with its trigger-mode byte set to D0 for raw data
(50 | colour | D0 | 01 | 13 x 00, the same shape as the Civet's start), and the D0 notification sent
every 100 ms: D0 | colour | seq | button | accel | X | Y | Z | voltage.

Confirmed by a hardware capture (2026-12-04, pawprints-capture-20261204-095221.csv, 903 readings):
- 10.0 packets/s, no sequence gaps; D0 starts via 0x50 with trigger mode D0 (a bare D0 write gave nothing);
- the "angle" bytes are signed X/Y/Z gravity/acceleration components, about 62 counts per g
  (|xyz| ~62 at rest in any orientation; flat: z 62, x/y ~0), saturating at -128/127 (~2 g) when shaken;
  tilt = atan2 of these, not degrees;
- acceleration is an unsigned motion magnitude, 0 at rest, 0..127: still flat ~0.4 mean, held still ~2,
  slow tilting 4-8, gentle shake ~42, hard shake ~95 (often 127);
- the button byte reads pressed while it is held to pair, so early presses at connect are expected.
Still assumed: the D0 voltage byte scale (reads ~0.63 V with nothing connected), battery scale, and
that a no-trigger 0x50 ends the stream (the Civet uses the same).
"""
import asyncio
import collections
import threading
import time

from .civet import SERVICE, WRITE, NOTIFY

NAMES = ('47L120300', '47L120100')   # V1.1, V1.0
STALE_SECONDS = 1.0                    # ten missed 100 ms packets
HISTORY = 600                          # one minute at 10 Hz
LIGHT = 0x04                           # blue


def start_command(colour=LIGHT):
    if not 1 <= colour <= 6:
        raise ValueError('Pawprints indicator colour must be 0x01-0x06')
    return bytes([0x50, colour, 0x00]) + bytes(14)


def raw_command(colour=LIGHT):
    """0x50 with trigger mode D0: start the 100 ms raw-data stream (same shape as Civet's start)."""
    start_command(colour)
    return bytes([0x50, colour, 0xD0, 0x01]) + bytes(13)


def is_pawprints(name):
    return (name or '') in NAMES


def seen_summary(found):
    """Diagnostic text for a failed scan: DG-Lab-style names seen (47L…), else a device count.
    found: (device, advertisement) pairs as from BleakScanner.discover(return_adv=True)."""
    found = list(found)
    names, unnamed, service = set(), 0, 0
    for device, ad in found:
        name = ad.local_name or device.name
        uuids = [u.lower() for u in (getattr(ad, 'service_uuids', None) or [])]
        if SERVICE in uuids:
            service += 1
        if not name:
            unnamed += 1
        elif name.upper().startswith('47L'):
            names.add(name)
    text = f'Bluetooth saw {len(found)} device(s), {unnamed} without a name'
    if service:
        text += f', {service} advertising the DG-Lab sensor service'
    return text + ('; DG-Lab names: ' + ', '.join(sorted(names)) if names else '; no DG-Lab (47L…) names') + '.'


def _signed(b):
    return b - 256 if b > 127 else b


def d0_voltage(b):
    return round(b / 8) * 0.07 if b <= 232 else 2.1


def decode_d0(packet):
    if len(packet) < 9 or packet[0] != 0xD0:
        raise ValueError('Expected a Pawprints D0 packet of at least 9 bytes')
    return {'colour': packet[1], 'seq': packet[2], 'button': packet[3] != 0, 'accel': packet[4],
            'x': _signed(packet[5]), 'y': _signed(packet[6]), 'z': _signed(packet[7]),
            'x_raw': packet[5], 'y_raw': packet[6], 'z_raw': packet[7],
            'voltage_raw': packet[8], 'voltage': d0_voltage(packet[8])}


def decode_status(packet):
    if len(packet) < 4 or packet[0] != 0x51:
        return None
    return {'colour': packet[1], 'device_type': packet[2], 'battery': packet[3]}


class Pawprints:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None
        self.status = 'Disconnected'
        self.connected = False
        self._clear()

    def _clear(self):
        self.reading = None
        self.last_reading = None
        self.history = collections.deque(maxlen=HISTORY)
        self.count = self.bad_packets = self.other_packets = self.dropped = self.presses = 0
        self.battery = self.device_type = self.name = None

    def snapshot(self):
        with self.lock:
            age = None if self.last_reading is None else max(0, self.clock() - self.last_reading)
            snap = {'status': self.status, 'connected': self.connected, 'age_seconds': age,
                    'fresh': self.connected and age is not None and age <= STALE_SECONDS,
                    'readings': self.count, 'bad_packets': self.bad_packets,
                    'other_packets': self.other_packets, 'dropped': self.dropped,
                    'presses': self.presses, 'battery': self.battery, 'device_type': self.device_type,
                    'name': self.name, 'busy': self.thread is not None and self.thread.is_alive()}
            for key in ('button', 'accel', 'x', 'y', 'z', 'voltage'):
                snap[key] = None if self.reading is None else self.reading[key]
            return snap

    def recent(self):
        """(time, reading) pairs, oldest first, up to HISTORY."""
        with self.lock:
            return list(self.history)

    def receive(self, sender, packet):
        packet = bytes(packet)
        if packet[:1] == b'\x51':
            status = decode_status(packet)
            with self.lock:
                if status is None:
                    self.bad_packets += 1
                else:
                    self.battery, self.device_type = status['battery'], status['device_type']
            return
        if packet[:1] != b'\xd0':
            with self.lock:
                self.other_packets += 1   # trigger events (5A/5B/5C) etc.; not used
            return
        try:
            reading = decode_d0(packet)
        except ValueError:
            with self.lock:
                self.bad_packets += 1
            return
        with self.lock:
            previous = self.reading
            if previous is not None:
                self.dropped += max(0, ((reading['seq'] - previous['seq']) & 0xff) - 1)
                if reading['button'] and not previous['button']:
                    self.presses += 1
            elif reading['button']:
                self.presses += 1
            self.reading = reading
            self.last_reading = self.clock()
            self.history.append((self.last_reading, reading))
            self.count += 1

    def connect(self):
        if self.thread is not None and self.thread.is_alive():
            return
        self.stop_event.clear()
        with self.lock:
            self.connected = False
            self._clear()
            self.status = 'Searching for Pawprints…'
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()

    def disconnect(self):
        with self.lock:
            self.connected = False
            self.status = 'Disconnecting…'
        self.stop_event.set()

    def _worker(self):
        try:
            asyncio.run(self._run())
        except Exception as exc:
            with self.lock:
                self.status = 'Connection failed: ' + str(exc)
        finally:
            with self.lock:
                self.connected = False
                if self.stop_event.is_set():
                    self.status = 'Disconnected'

    async def _run(self):
        try:
            from bleak import BleakScanner, BleakClient
        except ModuleNotFoundError as exc:
            raise RuntimeError("Pawprints Bluetooth support is missing for this Python. Use Windows source release with Python 3.13 x64 and its bundled dependencies.") from exc
        found = await BleakScanner.discover(timeout=6, return_adv=True)
        if self.stop_event.is_set():
            return
        matches = [(device, ad.local_name or device.name) for device, ad in found.values()
                   if is_pawprints(ad.local_name or device.name)]
        if len(matches) != 1:
            if matches:
                raise RuntimeError('Multiple Pawprints found. Switch off the others and retry.')
            raise RuntimeError('No Pawprints found. Hold its button until the lights alternate white and blue, then retry. '
                               + seen_summary(found.values()))
        device, name = matches[0]
        with self.lock:
            self.name = name
            self.status = 'Connecting to Pawprints…'

        def lost(client):
            with self.lock:
                self.connected = False
                self.status = 'Pawprints disconnected. Make it discoverable and reconnect.'
        async with BleakClient(device, timeout=15, disconnected_callback=lost) as client:
            if self.stop_event.is_set():
                return
            service = client.services.get_service(SERVICE)
            write = service.get_characteristic(WRITE) if service else None
            notify = service.get_characteristic(NOTIFY) if service else None
            if write is None or notify is None:
                raise RuntimeError('The device does not expose the expected Pawprints service.')
            response = 'write' in write.properties
            await client.start_notify(notify, self.receive)
            try:
                # The doc requires 0x50 straight after connecting, or the Pawprints may disconnect.
                await client.write_gatt_char(write, raw_command(), response=response)
                with self.lock:
                    if not self.stop_event.is_set():
                        self.connected = True
                        self.status = 'Connected · waiting for data'
                while not self.stop_event.is_set() and client.is_connected:
                    with self.lock:
                        if self.reading is not None:
                            self.status = 'Connected'
                    await asyncio.sleep(.1)
            finally:
                if client.is_connected:
                    try:
                        await asyncio.wait_for(client.write_gatt_char(write, start_command(), response=response), timeout=2)
                    except Exception:
                        pass
