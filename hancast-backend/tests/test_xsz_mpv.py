"""在独立 MPV 中检查小柿子菜单。只读写临时文件，不连接手机。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

import pytest

pytestmark = pytest.mark.skipif(
    os.name != 'nt' or not all(os.getenv(k) for k in ('HANCAST_TEST_MPV', 'HANCAST_TEST_FFMPEG')),
    reason='需要 Windows、MPV 和 FFmpeg',
)


def wait_until(check, timeout=4):
    deadline = time.monotonic() + timeout
    while not check():
        if time.monotonic() >= deadline:
            pytest.fail('MPV 没有进入预期状态')
        time.sleep(0.05)


@pytest.fixture
def phone_controls(request):
    return getattr(request, "param", False)


@pytest.fixture
def window(request):
    return getattr(request, "param", False)


@pytest.fixture
def player(tmp_path, phone_controls, window):
    script = tmp_path / 'hancast_xsz'
    script.mkdir()
    if phone_controls:
        (script / 'use-phone-controls').touch()
    source = Path(__file__).parents[1] / 'mpv_scripts/hancast_xsz/main.lua'
    (script / 'remote.lua').write_bytes(source.with_name('remote.lua').read_bytes())
    for extra in source.parent.glob('panel*.lua'):
        (script / extra.name).write_bytes(extra.read_bytes())
    (script / 'queue.lua').write_bytes(source.with_name('queue.lua').read_bytes())
    code = source.read_text('utf8')
    code = code.replace('local python = utils.join_path(base, "Programs/Python/Python311/python.exe")',
                        f'local python = [[{sys.executable}]]')
    (script / 'main.lua').write_text(code, encoding='utf8')
    # 从临时目录启动插件，ADB 只是空文件，切集请求由测试替身记录。
    adb = tmp_path / 'Android/Sdk/platform-tools/adb.exe'
    adb.parent.mkdir(parents=True)
    adb.touch()
    (script / 'bridge.py').write_text(
        "import sys, pathlib\n"
        "with pathlib.Path(__file__).with_name('calls').open('a') as f:\n"
        "    print(*sys.argv[-2:], file=f)\n"
        "print('{\"items\":[1,2,3,4]}')\n", encoding='utf8')
    (script / 'controller.py').write_text(
        "import sys, pathlib, json\n"
        "n=int(sys.argv[-1])\n"
        "with pathlib.Path(__file__).with_name('remote-calls').open('a') as f:\n"
        "    print(n, file=f)\n"
        "print(json.dumps({'selected':n} if n else {'count':7}))\n", encoding='utf8')
    video = str(tmp_path / 'clip.mp4')
    subprocess.run([os.environ['HANCAST_TEST_FFMPEG'], '-filter_complex',
                    'color=c=blue:s=160x90:r=4', '-t', '160', video],
                   capture_output=True, check=True, timeout=15)
    pipe = r'\\.\pipe\hancast_xsz_' + uuid.uuid4().hex
    display = ['--vo=null']
    if window:
        (script/'phone-ip.txt').write_text('192.168.1.10')
        if window == 'delayed':
            (script/'hold-speed.txt').write_text('2.5')
            (script/'controller.py').write_text(
                "import pathlib, sys, json\n"
                "root=pathlib.Path(__file__).parent\n"
                "online=(root/'online').exists()\n"
                "print(json.dumps({'count':55} if online and sys.argv[-1]=='0' else {}))\n",
                encoding='utf8')
        display = ['--geometry=1100x618+12000+12000','--no-border','--no-osc']
    process = subprocess.Popen([
        os.environ['HANCAST_TEST_MPV'], '--no-config', *display, '--ao=null',
        '--idle=yes', '--pause=yes', '--no-terminal', '--script=' + str(script),
        '--title=测试 第02集', '--input-ipc-server=' + pipe, video],
        env={**os.environ, 'LOCALAPPDATA': str(tmp_path)}, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        deadline = time.monotonic() + 5
        while True:
            try:
                connection = open(pipe, 'r+b', buffering=0)
                break
            except OSError:
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
        with connection as io:
            def command(*args):
                io.write((json.dumps(dict(command=args, request_id=9)) + '\n').encode())
                while True:
                    line = io.readline()
                    assert line, 'MPV 已退出'
                    reply = json.loads(line)
                    if reply.get('request_id') == 9:
                        return reply.get('data')
            yield command, video, script
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=4)


@pytest.mark.parametrize('phone_controls', [True], indirect=True)
def test_episode_menu(player):
    command, video, script = player

    def prop(key):
        return command('get_property', key)

    def state():
        return prop('user-data/hancast-xsz') or {}

    def keys(*names):
        for name in names:
            command('keypress', name)
            time.sleep(0.08)

    def choose(index):
        keys('HOME', *(['DOWN'] * (index - 1)), 'ENTER')
        time.sleep(0.25)

    wait_until(lambda: state().get('episode') == 2)
    assert state()['intro'] == state()['outro'] == 0
    assert prop('options/script-opts')['modernz-playlist_mbtn_left_command'] == 'script-binding hancast_xsz/menu'
    keys('F7')
    wait_until(lambda: state().get('status') == 'menu')
    choose(4)
    wait_until(lambda: prop('time-pos') == 90)
    keys('F7')
    choose(6)
    wait_until(lambda: state()['status'] == 'configure-intro')
    choose(2)
    wait_until(lambda: state()['intro'] == 30)
    keys('F7')
    choose(7)
    wait_until(lambda: state()['status'] == 'configure-outro')
    choose(3)
    wait_until(lambda: state()['outro'] == 60)
    settings = json.loads((script / 'skips.json').read_text('utf8'))
    assert settings == {'测试': {'intro': 30, 'outro': 60}}

    keys('F8')
    assert not state()['enabled']
    keys('F7')
    choose(1)
    wait_until(lambda: state()['status'] == 'episodes')
    time.sleep(0.25)
    # 选集菜单的初始焦点在当前集（第 2 集）。
    keys('DOWN', 'DOWN', 'ENTER')
    calls = script / 'calls'
    wait_until(lambda: state()['status'] == 'no-target')
    assert calls.read_text().splitlines() == ['list 0', 'manual 4']
    keys('Shift+F7')
    wait_until(lambda: state()['status'] == 'no-target')
    assert calls.read_text().splitlines()[-1] == 'manual 1'
    keys('Shift+F8')
    wait_until(lambda: state()['status'] == 'no-target')
    assert calls.read_text().splitlines()[-1] == 'manual 3'

    command('stop')
    wait_until(lambda: state()['episode'] == 0)
    assert 'modernz-playlist_mbtn_left_command' not in prop('options/script-opts')
    command('set_property', 'title', '另一部 第03集')
    command('loadfile', video)
    wait_until(lambda: state()['episode'] == 3)
    assert state()['intro'] == state()['outro'] == 0
    command('set_property', 'title', '测试 第03集')
    wait_until(lambda: state()['intro'] == 30)
    keys('F8')
    assert state()['enabled']
    command('set_property', 'pause', False)
    wait_until(lambda: 30 <= prop('time-pos') < 33)
    command('seek', 101, 'absolute+exact')
    wait_until(lambda: state()['status'] == 'waiting')
    command('seek', 70, 'absolute+exact')
    wait_until(lambda: state()['status'] == 'playing')
    time.sleep(1.7)
    assert 'auto 4' not in calls.read_text()
    command('seek', 101, 'absolute+exact')
    wait_until(lambda: 'auto 4' in calls.read_text())
    command('stop')
    # 前后两次加载均为第 3 集，等旧文件有序结束，避免把上一轮状态当成新文件。
    wait_until(lambda: prop('idle-active') and state()['episode'] == 0)
    assert calls.read_text().splitlines().count('auto 4') == 1
    command('set_property', 'pause', True)
    command('loadfile', video)
    wait_until(lambda: state()['episode'] == 3 and not prop('idle-active'))
    keys('F7')
    wait_until(lambda: state().get('status') == 'menu')
    choose(6)
    wait_until(lambda: state()['status'] == 'configure-intro')
    keys('UP', 'ENTER')
    time.sleep(0.25)
    keys('Ctrl+u', '4', '5', 'ENTER')
    wait_until(lambda: state()['intro'] == 45)


@pytest.mark.parametrize('phone_controls', [False, True], indirect=True, ids=['dlna', 'phone'])
def test_screen_off_queue(player, phone_controls):
    """模拟 3 次普通投屏。只准使用在本次播放中收到的集数。"""
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    command, video, script = player

    def prop(key):
        return command('get_property', key)

    def state():
        return prop('user-data/hancast-xsz') or {}

    def cast(part):
        command('loadfile', f'http://127.0.0.1:{server.server_port}/clip.mp4?episode={part}')
        wait_until(lambda: prop('duration') and (prop('path') or '').endswith(str(part)))
        command('set_property', 'title', f'测试 第{part:02d}集')
        wait_until(lambda: state().get('episode') == part)

    def key(name):
        command('keypress', name)
        time.sleep(0.12)

    server = ThreadingHTTPServer(('127.0.0.1', 0),
                                 partial(SimpleHTTPRequestHandler, directory=str(Path(video).parent)))
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        wait_until(lambda: state().get('episode') == 2)
        cast(2)
        if phone_controls:
            key('F7')
            key('UP')
            key('ENTER')
            time.sleep(0.3)
            wait_until(lambda: state().get('status') == 'queue-menu')
            key('UP')
            key('ENTER')
        else:
            assert state().get('dlna_only') is True
        wait_until(lambda: state().get('queued') == 1)
        if not phone_controls:
            # 隔着停止指令的第二次投送，仍应保留同剧列表。
            command('stop')
            time.sleep(1.2)
            cast(4)
            wait_until(lambda: state()['queued'] == 2)
            key('Shift+F7')
            time.sleep(0.3)
            assert state()['episode'] == 4
            assert not (script / 'calls').exists()
            cast(2)
            wait_until(lambda: state()['status'] == 'queue-ready')
            assert state()['queued'] == 2
        for part in (3, 4):
            cast(part)
            wait_until(lambda: state().get('queued') == (part - 1 if phone_controls else 3) and state()['status'] == 'queue-ready')
        key('Shift+F7')
        wait_until(lambda: state().get('episode') == 3 and (prop('path') or '').endswith('3'))
        command('seek', 158.5, 'absolute+exact')
        command('set_property', 'pause', False)
        wait_until(lambda: state().get('episode') == 4 and (prop('path') or '').endswith('4'), 6)
        key('Shift+F8')
        assert not (script / 'calls').exists()
        assert state()['queued'] == 3
        command('set_property', 'title', '其他剧 第01集')
        wait_until(lambda: state()['queued'] == 0)
    finally:
        server.shutdown()
        server.server_close()


def test_phone_module_menu_and_eof(player):
    command, _, script = player

    def state():
        return command('get_property', 'user-data/hancast-xsz') or {}

    def key(name):
        command('keypress', name)
        time.sleep(0.12)

    wait_until(lambda: state().get('episode') == 2)
    key('F7')
    key('UP')
    key('UP')
    key('ENTER')
    time.sleep(0.35)
    for c in '10.0.0.1':
        key(c)
    key('ENTER')
    wait_until(lambda: state().get('phone_count') == 7)
    calls = script / 'remote-calls'
    assert calls.read_text().splitlines() == ['0']
    key('F7')
    key('ENTER')
    time.sleep(0.35)
    key('DOWN')
    key('DOWN')
    key('ENTER')
    wait_until(lambda: state().get('status') == 'phone-selected')
    assert calls.read_text().splitlines() == ['0', '4']
    command('seek', 158.5, 'absolute+exact')
    command('set_property', 'pause', False)
    wait_until(lambda: calls.read_text().splitlines() == ['0', '4', '3'], 6)
    assert not (script / 'calls').exists()


@pytest.mark.parametrize('window', [True], indirect=True)
def test_episode_flyout(player):
    """真实 MPV 图形输出。模拟手机返回 7 集，点击底栏并用键盘选第 4 集。"""
    command, _, script = player

    def prop(key):
        return command('get_property', key)

    def ui():
        return prop('user-data/hancast-menu') or {}

    def press(name):
        command('keypress', name)
        time.sleep(0.14)

    wait_until(lambda: (prop('user-data/hancast-xsz') or {}).get('phone_count') == 7, 8)
    dim = prop('osd-dimensions')
    # 默认 ModernZ 底栏与播放键同行。原来的标题行不再响应选集点击。
    unit = dim['h'] / 720
    x, y = round(dim['w'] - 374 * unit), round(dim['h'] - 32 * unit)
    # 鼠标唤出控制栏时，坐标事件可以早于控制栏显示。
    command('mouse', x, y)
    time.sleep(0.15)
    command('set_property', 'user-data/osc/margins', {'b': 123/720})
    wait_until(lambda: ui().get('hover') == 'picker')
    command('mouse', x, y, 0, 'single')
    wait_until(lambda: ui().get('page') == 'episodes')
    assert ui()['current'] == 2
    assert prop('pause') is True
    for page in ('closed', 'episodes'):
        command('mouse', x, y, 0, 'single')
        wait_until(lambda: ui().get('page') == page)
    press('TAB')
    assert ui()['page'] == 'settings'
    press('ENTER')
    assert ui()['page'] == 'speed'
    assert ui()['rate'] == 2
    press('RIGHT')
    press('RIGHT')
    assert prop('speed') == 1
    press('ENTER')
    assert ui()['page'] == 'settings' and ui()['rate'] == 3
    assert (script/'hold-speed.txt').read_text().strip() == '3'
    press('ESC')
    assert ui()['page'] == 'closed'
    command('keydown', 'LEFT')
    time.sleep(0.45)
    assert prop('speed') == 1
    command('keyup', 'LEFT')
    wait_until(lambda: prop('speed') == 1)
    command('mouse', dim['w'] - 72, round(dim['h'] * 0.864))
    wait_until(lambda: ui().get('hover') == 'quick')
    press('F7')
    pos = prop('time-pos')
    press('RIGHT')
    press('RIGHT')
    assert prop('time-pos') == pos
    press('ENTER')
    wait_until(lambda: (script/'remote-calls').read_text().splitlines() == ['0', '4'])
    assert ui()['page'] == 'closed'
    assert not (script/'calls').exists()


@pytest.mark.parametrize('window', ['delayed'], indirect=True)
def test_flyout_delayed_list_and_disconnect(player):
    """手机投屏页加载缓慢时从本集恢复全剧。断开后不能保留错误的已连接状态。"""
    command, _, script = player

    def prop(key):
        return command('get_property', key)

    def ui():
        return prop('user-data/hancast-menu') or {}

    def state():
        return prop('user-data/hancast-xsz') or {}

    def key(name):
        command('keypress', name)
        time.sleep(0.13)

    wait_until(lambda: state().get('episode') == 2)
    command('set_property', 'title', '长剧测试 第32集')
    wait_until(lambda: state().get('episode') == 32)
    key('F7')
    wait_until(lambda: state().get('status') == 'phone-unavailable', 6)
    assert ui()['visible'] == [32]
    assert ui()['rate'] == 2.5
    (script/'online').touch()
    wait_until(lambda: ui().get('available') == 55, 7)
    assert ui()['focus'] == 'ep32' and 32 in ui()['visible']
    key('HOME')
    pages = ui()['visible']
    while len(pages) < 55:
        key('PGDWN')
        new_page = ui()['visible']
        assert new_page[0] == pages[-1] + 1
        pages += new_page
    assert pages == list(range(1, 56))
    key('END')
    assert ui()['focus'] == 'ep55'
    (script/'online').unlink()
    key('ENTER')
    wait_until(lambda: state().get('phone_count') == 0)
    key('F7')
    wait_until(lambda: ui().get('visible') == [32])
    key('ESC')
    command('keydown', 'RIGHT')
    time.sleep(0.45)
    assert prop('speed') == 1
    command('keyup', 'RIGHT')
    wait_until(lambda: prop('speed') == 1)
    command('set_property', 'title', '普通影片')
    wait_until(lambda: state().get('episode') == 0)
    key('F7')
    assert ui()['page'] == 'speed'
    key('ESC')
    assert ui()['page'] == 'closed'


def test_hold_arrows_restore_speed(player):
    command, video, _ = player

    def prop(key):
        return command('get_property', key)

    wait_until(lambda: (prop('user-data/hancast-xsz') or {}).get('episode') == 2)
    command('seek', 35, 'absolute+exact')
    wait_until(lambda: prop('time-pos') == 35)
    command('set_property', 'speed', 1.25)

    for key, expected in [('LEFT', 30), ('RIGHT', 35)]:
        command('keypress', key)
        wait_until(lambda: prop('time-pos') == expected)
        assert prop('speed') == 1.25

    command('seek', 35, 'absolute+exact')
    wait_until(lambda: prop('time-pos') == 35)
    for key, backwards in [('LEFT', True), ('RIGHT', False)]:
        command('keydown', key)
        time.sleep(0.48)
        position = prop('time-pos')
        assert prop('speed') == 1.25
        assert (position < 35) if backwards else (position > 35)
        command('keyup', key)
        time.sleep(0.15)
        assert prop('speed') == 1.25
        command('seek', 35, 'absolute+exact')
        wait_until(lambda: prop('time-pos') == 35)

    # 按键还在等待长按时切集，松键不得误跳新视频。
    command('keydown', 'LEFT')
    time.sleep(0.05)
    command('loadfile', video)
    wait_until(lambda: prop('time-pos') == 0)
    command('keyup', 'LEFT')
    time.sleep(0.4)
    assert prop('time-pos') == 0 and prop('speed') == 1.25
    command('set_property', 'pause', False)
    command('keydown', 'RIGHT')
    time.sleep(0.35)
    assert prop('speed') == 1.25
    command('set_property', 'pause', True)
    command('keyup', 'RIGHT')
    assert prop('speed') == 1.25
    command('keydown', 'LEFT')
    time.sleep(0.35)
    assert prop('speed') == 1.25
    command('loadfile', video)
    wait_until(lambda: prop('time-pos') == 0)
    command('keyup', 'LEFT')
    assert prop('speed') == 1.25
