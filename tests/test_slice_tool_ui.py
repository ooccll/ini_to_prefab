import json
import time

import pytest

from ini_to_prefab import slice_tool_ui as ui


@pytest.fixture
def backend(monkeypatch):
    result = {
        'kind': 'ini-cocos-slices', 'iniCount': 2, 'referenceCount': 3, 'unchanged': 1, 'appliedFrames': 0,
        'changes': [{
            'image': 'ui/Image/Common/Panel.UITex', 'target': 'Common/Panel.plist.meta', 'frame': 7,
            'name': 'frame07.png', 'before': [0, 0, 0, 0], 'after': [3, 3, 0, 0],
            'sources': [{'ini': '菜单.ini', 'section': '标题', 'imageType': 11}]
        }],
        'matching': [{
            'image': 'ui/Image/Common/Panel.UITex', 'target': 'Common/Panel.plist.meta', 'frame': 8,
            'name': 'frame08.png', 'before': [3, 3, 5, 5], 'after': [3, 3, 5, 5],
            'sources': [{'ini': '菜单.ini', 'section': '九宫背景', 'imageType': 10}]
        }],
        'warnings': [{'message': '找不到目标资源', 'ini': '其他.ini', 'section': '按钮'}],
    }
    calls = []

    def scan(ini, cocos, *, client_root=None, log=None):
        calls.append(('scan', ini, cocos, client_root))
        return result

    def apply(plan, *, log=None):
        calls.append(('apply',))
        plan['appliedFrames'] = 1
        return 1

    monkeypatch.setattr(ui.slice_tool, 'scan', scan)
    monkeypatch.setattr(ui.slice_tool, 'apply', apply)
    monkeypatch.setattr(ui.slice_tool, 'report', lambda plan: dict(plan))
    return calls


def test_cli_previews_by_default_and_can_apply_with_report(backend, tmp_path, capsys):
    result = tmp_path / '预览.json'
    args = ['--ini-dir', '界面', '--cocos-dir', 'assets', '--client-root', 'client', '--report', str(result)]
    assert ui.main(args) == 0
    assert [call[0] for call in backend] == ['scan']
    assert list(map(str, backend[0][1:])) == ['界面', 'assets', 'client']
    output = capsys.readouterr().out
    assert '菜单.ini [标题]' in output
    assert '已符合帧' in output and '菜单.ini [九宫背景]' in output
    report = json.loads(result.read_text(encoding='utf-8'))
    assert report['appliedFrames'] == 0
    assert [frame['name'] for frame in report['matching']] == ['frame08.png']
    assert ui.main([*args, '--apply']) == 0
    assert [call[0] for call in backend] == ['scan', 'scan', 'apply']
    assert json.loads(result.read_text(encoding='utf-8'))['appliedFrames'] == 1


def test_report_cannot_overwrite_cocos_asset(backend, tmp_path):
    asset = tmp_path / 'Panel.json'
    original = b'[{"name":"Panel","frame":0}]'
    asset.write_bytes(original)
    assert ui.main(['--ini-dir', 'ini', '--cocos-dir', 'assets', '--apply', '--report', str(asset)]) == 1
    assert asset.read_bytes() == original
    assert backend == []


def test_apply_recovers_before_rescanning_and_writing(backend, monkeypatch, tmp_path):
    scanner = ui.slice_tool.scan
    pending = True

    def scan(*args, **kwargs):
        plan = scanner(*args, **kwargs)
        plan['recoveryPending'] = pending
        return plan

    def recover(plan):
        nonlocal pending
        assert plan['recoveryPending']
        backend.append(('recover',))
        pending = False

    monkeypatch.setattr(ui.slice_tool, 'scan', scan)
    monkeypatch.setattr(ui.slice_tool, 'recover', recover)
    output = tmp_path / 'recovered.json'
    assert ui.main(['--ini-dir', '.', '--cocos-dir', '.', '--apply', '--report', str(output)]) == 0
    assert [call[0] for call in backend] == ['scan', 'recover', 'scan', 'apply']
    assert not json.loads(output.read_text(encoding='utf-8'))['recoveryPending']


def test_gui_requires_fresh_preview_after_directory_edit(backend):
    tk = pytest.importorskip('tkinter')
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f'Tk display is unavailable: {exc}')
    root.withdraw()
    try:
        window = ui.SliceWindow(root)
        window.ini_dir.set('界面')
        window.cocos_dir.set('assets')
        window.scan()
        deadline = time.monotonic() + 3
        while window.running and time.monotonic() < deadline:
            root.update()
            time.sleep(.01)
        assert not window.running
        assert window.apply_button.instate(['!disabled'])
        window.filters['matching'].invoke()
        root.update()
        assert 'frame08.png' in window.tree.item('0', 'values')
        assert '菜单.ini [九宫背景]' in window.detail.get('1.0', 'end')
        window.cocos_dir.set('other-assets')
        assert window.apply_button.instate(['disabled'])
        window.apply()
        assert [call[0] for call in backend] == ['scan']
    finally:
        root.destroy()
