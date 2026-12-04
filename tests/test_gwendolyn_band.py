"""Gwendolyn level band (alpha95): a separate, opt-in +/-15% multiplier per output (Primary, Prostate).

Design: Gwendolyn-Turn-AB docs/2026-11-30-vector-intensity-band-design.md (with the Vector builder's
review: epoch, accepted vs delivered, Vector-side ceiling, mixed-move rules)."""
import pytest

from vector1a.gwendolyn_band import BandRefused, GwendolynBand


def band_on(now=0.0):
    band = GwendolynBand(now=now)
    band.set_enabled(True, now=now)
    return band


def send(band, primary=None, prostate=None, *, now, epoch=None, both=None, ceiling_seconds=300.0, hold=True):
    return band.command(primary, prostate, both=both, hold=hold, request_id=f'r{now}',
                        epoch=band.epoch if epoch is None else epoch, ceiling_seconds=ceiling_seconds, now=now)


def test_targets_and_limits():
    band = band_on()
    result = send(band, 15.0, -15.0, now=1.0)
    assert result['ok'] is True
    state = band.state(now=1.0)
    assert (state['primary_offset_percent'], state['prostate_offset_percent']) == (15.0, -15.0)
    send(band, both=-4.0, now=2.0)
    state = band.state(now=2.0)
    assert (state['primary_offset_percent'], state['prostate_offset_percent']) == (-4.0, -4.0)
    for bad in (15.1, -15.1):
        with pytest.raises(BandRefused) as refused:
            send(band, bad, 0.0, now=3.0)
        assert refused.value.status == 400
    with pytest.raises(BandRefused):
        send(band, None, None, now=3.0)  # nothing to set
    assert band.state(now=3.0)['primary_offset_percent'] == -4.0


def test_refused_when_off():
    band = GwendolynBand(now=0.0)
    with pytest.raises(BandRefused) as refused:
        send(band, 5.0, 5.0, now=1.0)
    assert (refused.value.status, refused.value.message) == (409, 'Gwendolyn level control is off in Vector')


def test_stale_epoch_is_refused():
    band = band_on()
    old = band.epoch
    send(band, 9.0, -7.0, now=1.0)
    band.reset(now=2.0, reason='stop')
    assert band.epoch == old + 1
    with pytest.raises(BandRefused) as refused:
        send(band, 9.0, -7.0, now=3.0, epoch=old)
    assert (refused.value.status, refused.value.message) == (409, 'stale command')
    state = band.state(now=3.0)
    assert (state['primary_offset_percent'], state['prostate_offset_percent']) == (0.0, 0.0)


def test_reset_snaps_without_ramp():
    band = band_on()
    send(band, 15.0, -15.0, now=0.0)
    band.gains(now=10.0, ramp_per_second=10.0)  # fully ramped
    band.reset(now=10.0, reason='neutral')
    assert band.gains(now=10.0, ramp_per_second=0.01) == (1.0, 1.0)
    state = band.state(now=10.0)
    assert (state['hold'], state['primary_effective_percent'], state['prostate_effective_percent']) == (False, 0.0, 0.0)


def test_gains_ramp_and_are_exactly_one_when_off():
    band = band_on()
    send(band, 10.0, -10.0, now=0.0)
    p, q = band.gains(now=0.5, ramp_per_second=0.1)  # 5 percent points per 0.5 s
    assert p == pytest.approx(1.05) and q == pytest.approx(0.95)
    p, q = band.gains(now=5.0, ramp_per_second=0.1)
    assert p == pytest.approx(1.10) and q == pytest.approx(0.90)
    band.set_enabled(False, now=6.0)
    assert band.gains(now=6.0, ramp_per_second=0.1) == (1.0, 1.0)
    assert GwendolynBand(now=0.0).gains(now=1.0, ramp_per_second=0.1) == (1.0, 1.0)


def test_untick_restores_both_and_bumps_epoch():
    band = band_on()
    send(band, 9.0, -7.0, now=0.0)
    epoch = band.epoch
    band.set_enabled(False, now=1.0)
    state = band.state(now=1.0)
    assert (state['enabled'], state['primary_offset_percent'], state['prostate_offset_percent']) == (False, 0.0, 0.0)
    assert band.epoch == epoch + 1


def test_ceiling_expires_positive_only():
    band = band_on()
    send(band, 9.0, -7.0, now=0.0, ceiling_seconds=300.0)
    assert band.state(now=100.0)['positive_deadline_in_seconds'] == pytest.approx(200.0)
    send(band, 12.0, -7.0, now=200.0)  # a re-adjust keeps the original deadline
    assert band.state(now=200.0)['positive_deadline_in_seconds'] == pytest.approx(100.0)
    epoch = band.epoch
    assert band.tick(now=299.0) is False
    assert band.tick(now=300.1) is True
    state = band.state(now=300.1)
    assert (state['primary_offset_percent'], state['prostate_offset_percent']) == (0.0, -7.0)
    assert band.epoch == epoch + 1
    assert state['positive_deadline_in_seconds'] is None


def test_ceiling_restarts_only_after_no_lane_is_raised():
    band = band_on()
    send(band, 5.0, 0.0, now=0.0)
    send(band, 0.0, -5.0, now=50.0)   # nothing raised: no deadline
    assert band.state(now=50.0)['positive_deadline_in_seconds'] is None
    send(band, 0.0, 6.0, now=60.0)    # a new raise: a new deadline
    assert band.state(now=60.0)['positive_deadline_in_seconds'] == pytest.approx(300.0)


def test_ceiling_seconds_capped():
    band = band_on()
    send(band, 5.0, 0.0, now=0.0, ceiling_seconds=900.0)
    assert band.state(now=0.0)['positive_deadline_in_seconds'] == pytest.approx(300.0)
    send(band, 0.0, 0.0, now=1.0)
    send(band, 5.0, 0.0, now=2.0, ceiling_seconds=15.0)  # the harness's compressed clock
    assert band.tick(now=17.1) is True


def test_request_and_delivered_seq():
    band = band_on()
    first = send(band, 5.0, 0.0, now=0.0)['request_seq']
    second = send(band, 6.0, 0.0, now=1.0)['request_seq']
    assert second == first + 1
    state = band.state(now=1.0)
    assert state['request_seq'] == second
    assert state['delivered_seq'] < second            # nothing delivered yet
    assert state['primary_clipped'] is None and state['prostate_muted'] is None
    band.note_delivered(second, primary_clipped=True, prostate_clipped=False,
                        primary_muted=False, prostate_muted=True)
    state = band.state(now=1.1)
    assert state['delivered_seq'] == second
    assert (state['primary_clipped'], state['prostate_muted']) == (True, True)
    third = send(band, 7.0, 0.0, now=2.0)['request_seq']
    state = band.state(now=2.0)
    # the flags belong to the delivered request, never to one still waiting for a sample
    assert state['delivered_seq'] == second and state['request_seq'] == third


def test_state_block_shape():
    band = band_on()
    state = band.state(now=0.0)
    for key in ('enabled', 'hold', 'request_id', 'request_seq', 'epoch', 'percent', 'primary_offset_percent',
                'prostate_offset_percent', 'primary_effective_percent', 'prostate_effective_percent',
                'delivered_seq', 'primary_clipped', 'prostate_clipped', 'primary_muted', 'prostate_muted',
                'positive_deadline_in_seconds'):
        assert key in state, key
    assert state['percent'] == 15.0


# ---- the composition step (output_composer calls apply_band once, after passages and events,
# before the zero-volume mute) -----------------------------------------------------------------
from vector1a.gwendolyn_band import apply_band


def test_band_off_is_identical():
    assert apply_band(None, .6, .4, None, now=1.0, ramp_per_second=1.0, base_muted=False) == (.6, .4, None)
    off = GwendolynBand(now=0.0)
    assert apply_band(off, .6, .4, .55, now=1.0, ramp_per_second=1.0, base_muted=False) == (.6, .4, .55)
    assert off.state(now=1.0)['delivered_seq'] == 0  # nothing recorded while off


def test_band_scales_relative_to_what_vector_would_send():
    band = band_on()
    send(band, 15.0, -10.0, now=0.0)
    p, q, v0 = apply_band(band, .60, .50, None, now=10.0, ramp_per_second=1.0, base_muted=False)
    assert p == pytest.approx(.69) and q == pytest.approx(.45) and v0 is None


def test_band_scales_authored_v0():
    band = band_on()
    send(band, 10.0, 0.0, now=0.0)
    p, q, v0 = apply_band(band, .30, .50, .40, now=10.0, ramp_per_second=1.0, base_muted=False)
    assert v0 == pytest.approx(.44) and p == pytest.approx(.33)


def test_clip_and_mute_flags_follow_the_request():
    band = band_on()
    seq = send(band, 15.0, 10.0, now=0.0)['request_seq']
    p, q, _ = apply_band(band, .95, 0.0, None, now=10.0, ramp_per_second=1.0, base_muted=False)
    assert p == 1.0 and q == 0.0                     # capped at 100%; nothing to scale
    state = band.state(now=10.0)
    assert state['delivered_seq'] == seq
    assert (state['primary_clipped'], state['prostate_clipped']) == (True, False)
    assert (state['primary_muted'], state['prostate_muted']) == (False, True)


def test_zero_base_volume_reports_both_muted():
    band = band_on()
    send(band, 10.0, 10.0, now=0.0)
    apply_band(band, .5, .5, None, now=10.0, ramp_per_second=1.0, base_muted=True)
    state = band.state(now=10.0)
    assert (state['primary_muted'], state['prostate_muted']) == (True, True)


def test_ceiling_runs_on_the_output_clock():
    # Vector enforces the ceiling itself, even if Gwendolyn has stalled or disconnected.
    band = band_on()
    send(band, 9.0, -7.0, now=0.0, ceiling_seconds=20.0)
    apply_band(band, .5, .5, None, now=19.0, ramp_per_second=100.0, base_muted=False)
    assert band.state(now=19.0)['primary_offset_percent'] == 9.0
    apply_band(band, .5, .5, None, now=20.5, ramp_per_second=100.0, base_muted=False)
    state = band.state(now=20.5)
    assert (state['primary_offset_percent'], state['prostate_offset_percent']) == (0.0, -7.0)
