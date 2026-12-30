from types import SimpleNamespace

import hancast_sidecar.xsz as xsz


class FakeConfig:
    def __init__(self):
        self.values = {}

    def get(self, key, default=None):
        return self.values.get(key, default)

    def set(self, key, value):
        self.values[key] = value

    def save(self):
        return None


def test_parse_episode_accepts_standard_title():
    assert xsz.parse_episode("长相思 第 12 集") == ("长相思", 12)
    assert xsz.parse_episode("长相思") is None


def test_refresh_and_manual_select(monkeypatch):
    calls = []

    def fake_control(host, show, target):
        calls.append((host, show, target))
        return {"count": 4} if target == 0 else {"selected": target}

    monkeypatch.setattr(xsz, "control", fake_control)
    events = []
    bridge = xsz.XiaoshiziController(FakeConfig(), lambda name, data: events.append((name, data)), enabled=True)
    bridge.phone_ip = "192.168.10.4"
    bridge.on_title("长相思 第1集")
    bridge._querying = True  # keep the async refresh out of this deterministic test
    assert bridge.refresh() == {"count": 4, "show": "长相思"}
    result = bridge.select(3)
    assert result["selected"] is True
    assert calls[-1] == ("192.168.10.4", "长相思", 3)
    queue = [data for name, data in events if name == "xsz_queue_changed"][-1]
    assert queue["total"] == 4
    assert queue["items"][-1]["episode"] == 4


def test_eof_requests_next_episode_when_enabled(monkeypatch):
    selected = []
    monkeypatch.setattr(xsz, "control", lambda host, show, target: selected.append(target) or {"selected": target})
    bridge = xsz.XiaoshiziController(FakeConfig(), lambda *_: None, enabled=True)
    bridge.phone_ip = "192.168.10.4"
    bridge.show, bridge.current, bridge.total = "长相思", 2, 4
    bridge.on_eof()
    for _ in range(20):
        if selected:
            break
        import time
        time.sleep(0.01)
    assert selected == [3]
