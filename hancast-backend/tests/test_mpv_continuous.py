"""可选的真实播放器测试。提供 HANCAST_TEST_MPV 和 HANCAST_TEST_FFMPEG 即可运行。"""
import json
import os
import subprocess
import threading
import time
from http.client import HTTPConnection
from unittest.mock import Mock
import uuid
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import pytest

from hancast_sidecar.protocol.dlna import DLNAProtocol
from hancast_sidecar.renderer.mpv import MPVRenderer


pytestmark = pytest.mark.skipif(not (os.getenv('HANCAST_TEST_MPV') and os.getenv('HANCAST_TEST_FFMPEG')),
                    reason='需要本机 MPV 与 FFmpeg')


@pytest.fixture
def clips(tmp_path):
    for n, color in enumerate(('red', 'blue'), 1):
        subprocess.run([os.environ['HANCAST_TEST_FFMPEG'], '-filter_complex',
                        f'color=c={color}:s=160x90:r=10', '-t', '2', str(tmp_path / f'{n}.mp4')],
                       capture_output=True, check=True, timeout=15)

    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=str(tmp_path)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield [f'http://127.0.0.1:{server.server_port}/{i}.mp4' for i in (1, 2)]
    finally:
        server.shutdown()
        server.server_close()


def test_real_mpv_autoplay(tmp_path, clips):
    protocol = DLNAProtocol()
    renderer = MPVRenderer()
    protocol.set_renderer(renderer)
    # 独立管道和空视频输出，不触碰正在运行的播放器及其配置。
    token = 'hancast_test_' + uuid.uuid4().hex
    renderer.mpv_sock = (r'\\.\pipe\{}'.format(token) if os.name == 'nt' else str(tmp_path / token))
    loaded, ended, states = [], [], []
    ready, done = threading.Event(), threading.Event()
    update = renderer.update_state

    def observe(raw):
        msg = json.loads(raw)
        update(raw)
        if msg.get('event') == 'file-loaded':
            loaded.append(protocol.get_state_url())
        if msg.get('event') == 'end-file':
            ended.append(msg.get('reason'))
        if msg.get('event') == 'idle':
            ready.set()
            if len(ended) >= 2:
                done.set()
        if msg.get('event') == 'property-change' and not loaded:
            ready.set()

    renderer.update_state = observe
    protocol.add_state_listener(lambda k, v: states.append(v) if k == 'TransportState' else None)
    urls = clips

    def send(action, key, url):
        raw = (f'<Envelope><Body><u:{action} xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">'
               f'<InstanceID>0</InstanceID><{key}>{url}</{key}><{key}MetaData/>'
               f'</u:{action}></Body></Envelope>').encode()
        assert b'UPnPError' not in protocol.call(raw, caller_ip='127.0.0.1')

    ipc = None
    try:
        renderer.proc = subprocess.Popen(
            [os.environ['HANCAST_TEST_MPV'], '--no-config', '--vo=null', '--ao=null',
             '--no-terminal', '--idle=yes', '--input-ipc-server=' + renderer.mpv_sock],
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        renderer.running = True
        renderer.mpv_thread = threading.current_thread()
        ipc = threading.Thread(target=renderer.start_ipc, daemon=True)
        ipc.start()
        assert ready.wait(6), '播放器未就绪'
        states.clear()
        send('SetAVTransportURI', 'CurrentURI', urls[0])
        send('SetNextAVTransportURI', 'NextURI', urls[1])
        assert done.wait(12), (loaded, ended, states)
        assert loaded == urls
        assert ended == ['eof', 'eof']
        assert states[-1] == 'STOPPED'
        assert 'STOPPED' not in states[:-1]
        assert protocol.get_state_position() == protocol.get_state_duration() == '0:00:02'
    finally:
        renderer.running = renderer.ipc_running = False
        if renderer.proc is not None:
            if renderer.proc.poll() is None:
                renderer.proc.terminate()
            renderer.proc.wait(timeout=5)
        if ipc is not None and ipc.is_alive():
            ipc.join(timeout=2)


@pytest.mark.skipif(os.name != 'nt', reason='独立测试窗口使用 Windows 桌面环境')
def test_http_controller_sends_next_after_stop(tmp_path, clips, monkeypatch):
    """模拟未预送地址的手机。只使用本机 HTTP，隐藏测试窗口并关闭局域网广播。"""
    import tkinter as tk
    from tkinter import messagebox
    from concurrent.futures import ThreadPoolExecutor
    import dlna_trial
    import hancast_sidecar.protocol.server as server

    root = tk.Tk()
    root.withdraw()
    log = tmp_path / 'test.log'
    discovery = Mock()
    monkeypatch.setattr(dlna_trial, 'SSDPService', discovery)
    monkeypatch.setattr(server, 'ThreadingHTTPServer',
                        lambda address, handler: ThreadingHTTPServer(('127.0.0.1', 0), handler))
    approve = Mock(return_value=True)
    monkeypatch.setattr(messagebox, 'askyesno', approve)
    popen = subprocess.Popen

    def silent_mpv(args, **kwargs):
        if args[0] == os.environ['HANCAST_TEST_MPV']:
            args = [*args, '--vo=null', '--ao=null']
        return popen(args, **kwargs)

    monkeypatch.setattr(subprocess, 'Popen', silent_mpv)

    def phone():
        port = discovery.call_args.args[1]

        def send(action, fields=''):
            c = HTTPConnection('127.0.0.1', port, timeout=5)
            try:
                body = (f'<Envelope><Body><u:{action} xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">'
                        f'<InstanceID>0</InstanceID>{fields}</u:{action}></Body></Envelope>')
                c.request('POST', '/AVTransport/action', body.encode())
                reply = c.getresponse()
                data = reply.read()
                assert reply.status == 200 and b'UPnPError' not in data, data
                return data
            finally:
                c.close()

        for url in clips:
            send('Stop')
            send('SetAVTransportURI', f'<CurrentURI>{url}</CurrentURI><CurrentURIMetaData/>')
            send('Play', '<Speed>1</Speed>')
            deadline = time.monotonic() + 9
            while time.monotonic() < deadline:
                if b'>STOPPED<' in send('GetTransportInfo'):
                    break
                time.sleep(0.1)
            else:
                pytest.fail('未收到片尾停止状态')
            final = send('GetPositionInfo')
            assert b'<RelTime>0:00:02</RelTime>' in final
            assert url.encode() in final
            time.sleep(0.35)  # 留出时间处理播放器 idle 和写入窗口记录

    jobs = []
    with ThreadPoolExecutor(max_workers=1) as pool:
        def tick():
            if not jobs:
                jobs.append(pool.submit(phone))
            if jobs[0].done():
                root.quit()
            else:
                root.after(100, tick)
        root.after(100, tick)
        root.after(28000, root.quit)
        try:
            dlna_trial.run(root, os.environ['HANCAST_TEST_MPV'], log)
        finally:
            root.destroy()
        jobs[0].result()
    approve.assert_called_once()
    records = log.read_text('utf8')
    assert records.count('自然播完') == 2
    assert records.count('片尾后收到新的播放地址') == 1
    assert 'http' not in records and '127.0.0.1' not in records
