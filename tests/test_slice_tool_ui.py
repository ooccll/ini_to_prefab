import json
import time

import pytest

from ini_to_prefab import slice_tool_ui as ui


@pytest.fixture
def backend(monkeypatch):
    result = {
        'kind': 'ini-cocos-slices', 'atlasCount': 1, 'singleCount': 0, 'newMetaCount': 0, 'frameCount': 2, 'unchanged': 1, 'appliedFrames': 0,
        'changes': [{
            'image': 'ui/Image/Common/Panel.UITex', 'target': 'Common/Panel.plist.meta', 'frame': 7,
            'name': 'frame07.png', 'before': [0, 0, 0, 0], 'after': [3, 3, 0, 0],
            'notes': ['帧尺寸 10 × 2']
        }],
        'matching': [{
            'image': 'ui/Image/Common/Panel.UITex', 'target': 'Common/Panel.plist.meta', 'frame': 8,
            'name': 'frame08.png', 'before': [3, 3, 5, 5], 'after': [3, 3, 5, 5],
            'notes': ['帧尺寸 10 × 15']
        }],
        'warnings': [{'message': '找不到目标资源', 'image': '缺失.plist.meta'}],
    }
    calls = []

    def scan(cocos, *, recursive, overwrite, log=None):
        calls.append(('scan', cocos, recursive, overwrite))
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
    args = ['--cocos-dir', 'assets', '--cocos-dir', 'Texture', '--no-recursive', '--keep-existing', '--report', str(result)]
    assert ui.main(args) == 0
    assert [call[0] for call in backend] == ['scan']
    assert list(map(str, backend[0][1])) == ['assets', 'Texture']
    assert backend[0][2:] == (False, False)
    output = capsys.readouterr().out
    assert '共读取 2 帧' in output
    assert '无需修改 1 帧' in output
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
    assert ui.main(['--cocos-dir', 'assets', '--apply', '--report', str(asset)]) == 1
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
    assert ui.main(['--cocos-dir', '.', '--apply', '--report', str(output)]) == 0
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
        assert len(window.paths()[0]) == 2
        window.directories.insert('end', '\nextra')
        root.update()
        assert len(window.paths()[0]) == 3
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
        assert 'frame08.png' in window.detail.get('1.0', 'end')
        window.directories.mark_set('insert', '3.0')
        window.remove_directory()
        root.update()
        assert len(window.paths()[0]) == 2
        assert window.apply_button.instate(['disabled'])
        window.overwrite.set(False)
        assert window.apply_button.instate(['disabled'])
        window.apply()
        assert [call[0] for call in backend] == ['scan']
    finally:
        root.destroy()
