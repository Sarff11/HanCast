"""用真实 NVA 与 MPV 状态回调验证续播，网络和播放器输出用本地替身。"""
from threading import Event
from unittest.mock import Mock

import pytest

from hancast_sidecar.protocol.dlna import DLNAProtocol
from hancast_sidecar.protocol.nva import constants
from hancast_sidecar.protocol.nva.bili_tv import PlayItem, PlayUrlResult, VideoCard
from hancast_sidecar.protocol.nva.service import NVAService
from hancast_sidecar.protocol.nva.session import NvaSession


@pytest.fixture
def player():
    renderer = Mock()
    protocol = DLNAProtocol()
    service = NVAService(renderer, protocol)
    service.start()
    session = NvaSession(service.manager, Mock(), None, ('127.0.0.1', 123), 'test')
    session._start_danmaku = Mock()
    session.client.video_card = Mock(return_value=VideoCard('课程', [
        PlayItem('101', '101', '11', '51', '第一课'),
        PlayItem('102', '102', '22', '52', '第二课'),
    ]))
    session.client.play_url = Mock(side_effect=lambda **kw: PlayUrlResult('video' + kw['cid'], {'curQn': 64}))
    yield session
    session.close()
    service.stop()


def play(session, **params):
    session._cmd_Play(0, dict({'aid': 51, 'cid': 11, 'userDesireQn': 64}, **params))
    session.protocol.set_state_duration('0:00:30')
    session.protocol.set_state_play()


@pytest.mark.parametrize('season', [True, False])
def test_end_plays_exact_successor_with_correct_ids_and_stops_after_last(player, season):
    played = Event()
    play(player, **({'epId': 101, 'seasonId': 30} if season else {}))
    player.renderer.set_media_resume.side_effect = played.set
    player.protocol.set_state_eof()
    player.protocol.set_state_stop()  # 旧视频紧跟的 idle
    assert played.wait(2)
    assert player.title == '课程 第二课'
    assert player.cid == '22'
    assert player.epid == ('102' if season else '0')
    assert player.oid == '102'
    assert player.aid == '52'
    assert player.client.play_url.call_args.kwargs['qn'] == 64
    player.renderer.set_media_url.assert_called_with('video22', start=0)
    player.protocol.set_state_duration('0:00:30')
    player.protocol.set_state_eof()
    assert player.client.play_url.call_count == 2


@pytest.mark.parametrize('action', ['stop', 'replace', 'disconnect', 'dlna'])
def test_cancelling_next_while_loading_wins(player, action):
    play(player)
    entered, resume = Event(), Event()

    def slow_stream(**kwargs):
        entered.set()
        assert resume.wait(3)
        return PlayUrlResult('late', {})

    player.client.play_url.side_effect = slow_stream
    player.protocol.set_state_eof()
    assert entered.wait(2)
    worker = player._next_thread
    if action == 'stop':
        player._cmd_Stop(1, {})
    elif action == 'replace':
        player._cmd_PlayUrl(1, {'url': 'manual'})
    elif action == 'disconnect':
        player.close()
    else:
        player.protocol.set_state_url('dlna')
    resume.set()
    worker.join(3)
    assert not worker.is_alive()
    if action == 'replace':
        player.renderer.set_media_url.assert_called_with('manual', start=0)
    else:
        player.renderer.set_media_url.assert_called_once_with('video11', start=0)
    if action == 'stop':
        assert player.manager.active_session is None


@pytest.mark.parametrize('case', ['manual_stop', 'live', 'unknown', 'direct', 'error'])
def test_only_real_eof_with_known_episode_can_continue(player, case):
    play(player, roomId=12 if case == 'live' else 0, cid=99 if case == 'unknown' else 11)
    if case == 'manual_stop':
        player._cmd_Stop(1, {})
    if case == 'direct':
        player._cmd_PlayUrl(1, {'url': 'single'})
        player.protocol.set_state_duration('0:00:30')
    if case == 'error':
        player.protocol.set_state_transport_error()
    else:
        player.protocol.set_state_eof()
    assert player.client.play_url.call_count == 1
    assert getattr(player, '_next_thread', None) is None


@pytest.mark.parametrize('failure', ['resolve', 'load'])
def test_failed_next_does_not_loop_or_stay_loading(player, failure):
    play(player)
    stopped = Event()
    if failure == 'resolve':
        player.client.play_url.side_effect = RuntimeError('offline')
    else:
        player.renderer.set_media_url.return_value = False

    def observe(command, params):
        if command == 'OnPlayState' and params.get('playState') == constants.PLAY_STATE_STOPPED:
            stopped.set()

    player.send_command = observe
    player.protocol.set_state_eof()
    assert stopped.wait(2)
    player.protocol.set_state_eof()
    assert player._next_thread is None
    assert player.client.play_url.call_count == 2
    assert not player._awaiting_play
    assert player.renderer.set_media_resume.call_count == 1
