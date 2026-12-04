"""Gwendolyn level band wired into the app (alpha95): Director endpoint, state, resets, box."""
from types import SimpleNamespace
from unittest.mock import MagicMock

from vector1a.app import VectorApp
from vector1a.director import DirectorBridge, DirectorRequest
from vector1a.gwendolyn_band import GwendolynBand
from test_director import _post_round_trip


def band_on():
    band = GwendolynBand(now=0.0)
    band.set_enabled(True, now=0.0)
    return band


def level(app, **body):
    return VectorApp._director_level(app, body)


def test_endpoint_accepts_and_reports():
    band = band_on()
    app = SimpleNamespace(gwendolyn_band=band)
    status, response = level(app, primary=9.0, prostate=-7.0, hold=True, request_id='g-1', epoch=band.epoch)
    assert status == 200 and response['ok'] is True
    assert response['request_seq'] == 1 and response['epoch'] == band.epoch
    state = response['level_band']
    assert (state['primary_offset_percent'], state['prostate_offset_percent'], state['hold']) == (9.0, -7.0, True)
    assert state['request_id'] == 'g-1'
    status, response = level(app, both=-3.0, epoch=band.epoch)
    assert status == 200 and response['level_band']['prostate_offset_percent'] == -3.0


def test_endpoint_refusals():
    off = SimpleNamespace(gwendolyn_band=GwendolynBand(now=0.0))
    assert level(off, both=5.0, epoch=0) == (409, {'ok': False, 'error': 'Gwendolyn level control is off in Vector'})
    band = band_on()
    app = SimpleNamespace(gwendolyn_band=band)
    assert level(app, both=5.0, epoch=band.epoch + 7) == (409, {'ok': False, 'error': 'stale command'})
    status, response = level(app, primary=16.0, epoch=band.epoch)
    assert status == 400 and response['ok'] is False
    status, response = level(app, primary=5.0)  # Gwendolyn always sends the epoch
    assert status == 400 and 'epoch' in response['error']
    status, response = level(app, primary=5.0, epoch=band.epoch, ceiling_seconds='soon')
    assert status == 400


def test_drain_dispatches_the_level_request():
    band = band_on()
    bridge = DirectorBridge()
    app = SimpleNamespace(director_bridge=bridge, gwendolyn_band=band)
    app._director_level = lambda body: VectorApp._director_level(app, body)
    request = DirectorRequest('POST', '/v1/director/level', {'both': 4.0, 'epoch': band.epoch})
    bridge._requests.put(request)
    VectorApp._drain_director_requests(app)
    assert request.completed.is_set() and request.status == 200
    assert band.state()['primary_offset_percent'] == 4.0


def test_director_server_allows_the_level_path():
    body = {'primary': 2.0, 'prostate': 0.0, 'epoch': 0}
    assert _post_round_trip('/v1/director/level', body)['ok'] is True


def _app_for(method):
    app = MagicMock()
    app.gwendolyn_band = band_on()
    app.gwendolyn_band.command(9.0, -7.0, hold=True, epoch=app.gwendolyn_band.epoch, now=0.0)
    return app


def test_stop_and_neutral_reset_and_bump_epoch():
    for method in (VectorApp.stop, VectorApp.neutral):
        app = _app_for(method)
        epoch = app.gwendolyn_band.epoch
        method(app)
        state = app.gwendolyn_band.state()
        assert (state['primary_offset_percent'], state['prostate_offset_percent']) == (0.0, 0.0), method
        assert app.gwendolyn_band.epoch == epoch + 1, method
        assert app.gwendolyn_band.gains(ramp_per_second=0.0001) == (1.0, 1.0), method


def test_untick_restores_both_including_raise():
    band = band_on()
    band.command(9.0, -7.0, hold=True, epoch=band.epoch, now=0.0)
    band.gains(now=10.0, ramp_per_second=1.0)
    epoch = band.epoch
    app = SimpleNamespace(gwendolyn_band=band, gwendolyn_level_band=SimpleNamespace(get=lambda: False),
                          _save_settings=lambda: None, gwendolyn_band_status=SimpleNamespace(set=lambda v: None))
    VectorApp._gwendolyn_level_band_changed(app)
    state = band.state()
    assert (state['enabled'], state['primary_offset_percent'], state['prostate_offset_percent']) == (False, 0.0, 0.0)
    assert band.epoch == epoch + 1
    assert (state['primary_effective_percent'], state['prostate_effective_percent']) == (0.0, 0.0)  # Prostate rose


def test_box_is_ticked_at_every_launch():
    # Not a saved setting: Vector's saved-settings document is unchanged; ticked at each launch (2026-12-01).
    assert 'gwendolyn_level_band' not in VectorApp.SETTINGS_FIELDS
    import inspect
    assert 'self.gwendolyn_level_band = tk.BooleanVar(value=True)' in inspect.getsource(VectorApp)


def test_state_carries_the_level_band():
    import inspect
    assert '"level_band": self.gwendolyn_band.state()' in inspect.getsource(VectorApp._director_state)
