import unittest
from xml.sax.saxutils import escape
from unittest.mock import Mock

from hancast_sidecar.protocol.dlna import DLNAProtocol
from hancast_sidecar.renderer.mpv import MPVRenderer


def soap(action, **params):
    fields = ''.join(f'<{key}>{value}</{key}>' for key, value in params.items())
    return (f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/">'
            f'<s:Body><u:{action} xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">'
            f'{fields}</u:{action}></s:Body></s:Envelope>').encode()


class DlnaNextTest(unittest.TestCase):
    def setUp(self):
        self.protocol = DLNAProtocol()
        self.renderer = Mock()
        self.protocol.set_renderer(self.renderer)
        self.protocol.call(soap('SetAVTransportURI', InstanceID='0', CurrentURI='http://example.test/1.mp4',
                                CurrentURIMetaData=''), caller_ip='192.168.1.2')
        self.renderer.reset_mock()

    def test_eof_plays_the_uri_supplied_by_the_controller(self):
        response = self.protocol.call(soap('SetNextAVTransportURI', InstanceID='0',
                                           NextURI='http://example.test/2.mp4', NextURIMetaData=''),
                                      caller_ip='192.168.1.2')
        self.assertNotIn(b'UPnPError', response)
        self.protocol.set_state_eof()
        self.renderer.set_media_url.assert_called_once_with('http://example.test/2.mp4', recast_source=True)
        self.assertEqual(self.protocol.get_state_url(), 'http://example.test/2.mp4')

    def test_stop_discards_the_queued_uri(self):
        self.protocol.call(soap('SetNextAVTransportURI', InstanceID='0',
                                 NextURI='http://example.test/2.mp4', NextURIMetaData=''), caller_ip='192.168.1.2')
        self.protocol.call(soap('Stop', InstanceID='0'), caller_ip='192.168.1.2')
        self.protocol.set_state_eof()
        self.renderer.set_media_url.assert_not_called()

    def test_next_command_consumes_the_queued_uri_once(self):
        self.protocol.call(soap('SetNextAVTransportURI', InstanceID='0',
                                 NextURI='http://example.test/2.mp4', NextURIMetaData=''), caller_ip='192.168.1.2')
        response = self.protocol.call(soap('Next', InstanceID='0'), caller_ip='192.168.1.2')
        self.assertNotIn(b'UPnPError', response)
        self.protocol.set_state_eof()
        self.renderer.set_media_url.assert_called_once_with('http://example.test/2.mp4', recast_source=True)

    def test_another_controller_cannot_replace_the_next_uri(self):
        response = self.protocol.call(soap('SetNextAVTransportURI', InstanceID='0',
                                           NextURI='http://example.test/evil.mp4', NextURIMetaData=''),
                                      caller_ip='192.168.1.3')
        self.assertIn(b'UPnPError', response)
        self.protocol.set_state_eof()
        self.renderer.set_media_url.assert_not_called()

    def test_idle_during_a_file_replacement_does_not_stop_the_new_media(self):
        renderer = MPVRenderer()
        renderer._replacing_file = True
        with unittest.mock.patch.object(renderer, 'set_state_stop') as stopped:
            renderer.update_state('{"event":"idle"}')
        stopped.assert_not_called()

    def queue_next(self):
        self.protocol.call(soap('SetNextAVTransportURI', InstanceID='0',
                                NextURI='http://example.test/2.mp4', NextURIMetaData=''),
                           caller_ip='192.168.1.2')

    def test_next_refreshes_media_info_duration_and_actions(self):
        self.protocol.set_state_duration('00:10:00')
        self.queue_next()
        self.assertIn(b'Next', self.protocol.call(soap('GetCurrentTransportActions', InstanceID=0)))
        self.protocol.set_state_eof()
        info = self.protocol.call(soap('GetMediaInfo', InstanceID=0))
        self.assertIn(b'<CurrentURI>http://example.test/2.mp4</CurrentURI>', info)
        self.assertNotIn(b'1.mp4', info)
        self.assertEqual(self.protocol.get_state_duration(), '00:00:00')
        self.assertNotIn(b'Next', self.protocol.call(soap('GetCurrentTransportActions', InstanceID=0)))

    def test_receiver_exposes_final_position_after_mpv_clears_properties(self):
        self.protocol.set_state_duration('0:10:00')
        self.protocol.set_state_position('0:09:59')
        self.protocol.set_state_duration('00:00:00')
        self.protocol.set_state_eof()
        self.protocol.set_state_position('00:00:00')
        self.protocol.set_state_stop()
        self.assertEqual(self.protocol.get_state_position(), '0:10:00')
        self.assertEqual(self.protocol.get_state_duration(), '0:10:00')
        self.assertEqual(self.protocol.get_state_transport_state(), 'STOPPED')

    def test_switch_protocol_or_error_discards_pending_media(self):
        self.queue_next()
        self.protocol.set_state_url('')
        self.protocol.set_state_eof()
        self.renderer.set_media_url.assert_not_called()

    def test_error_discards_pending_media(self):
        self.queue_next()
        self.protocol.set_state_transport_error()
        self.protocol.set_state_eof()
        self.renderer.set_media_url.assert_not_called()

    def test_local_stop_while_loading_cancels_replacement(self):
        renderer = MPVRenderer()
        renderer.send_command = Mock(return_value=True)
        self.protocol.set_renderer(renderer)
        renderer.set_media_url('http://example.test/1.mp4')
        renderer.set_media_stop()
        renderer.update_state('{"event":"idle"}')
        self.assertEqual(self.protocol.get_state_transport_state(), 'STOPPED')

    def test_idle_after_playback_error_does_not_report_normal_stop(self):
        self.queue_next()
        self.protocol.set_state_transport_error()
        self.protocol.set_state_stop()  # MPV 在 end-file 之后还会发出 idle
        status = self.protocol.call(soap('GetTransportInfo', InstanceID=0))
        self.assertIn(b'ERROR_OCCURRED', status)
        self.assertEqual(self.protocol.get_state('NextAVTransportURI'), '')
        self.protocol.call(soap('SetAVTransportURI', InstanceID=0, CurrentURI='http://example.test/3.mp4',
                                CurrentURIMetaData=''), caller_ip='192.168.1.2')
        self.assertEqual(self.protocol.get_state('TransportStatus'), 'OK')

    def test_controller_polling_before_idle_sees_a_finished_track(self):
        transitions = []
        self.protocol.add_state_listener(
            lambda k, v: transitions.append(v) if k == 'TransportState' else None)
        self.protocol.set_state_play()
        self.protocol.set_state_duration('0:42:15')
        self.protocol.set_state_position('0:42:14')
        self.protocol.set_state_eof()
        for phase in ('end-file', 'idle'):
            with self.subTest(phase=phase):
                info = self.protocol.call(soap('GetPositionInfo', InstanceID=0))
                status = self.protocol.call(soap('GetTransportInfo', InstanceID=0))
                self.assertIn(b'<TrackDuration>0:42:15</TrackDuration>', info)
                self.assertIn(b'<RelTime>0:42:15</RelTime>', info)
                self.assertIn(b'<CurrentTransportState>STOPPED</CurrentTransportState>', status)
            self.protocol.set_state_stop()
        self.assertEqual(transitions, ['PLAYING', 'STOPPED'])

    def test_controller_can_send_a_new_episode_after_the_final_position(self):
        self.protocol.set_state_duration('0:30:00')
        self.protocol.set_state_eof()
        self.protocol.set_state_stop()
        self.protocol.call(soap('Stop', InstanceID=0), caller_ip='192.168.1.2')
        self.protocol.call(soap('SetAVTransportURI', InstanceID=0,
                                CurrentURI='http://example.test/2.mp4',
                                CurrentURIMetaData=''), caller_ip='192.168.1.2')
        self.protocol.call(soap('Play', InstanceID=0, Speed=1), caller_ip='192.168.1.2')
        self.assertEqual(self.protocol.get_state_position(), '00:00:00')
        self.assertEqual(self.protocol.get_state_duration(), '00:00:00')
        self.assertEqual(self.protocol.get_state_transport_state(), 'PLAYING')
        self.renderer.set_media_url.assert_called_once_with('http://example.test/2.mp4', recast_source=True)

    def test_title_change_is_forwarded_to_state_listeners(self):
        titles = []
        self.protocol.add_state_listener(
            lambda name, value: titles.append(value) if name == 'CurrentTrackTitle' else None
        )
        metadata = (
            '<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">'
            '<item><dc:title>紫色大丽花 第3集</dc:title></item></DIDL-Lite>'
        )
        self.protocol.call(soap('SetAVTransportURI', InstanceID='0',
                                CurrentURI='http://example.test/3.mp4',
                                CurrentURIMetaData=escape(metadata)), caller_ip='192.168.1.2')
        self.assertIn('紫色大丽花 第3集', titles)

    def test_unknown_duration_does_not_invent_a_final_time(self):
        self.protocol.set_state_position('0:01:58')
        self.protocol.set_state_eof()
        self.protocol.set_state_position('00:00:00')
        self.assertEqual(self.protocol.get_state_position(), '0:01:58')
        self.assertEqual(self.protocol.get_state_duration(), '00:00:00')
        self.assertEqual(self.protocol.get_state_transport_state(), 'STOPPED')
