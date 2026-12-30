"""VLC 渲染器

通过 VLC 的本机 HTTP 控制接口实现 HanCast 所需的基本播放能力。
控制接口只绑定 127.0.0.1，并使用随机密码，不对局域网暴露。
"""

from __future__ import annotations

import base64
import os
import random
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .base import Renderer

import logging

logger = logging.getLogger("hancast.vlc")


def _seconds(value) -> float:
    """把 DLNA 的时间值转换成秒。"""
    if value is None:
        return 0.0
    text = str(value).strip()
    try:
        if ":" not in text:
            return max(0.0, float(text))
        parts = [float(part) for part in text.split(":")]
        if len(parts) == 3:
            return max(0.0, parts[0] * 3600 + parts[1] * 60 + parts[2])
        if len(parts) == 2:
            return max(0.0, parts[0] * 60 + parts[1])
    except (TypeError, ValueError):
        pass
    return 0.0


def _clock(seconds: float) -> str:
    seconds = max(0, int(seconds or 0))
    return f"{seconds // 3600}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class VLCRenderer(Renderer):
    """使用 VLC HTTP 接口的媒体渲染器。"""

    def __init__(self, path="vlc"):
        super().__init__()
        self.path = path
        self.proc = None
        self.title = "HanCast"
        self.pause = False
        self.playing = False
        self._has_media = False
        self._last_state = None
        self._stopping = False
        self._http_thread = None
        self._poll_thread = None
        self._http_running = False
        self._http_ready = threading.Event()
        self._request_lock = threading.Lock()
        self._port = _free_port()
        self._password = f"hancast-{random.getrandbits(64):016x}"
        self._base_url = f"http://127.0.0.1:{self._port}/requests/"
        token = base64.b64encode(f":{self._password}".encode()).decode()
        self._auth = f"Basic {token}"
        self._last_volume = 100

    # ── VLC HTTP ──

    def _request(self, path: str, timeout: float = 2.0):
        url = self._base_url + path
        request = urllib.request.Request(url, headers={"Authorization": self._auth})
        try:
            with self._request_lock:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return response.read()
        except (OSError, urllib.error.URLError, ValueError) as exc:
            logger.debug("VLC HTTP 请求失败 %s: %s", path.split("?", 1)[0], exc)
            return None

    def _command(self, command: str, **params):
        query = {"command": command}
        query.update({key: str(value) for key, value in params.items()})
        return self._request("status.xml?" + urllib.parse.urlencode(query))

    def _status(self):
        raw = self._request("status.xml")
        if not raw:
            return None
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            return None
        return {child.tag: (child.text or "") for child in root}

    def _wait_http(self, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout
        while self.running and time.monotonic() < deadline:
            if self._status() is not None:
                self._http_ready.set()
                return True
            time.sleep(0.05)
        return False

    # ── 媒体控制 ──

    def set_media_stop(self):
        self._command("pl_stop")
        self._has_media = False
        self.playing = False

    def set_media_pause(self):
        self._toggle_pause(want_pause=True)
        self.set_media_text("Pause")

    def set_media_resume(self):
        self._toggle_pause(want_pause=False)
        self.set_media_text("Resume")

    def _toggle_pause(self, *, want_pause: bool):
        """按 VLC 当前状态切换暂停，避免轮询尚未更新时方向反转。"""
        status = self._status()
        current = status is not None and status.get("state") == "paused"
        if current != want_pause:
            self._command("pl_pause")
        self.pause = want_pause

    def set_media_volume(self, data):
        value = max(0, min(100, int(float(data))))
        self._last_volume = value or self._last_volume
        self._command("volume", val=round(value * 256 / 100))
        self.set_media_text(f"Volume: {value}")

    def set_media_mute(self, data):
        if data:
            self._command("volume", val=0)
        else:
            self._command("volume", val=round(self._last_volume * 256 / 100))
        self.set_media_text(f"Mute: {bool(data)}")

    def set_media_url(self, url, start="0", *, recast_source=False):
        # VLC HTTP 的 in_play 会清空旧条目并立即开始新媒体。
        if not self._command("in_play", input=url):
            return False
        self._has_media = True
        self.playing = True
        self.pause = False
        seconds = _seconds(start)
        if seconds > 0:
            # 网络流需要等到当前条目建立后再跳转，轮询线程也会再次校正。
            threading.Thread(
                target=self._seek_after_load,
                args=(seconds,),
                daemon=True,
            ).start()
        return True

    def _seek_after_load(self, seconds: float):
        deadline = time.monotonic() + 8
        while self.running and time.monotonic() < deadline:
            status = self._status()
            if status and float(status.get("length") or 0) > 0:
                self._command("seek", val=seconds)
                return
            time.sleep(0.1)

    def get_recast_duration(self, url):
        return None

    def audio_add(self, url: str):
        self._command("in_enqueue", input=url)

    def set_media_http_headers(self, headers: dict):
        if headers:
            logger.warning("VLC 后端暂不支持为现有条目设置 HTTP 请求头")

    def set_media_title(self, data):
        self.title = str(data or "HanCast")

    def set_media_position(self, data):
        self._command("seek", val=_seconds(data))

    def set_media_sub_file(self, data):
        logger.warning("VLC 后端暂不支持通过 DLNA 动态加载字幕")

    def set_media_sub_show(self, data: bool):
        self._command("subtitle_track", val=1 if data else 0)

    def set_media_text(self, data: str, duration: int = 1000):
        # VLC HTTP 接口没有安全的本机 OSD 命令，状态控制不受影响。
        return None

    def set_media_speed(self, data: float = 1):
        self._command("rate", val=max(0.05, float(data)))

    # ── 状态回读 ──

    def _poll_state(self):
        while self._http_running and self.running:
            status = self._status()
            if status:
                state = status.get("state", "")
                if state == "playing":
                    self.playing = True
                    self.pause = False
                    if self._last_state != state:
                        self.set_state_play()
                elif state == "paused":
                    self.pause = True
                    if self._last_state != state:
                        self.set_state_pause()
                elif state == "stopped":
                    was_active = self._last_state in {"playing", "paused"}
                    self.playing = False
                    self.pause = False
                    if was_active and self._has_media:
                        self.set_state_eof()
                    self._has_media = False

                if state in {"playing", "paused"}:
                    self._has_media = True
                self._last_state = state

                try:
                    position = float(status.get("time") or 0)
                    duration = float(status.get("length") or 0)
                    volume = float(status.get("volume") or 0)
                    rate = float(status.get("rate") or 1)
                    self.set_state_position(_clock(position))
                    self.set_state_duration(_clock(duration))
                    self.set_state_volume(round(max(0, min(100, volume * 100 / 256))))
                    self.set_state_speed(rate)
                except (TypeError, ValueError):
                    pass
            time.sleep(0.25)

    # ── 生命周期 ──

    def _start_vlc(self):
        params = [
            self.path,
            "--intf", "dummy",
            "--extraintf", "http",
            "--http-host", "127.0.0.1",
            "--http-port", str(self._port),
            "--http-password", self._password,
            "--no-video-title-show",
            "--no-playlist-autostart",
            "--no-one-instance",
        ]
        try:
            self.proc = subprocess.Popen(
                params,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except Exception:
            logger.exception("VLC 启动失败")
            return
        if not self._wait_http():
            logger.error("VLC HTTP 接口未就绪")
            return
        self._command("volume", val=256)
        self._http_running = True
        self._poll_thread = threading.Thread(target=self._poll_state, daemon=True)
        self._poll_thread.start()
        while self.running and not self._stopping and self.proc.poll() is None:
            time.sleep(0.2)

    def start(self):
        super().start()
        self._stopping = False
        self._http_thread = threading.Thread(target=self._start_vlc, daemon=True)
        self._http_thread.start()

    def stop(self):
        self._stopping = True
        super().stop()
        self._http_running = False
        self._command("quit")
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    self.proc.kill()
                except OSError:
                    pass
        for thread in (self._http_thread, self._poll_thread):
            if thread and thread.is_alive():
                thread.join(timeout=2)

    def shutdown(self):
        self.stop()
