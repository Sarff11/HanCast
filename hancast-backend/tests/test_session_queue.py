from unittest.mock import Mock
from hancast_sidecar.models import session


def cast_session(monkeypatch):
    protocol = Mock()
    protocol.get_state_position.return_value = '0:00:00'
    monkeypatch.setattr(session, 'DLNAProtocol', lambda: protocol)
    cast = session.DeviceCastSession(Mock(id='tv'), None)
    cast.start_poll = Mock()
    cast.set_poll_callback(Mock())
    cast.play('http://media/1.mp4')
    return cast


def test_late_stop_from_previous_poll_cannot_stop_the_new_episode(monkeypatch):
    cast = cast_session(monkeypatch)
    old = cast._media_generation
    cast.play('http://media/2.mp4')
    cast._update_transport(old, {'CurrentTransportState': 'STOPPED'})
    assert cast.cast_state.status == 'playing'
    cast._poll_callback.assert_not_called()


def test_remote_no_media_ends_only_current_episode_and_reports_status(monkeypatch):
    cast = cast_session(monkeypatch)
    cast._update_transport(cast._media_generation, {'CurrentTransportState': 'NO_MEDIA_PRESENT'})
    assert cast.cast_state.status == 'idle'
    cast._poll_callback.assert_called_once_with('tv', 'playback_stopped')


def test_transport_error_is_not_a_natural_end(monkeypatch):
    cast = cast_session(monkeypatch)
    cast._update_transport(cast._media_generation,
                           {'CurrentTransportState': 'STOPPED', 'CurrentTransportStatus': 'ERROR_OCCURRED'})
    assert cast.cast_state.status == 'error'
    cast._poll_callback.assert_called_once_with('tv', 'status_changed')


def test_return_to_zero_and_stale_positions_do_not_reuse_end_progress(monkeypatch):
    cast = cast_session(monkeypatch)
    generation = cast._media_generation
    cast._update_progress(generation, {'TrackDuration': '0:10:00', 'RelTime': '0:09:59'})
    assert not cast._update_progress(generation, {})
    assert cast._update_progress(generation, {'RelTime': '00:00:00'})
    assert cast.cast_state.position == '00:00:00'
    assert not cast._update_progress(generation, {'RelTime': '0:09:59', 'TrackURI': 'http://media/other.mp4'})


def test_last_sample_and_stop_in_same_poll_are_delivered_in_order(monkeypatch):
    cast = cast_session(monkeypatch)
    cast._poll_running = True
    monkeypatch.setattr(session.threading, "Event", Mock())
    cast.protocol.get_position_info.side_effect = [
        {"TrackDuration": "0:00:03", "RelTime": t}
        for t in ("0:00:01", "0:00:01", "0:00:03")
    ]
    cast.protocol.get_transport_info.return_value = {"CurrentTransportState": "STOPPED"}
    events = []
    cast.set_poll_callback(lambda _, event: events.append((event, cast.cast_state.position)))
    cast._poll_loop(cast._media_generation)
    assert events[-2:] == [("progress_update", "0:00:03"), ("playback_stopped", "0:00:03")]


def test_device_that_resets_on_end_keeps_last_position(monkeypatch):
    cast = cast_session(monkeypatch)
    cast._poll_running = True
    monkeypatch.setattr(session.threading, "Event", Mock())
    cast.protocol.get_position_info.side_effect = [
        {"TrackDuration": "0:00:10", "RelTime": "0:00:09"},
        {"TrackDuration": "0:00:00", "RelTime": "0:00:00"},
    ]
    cast.protocol.get_transport_info.return_value = {"CurrentTransportState": "STOPPED"}
    cast._poll_loop(cast._media_generation)
    assert cast.cast_state.position == "0:00:09"
    assert cast.cast_state.status == "idle"
