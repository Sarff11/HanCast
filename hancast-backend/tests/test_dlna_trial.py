"""本机模拟手机的投屏控制请求，确认测试记录不含片名、地址或设备标识。"""
from unittest.mock import Mock

from dlna_trial import TrialProtocol, SessionGuard
from hancast_sidecar.protocol.server import DLNAServer


def request(protocol, action, **fields):
    params = ''.join(f'<{k}>{v}</{k}>' for k, v in fields.items())
    body = (f'<Envelope><Body><u:{action} xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">'
            f'<InstanceID>0</InstanceID>{params}</u:{action}></Body></Envelope>')
    return protocol.call(body.encode(), caller_ip='192.168.1.2')


def test_trial_distinguishes_polling_from_actual_next_media():
    messages = []
    protocol = TrialProtocol(messages.append)
    protocol.set_renderer(Mock())
    first = 'http://example.test/first.mp4'
    request(protocol, 'SetAVTransportURI', CurrentURI=first, CurrentURIMetaData='')
    protocol.set_state_duration('0:00:15')
    request(protocol, 'GetPositionInfo')
    protocol.set_state_eof()
    for _ in range(3):
        request(protocol, 'GetTransportInfo')
        request(protocol, 'GetPositionInfo')
    assert messages.count('片尾后收到播放状态查询') == 1
    assert messages.count('片尾后收到进度查询') == 1
    assert '片尾后收到新的播放地址' not in messages
    request(protocol, 'Stop')
    request(protocol, 'SetAVTransportURI', CurrentURI='http://example.test/second.mp4', CurrentURIMetaData='')
    assert '片尾后收到新的播放地址' in messages
    assert 'example.test' not in str(messages)
    assert '192.168' not in str(messages)


def test_trial_approval_is_limited_to_this_session_and_phone():
    ask = Mock(side_effect=[False, True])
    guard = SessionGuard(ask)
    assert guard.check('phone') == 'blacklisted'
    assert guard.check('phone') == 'trusted'
    assert guard.check('phone') == 'trusted'
    assert guard.check('another') == 'blacklisted'
    assert ask.call_count == 2


def test_dynamic_port_matches_actual_receiver(monkeypatch):
    import hancast_sidecar.protocol.server as server
    http = server.ThreadingHTTPServer
    monkeypatch.setattr(server, 'ThreadingHTTPServer',
                        lambda address, handler: http(('127.0.0.1', address[1]), handler))
    trial = DLNAServer('HanCast 测试', 'uuid:trial', '127.0.0.1', port=0)
    trial.start()
    try:
        assert trial.get_port() == trial._server.server_port != 0
    finally:
        trial.stop()
    assert trial._server.socket.fileno() == -1


def test_end_review_is_reported_once_and_cancelled_by_another_cast(monkeypatch):
    messages = []
    protocol = TrialProtocol(messages.append)
    protocol.set_renderer(Mock())
    current = [20]
    monkeypatch.setattr('dlna_trial.time.monotonic', lambda: current[0])
    for part in (1, 2):
        request(protocol, 'SetAVTransportURI', CurrentURI=f'http://example.test/{part}', CurrentURIMetaData='')
        protocol.set_state_eof()
        current[0] += 10
        protocol.review_end()
    assert not any('已等 15 秒' in m for m in messages)
    current[0] += 5
    protocol.review_end()
    protocol.review_end()
    assert sum('没有片尾查询' in m for m in messages) == 1


def test_trial_reports_event_subscription_without_recording_callback(monkeypatch):
    records = []
    receiver = TrialProtocol(records.append)
    monkeypatch.setattr(receiver, 'send_init_event', Mock())
    receiver.add_subscribe('RenderingControl', 'http://192.168.1.2:9000/volume')
    assert not records
    receiver.add_subscribe('AVTransport', 'http://192.168.1.2:9000/callback')
    assert records == ['收到播放状态订阅请求']
    assert '192.168' not in str(records)
