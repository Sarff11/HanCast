"""小柿子局域网选集桥接。

小柿子模块在手机上提供一个很小的 AVTransport HTTP 接口。这里复用同一
协议，让 VLC 后端也能读取总集数、请求指定集数，并在自然结束时请求下一集。
整个流程只使用用户配置的手机局域网地址，不依赖 ADB 或 USB。
"""

from __future__ import annotations

import ipaddress
import logging
import os
import re
import threading
from pathlib import Path
from typing import Callable, Optional

from .xsz_controller import control

logger = logging.getLogger("hancast.xsz")

EPISODE_RE = re.compile(r"^(.+?)\s*第\s*(\d{1,4})\s*集$")


def parse_episode(title: str) -> tuple[str, int] | None:
    match = EPISODE_RE.fullmatch(str(title or "").strip())
    if not match or not match[1].strip():
        return None
    number = int(match[2])
    return (match[1].strip(), number) if number > 0 else None


def _default_phone_ip_file() -> Optional[Path]:
    if getattr(__import__("sys"), "frozen", False):
        root = Path.cwd()
    else:
        root = Path(__file__).resolve().parents[2]
    candidate = root / "mpv" / "portable_config" / "scripts" / "hancast_xsz" / "phone-ip.txt"
    return candidate if candidate.is_file() else None


def _valid_ip(value: str) -> str:
    try:
        ip = ipaddress.IPv4Address(str(value).strip())
    except ipaddress.AddressValueError:
        return ""
    if ip.is_private:
        return str(ip)
    return ""


class XiaoshiziController:
    """将当前 DLNA 标题映射为小柿子选集队列。"""

    def __init__(self, config, emit_event: Callable[[str, dict], None], enabled: bool = False):
        self.config = config
        self.emit_event = emit_event
        self.enabled = bool(enabled)
        self._lock = threading.RLock()
        self._querying = False
        self._generation = 0
        self._pending_target: Optional[int] = None
        self.show: Optional[str] = None
        self.current = 0
        self.total = 0
        self.auto_play = bool(config.get("xsz_auto_play", True))
        self.phone_ip = self._read_phone_ip()

    def _read_phone_ip(self) -> str:
        configured = _valid_ip(os.environ.get("HANCAST_XSZ_PHONE_IP", ""))
        if configured:
            return configured
        configured = _valid_ip(self.config.get("xsz_phone_ip", ""))
        if configured:
            return configured
        path = _default_phone_ip_file()
        if path:
            try:
                return _valid_ip(path.read_text(encoding="utf-8").strip())
            except OSError:
                pass
        return ""

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self.enabled = bool(enabled)
            if not self.enabled:
                self._pending_target = None

    def _items(self) -> list[dict]:
        return [
            {"episode": number, "title": f"{self.show} 第{number}集"}
            for number in range(1, self.total + 1)
        ] if self.show and self.total else []

    def _emit_queue(self, *, error: str = "") -> None:
        if not self.show:
            return
        self.emit_event("xsz_queue_changed", {
            "show": self.show,
            "current": self.current,
            "total": self.total,
            "items": self._items(),
            "auto_play": self.auto_play,
            "phone_ip": bool(self.phone_ip),
            "pending": self._pending_target,
            "error": error,
        })

    def on_title(self, title: str) -> None:
        if not self.enabled:
            return
        parsed = parse_episode(title)
        if not parsed:
            return
        show, current = parsed
        with self._lock:
            changed = show != self.show
            self.show, self.current = show, current
            if changed:
                self.total = 0
                self._generation += 1
            generation = self._generation
            self._pending_target = None
            self._emit_queue()
            if self.phone_ip and (changed or self.total < current):
                self._refresh_async(show, generation)

    def _refresh_async(self, show: str, generation: int) -> None:
        if self._querying:
            return
        self._querying = True

        def worker() -> None:
            try:
                reply = control(self.phone_ip, show, 0) if self.phone_ip else {}
                count = int(reply.get("count", 0) or 0)
                with self._lock:
                    if generation != self._generation or show != self.show:
                        return
                    if 0 < count <= 1000:
                        self.total = count
                        self._emit_queue()
                    elif not self.total:
                        self._emit_queue(error="phone-unavailable")
            except Exception:
                logger.exception("读取小柿子剧集数量失败")
                with self._lock:
                    if generation == self._generation and not self.total:
                        self._emit_queue(error="phone-unavailable")
            finally:
                self._querying = False

        threading.Thread(target=worker, name="xsz-count", daemon=True).start()

    def refresh(self) -> dict:
        with self._lock:
            show, generation = self.show, self._generation
        if not show:
            return {"count": 0, "error": "no-series"}
        reply = control(self.phone_ip, show, 0) if self.phone_ip else {}
        count = int(reply.get("count", 0) or 0)
        with self._lock:
            if generation == self._generation and show == self.show and 0 < count <= 1000:
                self.total = count
                self._emit_queue()
        return {"count": count, "show": show}

    def _select_sync(self, target: int, automatic: bool) -> dict:
        with self._lock:
            show = self.show
            current = self.current
            total = self.total
            if not show or target <= 0 or (total and target > total):
                return {"selected": False, "error": "invalid-episode"}
            if target == current:
                return {"selected": True, "episode": target}
            self._pending_target = target
            self._emit_queue()
        reply = control(self.phone_ip, show, target) if self.phone_ip else {}
        if reply.get("selected") == target:
            return {"selected": True, "episode": target, "automatic": automatic}
        with self._lock:
            if self._pending_target == target:
                self._pending_target = None
                self._emit_queue(error="phone-unavailable")
        return {"selected": False, "error": "phone-unavailable"}

    def select(self, target: int) -> dict:
        return self._select_sync(int(target), False)

    def on_eof(self) -> None:
        with self._lock:
            if not self.enabled or not self.auto_play or not self.show:
                return
            target = self.current + 1
            if self.total and target > self.total:
                return
        threading.Thread(
            target=self._select_sync,
            args=(target, True),
            name="xsz-autoplay",
            daemon=True,
        ).start()

    def set_auto_play(self, enabled: bool) -> dict:
        with self._lock:
            self.auto_play = bool(enabled)
            self.config.set("xsz_auto_play", self.auto_play)
            self.config.save()
            self._emit_queue()
            return {"auto_play": self.auto_play}

    def state(self) -> dict:
        with self._lock:
            return {
                "show": self.show,
                "current": self.current,
                "total": self.total,
                "items": self._items(),
                "auto_play": self.auto_play,
                "phone_ip": bool(self.phone_ip),
                "pending": self._pending_target,
            }
