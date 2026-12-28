"""核对小柿子当前投屏页，只把可验证的选集按钮位置交回播放器。"""
import json
import os
import re
import subprocess
import sys
import time
from xml.etree import ElementTree as ET

PACKAGE = 'com.zxbyrk.xszi.xszd'


def parse_episode(title):
    match = re.fullmatch(r'(.+?)\s*第\s*(\d{1,4})\s*集', title.strip())
    if match and match[1].strip() and int(match[2]) > 0:
        return match[1].strip(), int(match[2])


def controls(xml):
    labels, rows, more = set(), {}, []
    start, end = xml.find('<hierarchy'), xml.rfind('</hierarchy>')
    if start < 0 or end < start:
        return labels, rows, more
    try:
        root = ET.fromstring(xml[start:end + len('</hierarchy>')])
    except ET.ParseError:
        return labels, rows, more
    for node in root.iter('node'):
        if node.get('package') != PACKAGE:
            continue
        label = (node.get('text', '') or node.get('content-desc', '')).strip().splitlines()
        if not label:
            continue
        text = label[0].strip()
        labels.add(text)
        if node.get('clickable') != 'true' or node.get('enabled') != 'true':
            continue
        bounds = re.fullmatch(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', node.get('bounds', ''))
        if not bounds:
            continue
        rect = tuple(map(int, bounds.groups()))
        part = re.fullmatch(r'第(\d{1,4})集', text)
        total = re.fullmatch(r'(?:更新至|全|共)第?(\d{1,4})集', text)
        if part:
            rows.setdefault(int(part[1]), []).append(rect)
        elif total and 0 < int(total[1]) <= 1000:
            more.append((int(total[1]), rect))
    return labels, rows, more


def center(rect):
    a, b, c, d = rect
    if d - b >= 20 and c - a >= (d - b) / 2:
        return (a + c) // 2, (b + d) // 2


def cast_page(labels, show):
    return {show, '正在投屏中', '退出投屏', '选集'} <= labels


def episode_button(xml, show, number, target=None):
    labels, rows, _ = controls(xml)
    target = number + 1 if target is None else target
    if not cast_page(labels, show) or target <= 0 or target == number:
        return None
    if len(rows.get(number, [])) != 1 or len(rows.get(target, [])) != 1:
        return None
    x1, y1, x2, y2 = rows[number][0]
    a, b, c, d = rows[target][0]
    if (y1, y2) != (b, d) or x2 <= x1:
        return None
    if (target > number and a < x2) or (target < number and c > x1):
        return None
    return center(rows[target][0])


def run_adb(exe, *args):
    proc = subprocess.run([exe, *args], capture_output=True, check=True, timeout=10,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    return proc.stdout.decode('utf-8', errors='replace')


class Phone:
    def __init__(self, adb, serial):
        self.adb = adb
        self.serial = serial
        self.opened_sheet = False

    def command(self, *args):
        return run_adb(self.adb, '-s', self.serial, *args)

    def foreground(self):
        for section in ('windows', 'displays'):
            data = self.command('shell', 'dumpsys', 'window', section)
            if 'mCurrentFocus=' in data:
                return bool(re.search(r'mCurrentFocus=.*?\bu\d+\s+' + re.escape(PACKAGE) + '/', data))
        return False

    def read(self):
        return self.command('exec-out', 'uiautomator', 'dump', '/dev/tty')

    def episodes(self, show, number):
        if not self.foreground():
            return []
        labels, rows, more = controls(self.read())
        if not cast_page(labels, show) or len(rows.get(number, [])) != 1:
            return []
        if len(more) == 1 and more[0][0] >= number:
            return list(range(1, more[0][0] + 1))
        return sorted(k for k, v in rows.items() if len(v) == 1)

    def target(self, show, number, target=None, manual=False):
        if not self.foreground():
            return None
        xml = self.read()
        pos = episode_button(xml, show, number, target)
        if pos:
            return pos if self.foreground() else None
        # 自动续播只点已显示的下一集。手动选集才允许展开和滚动全部剧集。
        if not manual or not target or target == number:
            return None
        labels, rows, more = controls(xml)
        if not cast_page(labels, show) or len(rows.get(number, [])) != 1 or len(more) != 1:
            return None
        total, button = more[0]
        pos = center(button)
        if not pos or not 1 <= target <= total or not self.foreground():
            return None
        self.command('shell', 'input', 'tap', *map(str, pos))
        self.opened_sheet = True
        return self.sheet_target(target)

    def close_sheet(self, target, pos):
        # 部分版本选中后不会收起面板，只在原按钮和面板仍在原处时返回。
        if not self.foreground():
            return False
        labels, rows, _ = controls(self.read())
        if ('全部剧集' not in labels or len(rows.get(target, [])) != 1
                or center(rows[target][0]) != pos or not self.foreground()):
            return False
        self.command('shell', 'input', 'keyevent', 'KEYCODE_BACK')
        return True

    def sheet_target(self, target):
        previous = None
        for _ in range(8):
            time.sleep(0.35)
            if not self.foreground():
                return None
            labels, rows, _ = controls(self.read())
            if '全部剧集' not in labels or not rows or any(len(v) != 1 for v in rows.values()):
                return None
            if target in rows:
                pos = center(rows[target][0])
                return pos if pos and self.foreground() else None
            # 只在已验证的选集列表内滚动。布局不明或到达边界就停止。
            extent = min(rows), max(rows)
            if previous == extent or extent[0] <= target <= extent[1]:
                return None
            previous = extent
            first = center(rows[extent[0]][0])
            last = center(rows[extent[1]][0])
            if not first or not last or abs(first[1] - last[1]) < 150 or not self.foreground():
                return None
            x, y = first
            z = last[1]
            if target > extent[1]:
                y, z = z, y
            self.command('shell', 'input', 'swipe', str(x), str(y), str(x), str(z), '350')


def resolve(adb, title, action='auto', destination='0', expected_serial='', x='', y=''):
    episode = parse_episode(title)
    if not episode or not os.path.isfile(adb):
        return {}
    devices = [line.split() for line in run_adb(adb, 'devices').splitlines() if '\t' in line]
    if len(devices) != 1 or devices[0][1:] != ['device']:
        return {}
    serial = devices[0][0]
    phone = Phone(adb, serial)
    if action == 'close-sheet':
        if serial == expected_serial:
            return dict(closed=phone.close_sheet(int(destination), (int(x), int(y))))
        return {}
    if action not in ('list', 'manual', 'auto'):
        return {}
    if action == 'list':
        return dict(items=phone.episodes(*episode))
    target = episode[1] + 1 if action == 'auto' else int(destination)
    pos = phone.target(*episode, target, manual=action == 'manual')
    if pos:
        return dict(serial=serial, x=pos[0], y=pos[1], episode=target, sheet=phone.opened_sheet)
    return {}


if __name__ == '__main__':
    try:
        print(json.dumps(resolve(*sys.argv[1:])))
    except (OSError, subprocess.SubprocessError, ValueError):
        print('{}')
