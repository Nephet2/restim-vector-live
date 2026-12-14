"""v107: MultiFunPlayer lookahead axis (A1 linked to L0, offset about -60 s) turned into a lookahead."""
import math

from vector1a.mfp_lookahead import MfpLookahead


def script(t):
    """Strokes, with a 20 s rest from 200 s to 220 s, varying speed so offsets are unambiguous."""
    if 200.0 <= t < 220.0:
        return 0.5
    speed = 0.6 + 0.4 * math.sin(t / 7.0)
    return 0.5 + 0.45 * math.sin(t * speed * 2.0) * (0.6 + 0.4 * math.sin(t / 3.1))


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def play(la, clock, start, seconds, offset=60.0, rate=20.0, axis="A1", script_at=None):
    """Feed MFP packets for *seconds* of media starting at media time *start*; returns the end."""
    t = start
    step = 1.0 / rate
    while t < start + seconds:
        la.observe("L0", script(t), clock.now)
        la.observe(axis, script(t + offset), clock.now)
        clock.now += step
        t += step
        la.tick(clock.now)
    return t


def test_finds_and_follows_the_offset():
    clock = Clock()
    la = MfpLookahead(clock=clock)
    end = play(la, clock, 0.0, 60.0)
    assert not la.verified()                      # needs offset + window seconds of history
    end = play(la, clock, end, 50.0)
    assert la.verified(), la.status()
    assert abs(la.status()["offset_seconds"] - 60.0) <= 0.2
    assert "verified, 60" in la.status()["text"]


def test_sees_the_rest_coming_and_the_end_of_it():
    clock = Clock()
    la = MfpLookahead(clock=clock)
    play(la, clock, 0.0, 195.0)                    # media now 195 s: rest at 200-220
    assert la.verified()
    wait = la.seconds_until_active(10.0)
    assert wait == 0.0                             # still moving now
    snap = la.snapshot()
    assert snap["synced"] and snap["source"] == "mfp_lookahead_axis" and snap["lookahead_seconds"] >= 59.8
    play(la, clock, 195.0, 7.0)                    # media 202 s: in the rest, 18 s of it left
    assert la.seconds_until_active(10.0) is None   # nothing within 10 s
    play(la, clock, 202.0, 10.0)                   # media 212 s: moves again at 220
    wait = la.seconds_until_active(10.0)
    assert wait is not None and 6.5 <= wait <= 9.0, wait
    assert la.snapshot()["now"]["activity"] != "active"


def test_pause_keeps_the_alignment():
    clock = Clock()
    la = MfpLookahead(clock=clock)
    end = play(la, clock, 0.0, 120.0)
    assert la.verified()
    clock.now += 45.0                              # paused 45 s: nothing arrives
    assert not la.verified()                       # paused: no lookahead claims
    assert la.status()["state"] == "paused"
    play(la, clock, end, 6.0)
    assert la.verified(), la.status()
    assert abs(la.status()["offset_seconds"] - 60.0) <= 0.2


def test_unrelated_axis_or_seek_is_not_trusted():
    clock = Clock()
    la = MfpLookahead(clock=clock)
    t = 0.0
    while t < 150.0:                               # A1 is its own suction script, not a copy of L0
        la.observe("L0", script(t), clock.now)
        la.observe("A1", 0.5 + 0.5 * math.sin(t * 0.37 + 1.0), clock.now)
        clock.now += 0.05
        t += 0.05
        la.tick(clock.now)
    assert not la.verified()
    assert la.seconds_until_active(10.0) is None and la.snapshot() is None

    la = MfpLookahead(clock=clock)
    end = play(la, clock, 0.0, 120.0)
    assert la.verified()
    play(la, clock, 500.0, 20.0)                   # seek to 500 s: the old A1 history no longer matches
    assert not la.verified(), la.status()


def test_off_and_other_axes_ignored():
    clock = Clock()
    la = MfpLookahead(clock=clock, axis="Off")
    play(la, clock, 0.0, 100.0)
    assert la.status()["state"] == "off" and not la.verified()
    la.set_axis("A2")
    play(la, clock, 0.0, 100.0)                    # sends A1, listens for A2
    assert not la.verified()
