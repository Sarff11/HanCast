"""让真实手机协议解析器处理电脑端发送的请求，全程不访问网络。"""
import io
import http.client
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch
import pytest
from mpv_scripts.hancast_xsz import controller


@pytest.fixture(scope='module')
def receiver(tmp_path_factory):
    if not all(shutil.which(t) for t in ['javac', 'java']):
        pytest.skip('需要 JDK')
    a = Path(__file__).parents[2] / 'android-episodes'
    if not a.is_dir() or not any(a.iterdir()):
        pytest.skip('可选手机模块未下载，请在仓库根目录运行 git submodule update --init android-episodes')
    build = tmp_path_factory.mktemp('wire')
    subprocess.run(['javac', '-encoding', 'UTF-8', '-d', str(build), str(a/'src/Wire.java'),
                    str(a/'tests/WireCheck.java')], check=True, capture_output=True, timeout=20)

    def run(packet, number=0):
        return subprocess.run(['java', '-cp', str(build), 'cn.hancast.episodes.WireCheck', str(number)],
                              input=packet, capture_output=True, timeout=10, check=True).stdout
    return run


def packet(number):
    content, headers = controller.make_request('示例 剧场', number)
    sent = bytearray()
    with patch.object(http.client.HTTPConnection, 'send', lambda self, data: sent.extend(data)):
        client = http.client.HTTPConnection('192.168.0.2', controller.PORT)
        client.request('POST', '/avtransport', content, headers)
    assert '示例'.encode() not in sent
    return bytes(sent)


@pytest.mark.parametrize('target', [0, 1, 4, 7])
def test_wire_roundtrip(receiver, target):
    raw = receiver(packet(target), target)
    _, data = raw.split(b'\r\n\r\n', 1)
    assert controller.decode(data, target) == ({'selected': target} if target else {'count': 7})


def test_scope(receiver):
    raw = packet(4)
    for changed in (raw.replace(b'TRACK_NR', b'REL_TIME'), raw.replace(b'<Target>4', b'<Target>0'),
                    raw.replace(b'POST', b'GET'), raw.replace(b'X-HanCast-Series', b'X-Other'), raw[:80]):
        assert receiver(changed) == b'rejected'
    with patch.object(http.client.HTTPConnection, 'request') as call:
        assert controller.control('127.0.0.1', '剧名', 1) == {}
        with pytest.raises(ValueError):
            controller.control('192.168.0.2', '剧名', 1001)
        call.assert_not_called()
