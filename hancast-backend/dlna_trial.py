"""独立 DLNA 接收测试。只记控制动作和顺序，不写手机信息、地址或片名。"""
import argparse
import logging
import queue
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

from lxml import etree

from hancast_sidecar.protocol.dlna import DLNAProtocol
from hancast_sidecar.protocol.server import DLNAServer
from hancast_sidecar.renderer.mpv import MPVRenderer
from hancast_sidecar.ssdp import SSDPService

NAME = 'HanCast 连播测试'
LOG = Path(__file__).with_suffix('.log')


class SessionGuard:
    """首次投屏必须在本机同意，本次运行只接收该手机。"""

    def __init__(self, ask):
        self.ask = ask
        self.phone = None
        self.lock = threading.Lock()

    def check(self, ip):
        with self.lock:
            if ip and self.phone is None and self.ask(ip):
                self.phone = ip
            return 'trusted' if ip and self.phone == ip else 'blacklisted'


class TrialProtocol(DLNAProtocol):
    def __init__(self, report):
        super().__init__()
        self.report = report
        self.finished = False
        self.review_at = None
        self.queries = set()
        self.last_uri = ''
        self.phone = None

    def add_subscribe(self, service, url, timeout=1800):
        result = super().add_subscribe(service, url, timeout)
        if service == 'AVTransport':
            self.report('收到播放状态订阅请求')
        return result

    def call(self, rawbody, caller_ip=None):
        reply = super().call(rawbody, caller_ip)
        action = etree.QName(etree.fromstring(reply)[0][0]).localname
        with self.playback_lock:
            if action == 'SetAVTransportURIResponse' and self._has_active_cast:
                uri = self.get_state_url()
                if self.finished and uri != self.last_uri and caller_ip == self.phone:
                    self.report('片尾后收到新的播放地址')
                elif self.finished and uri == self.last_uri:
                    self.report('片尾后再次收到原播放地址')
                else:
                    self.report('收到播放地址')
                self.phone = caller_ip
                self.last_uri = uri
                self.finished = False
                self.review_at = None
                self.queries.clear()
            elif caller_ip == self.phone:
                if action == 'SetNextAVTransportURIResponse':
                    self.report('收到预送的下一集' if self._next_media else '手机取消了预送')
                elif action == 'StopResponse':
                    self.report('收到停止指令')
                elif action == 'PlayResponse':
                    self.report('收到播放指令')
                elif action in ('GetPositionInfoResponse', 'GetTransportInfoResponse'):
                    if action not in self.queries:
                        self.queries.add(action)
                        kind = '进度' if action == 'GetPositionInfoResponse' else '播放状态'
                        self.report(('片尾后' if self.finished else '本集') + '收到' + kind + '查询')
        return reply

    def set_state_eof(self):
        with self.playback_lock:
            if self._has_active_cast:
                self.finished = not self._next_media
                self.queries.clear()
                if self.finished:
                    self.review_at = time.monotonic() + 15
                    self.report('自然播完，未收到预送地址。请等 15 秒，先不要点下一集')
                else:
                    self.last_uri = self._next_media[0]
                    self.report('自然播完，正在播放预送的下一集')
            super().set_state_eof()

    def review_end(self):
        with self.playback_lock:
            if self.review_at is None or time.monotonic() < self.review_at:
                return
            self.review_at = None
            check = '有片尾查询' if self.queries else '没有片尾查询'
            self.report(f'已等 15 秒，{check}，未收到新地址。现在可以手动选集')

    def set_state_transport_error(self):
        self.report('播放器加载失败')
        super().set_state_transport_error()


def run(root, mpv, log_path=LOG):
    import tkinter as tk
    from tkinter import messagebox, ttk

    root.title(NAME)
    root.resizable(True, True)
    root.minsize(470, 310)
    frame = ttk.Frame(root, padding=18)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text=NAME, font=('Microsoft YaHei UI', 15, 'bold')).pack(anchor='w')
    ttk.Label(frame, text='在小柿子的投屏列表选择上面的名称，电脑弹窗时确认连接。').pack(anchor='w', pady=(6, 10))
    status = tk.StringVar(value='正在启动播放器…')
    ttk.Label(frame, textvariable=status, foreground='#126449').pack(anchor='w')
    history = tk.Listbox(frame, height=9, width=63, font=('Microsoft YaHei UI', 10),
                         borderwidth=0, highlightthickness=0, activestyle='none')
    history.pack(fill='both', expand=True, pady=10)
    ttk.Button(frame, text='结束测试', command=root.quit).pack(side='right')
    root.protocol('WM_DELETE_WINDOW', root.quit)
    root.update_idletasks()

    messages = queue.Queue()
    protocol = TrialProtocol(messages.put)
    renderer = MPVRenderer(path=str(mpv), isolated=True)
    usn = 'uuid:' + str(uuid.uuid4())
    server = DLNAServer(NAME, usn, '127.0.0.1', port=0)
    server.set_command_handler(SimpleNamespace(protocol=protocol))
    protocol.set_renderer(renderer)

    def approve(ip):
        event = threading.Event()
        result = []

        def prompt():
            result.append(messagebox.askyesno(
                NAME, f'允许来自 {ip} 的手机投屏到此电脑吗？\n仅本次测试有效。', parent=root))
            event.set()

        root.after(0, prompt)
        return event.wait(25) and result[0]

    protocol.set_device_guard(SessionGuard(approve))
    discovery = None
    with log_path.open('a', encoding='utf-8') as log:
        def update():
            protocol.review_end()
            while not messages.empty():
                line = time.strftime('%H:%M:%S  ') + messages.get_nowait()
                history.insert('end', line)
                history.see('end')
                print(line, file=log, flush=True)
            state = protocol.get_state_transport_state()
            if protocol.get_state_transport_status() == 'ERROR_OCCURRED':
                status.set('加载失败，请从手机重新投屏')
            elif state == 'PLAYING':
                status.set(f'播放中    {protocol.get_state_position()} / {protocol.get_state_duration()}')
            elif state == 'PAUSED_PLAYBACK':
                status.set('已暂停')
            elif protocol.finished:
                status.set('本集已结束，等待手机发送下一集')
            else:
                status.set('正在等待投屏')
            root.after(250, update)

        try:
            renderer.start()
            deadline = time.monotonic() + 7
            while not renderer.ipc_once_connected:
                if time.monotonic() >= deadline:
                    raise RuntimeError('无法连接 MPV 播放器')
                time.sleep(0.05)
            protocol.start()
            server.start()
            discovery = SSDPService(NAME, server.get_port(), usn)
            discovery.start()
            if not discovery._ssdp_thread.is_alive():
                raise RuntimeError('未能启动局域网发现，请检查网络连接后重试')
            messages.put('测试已启动，等待手机投屏')
            update()
            root.mainloop()
        finally:
            if discovery is not None:
                discovery.stop()
            server.stop()
            protocol.stop_event_thread()
            renderer.stop()
            print(time.strftime('%H:%M:%S  ') + '测试结束', file=log)


if __name__ == '__main__':
    import tkinter as tk
    from tkinter import messagebox

    parser = argparse.ArgumentParser()
    parser.add_argument('--mpv', required=True, type=Path)
    args = parser.parse_args()
    # 不打开日常版的详细日志，避免将远程播放地址写入本机记录。
    logging.disable(logging.CRITICAL)
    window = tk.Tk()
    try:
        if not args.mpv.is_file():
            raise FileNotFoundError('找不到指定的 MPV 播放器')
        run(window, args.mpv.resolve())
    except Exception as exc:
        messagebox.showerror(NAME, f'无法启动或继续测试。\n{exc}', parent=window)
    finally:
        window.destroy()
