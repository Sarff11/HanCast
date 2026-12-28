from unittest.mock import Mock

import pytest

from mpv_scripts.hancast_xsz.bridge import episode_button, parse_episode, Phone, PACKAGE

SHOW = '示例 剧场'


def screen(current='第03集', nxt='第04集'):
    return f'''<hierarchy><node package="{PACKAGE}" bounds="[0,0][1216,2640]">
    <node package="{PACKAGE}" content-desc="正在投屏中"/>
    <node package="{PACKAGE}" content-desc="退出投屏"/>
    <node package="{PACKAGE}" content-desc="{SHOW}"/>
    <node package="{PACKAGE}" content-desc="选集"/>
    <node package="{PACKAGE}" content-desc="{current}&#10;{current}&#10;..."
        enabled="true" clickable="true" bounds="[417,1647][847,1816]"/>
    <node package="{PACKAGE}" content-desc="{nxt}&#10;{nxt}&#10;..."
        enabled="true" clickable="true" bounds="[871,1647][1216,1816]"/>
    </node></hierarchy>UI hierarchy dumped to: /dev/tty'''


def test_read_episode_and_dynamic_coordinates():
    assert parse_episode('示例 剧场 第03集') == (SHOW, 3)
    assert parse_episode('没有集数的电影') is None
    assert episode_button(screen(), SHOW, 3) == (1043, 1731)
    moved = screen().replace('[871,1647][1216,1816]', '[870,1647][1000,1816]')
    assert episode_button(moved, SHOW, 3) == (935, 1731)


@pytest.mark.parametrize('xml', [
    screen().replace('正在投屏中', '已停止'), screen().replace('退出投屏', ''),
    screen().replace(SHOW, '另一部剧'), screen().replace(PACKAGE, 'other'),
    screen(nxt='第05集'), screen(current='第02集'), screen().replace('clickable="true"', 'clickable="false"'),
    screen().replace('[871,1647][1216,1816]', '[870,100][1040,175]'),
    screen().replace('[871,1647][1216,1816]', '[1208,1647][1216,1816]'),
    screen().replace('</node>', f'<node package="{PACKAGE}" content-desc="第04集" '
                     'bounds="[80,1647][410,1816]" enabled="true" clickable="true"/></node>'),
    'ERROR: could not get idle state',
])
def test_ambiguous_or_wrong_screen_never_tapped(xml):
    assert episode_button(xml, SHOW, 3) is None


def test_phone_checks_foreground_before_returning_a_target():
    for active in (True, False):
        phone = Phone('adb.exe', 'serial')
        phone.foreground = Mock(side_effect=[True, active])
        phone.command = Mock(return_value=screen())
        assert phone.target(SHOW, 3) == ((1043, 1731) if active else None)
        assert not any('tap' in call.args for call in phone.command.call_args_list)


def test_previous_and_current_episode_are_not_confused():
    assert episode_button(screen('第02集', '第03集'), SHOW, 3, 2) == (632, 1731)
    assert episode_button(screen(), SHOW, 3, 3) is None
    assert episode_button(screen(), SHOW, 3, 9) is None


def test_list_requests_read_count_without_changing_the_phone():
    phone = Phone('adb.exe', 'serial')
    phone.foreground = Mock(return_value=True)
    start = screen().replace('</node>', f'<node package="{PACKAGE}" content-desc="更新至第07集" '
                             'clickable="true" enabled="true" bounds="[814,1530][1168,1590]"/></node>')
    phone.command = Mock(return_value=start)
    assert phone.episodes(SHOW, 3) == list(range(1, 8))
    assert phone.episodes('另一部剧', 3) == []
    assert not any('tap' in call.args for call in phone.command.call_args_list)


def test_direct_selection_opens_verified_episode_sheet():
    start = screen().replace('</node>', f'<node package="{PACKAGE}" content-desc="更新至第07集" '
                             'clickable="true" enabled="true" bounds="[814,1530][1168,1590]"/></node>')
    sheet = screen('第06集', '第07集').replace('正在投屏中', '全部剧集')
    phone = Phone('adb.exe', 'serial')
    phone.foreground = Mock(return_value=True)
    phone.command = Mock(side_effect=[start, '', sheet])
    assert phone.target(SHOW, 3, 7, manual=True) == (1043, 1731)
    assert sum('tap' in call.args for call in phone.command.call_args_list) == 1
    phone.command = Mock(return_value=start)
    assert phone.target(SHOW, 3, 8, manual=True) is None
    assert not any('tap' in call.args for call in phone.command.call_args_list)


def test_only_dismiss_our_own_unchanged_sheet():
    sheet = screen('第06集', '第07集').replace('正在投屏中', '全部剧集')
    phone = Phone('adb.exe', 'serial')
    for xml, target, pos, active in [
            (screen(), 4, (1043, 1731), True),
            (sheet, 7, (1043, 1731), False),
            (sheet, 7, (632, 1731), True),
            (sheet, 5, (1043, 1731), True)]:
        phone.foreground = Mock(side_effect=[True, active])
        phone.command = Mock(return_value=xml)
        assert not phone.close_sheet(target, pos)
        assert not any('keyevent' in call.args for call in phone.command.call_args_list)
    phone.foreground = Mock(return_value=True)
    phone.command = Mock(return_value=sheet)
    assert phone.close_sheet(7, (1043, 1731))
    phone.command.assert_called_with('shell', 'input', 'keyevent', 'KEYCODE_BACK')
