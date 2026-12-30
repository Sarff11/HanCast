from unittest.mock import patch

from hancast_sidecar.renderer.vlc import VLCRenderer, _clock, _seconds


def test_vlc_time_helpers_accept_dlna_values():
    assert _seconds("01:02:03") == 3723
    assert _seconds("12.5") == 12.5
    assert _seconds("bad") == 0
    assert _clock(3723.9) == "1:02:03"


def test_vlc_commands_are_url_encoded_and_authenticated():
    renderer = VLCRenderer(path="vlc")
    with patch.object(renderer, "_request", return_value=b"ok") as request:
        assert renderer._command("in_play", input="http://127.0.0.1/video a.mp4") == b"ok"
    path = request.call_args.args[0]
    assert "command=in_play" in path
    assert "input=http%3A%2F%2F127.0.0.1%2Fvideo+a.mp4" in path


def test_vlc_pause_uses_fresh_status_before_toggling():
    renderer = VLCRenderer(path="vlc")
    with patch.object(renderer, "_status", return_value={"state": "playing"}), patch.object(
        renderer, "_command", return_value=b"ok"
    ) as command:
        renderer.set_media_pause()
    command.assert_called_once_with("pl_pause")
    assert renderer.pause is True

    with patch.object(renderer, "_status", return_value={"state": "paused"}), patch.object(
        renderer, "_command", return_value=b"ok"
    ) as command:
        renderer.set_media_resume()
    command.assert_called_once_with("pl_pause")
    assert renderer.pause is False
