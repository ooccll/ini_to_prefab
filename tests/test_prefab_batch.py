from pathlib import Path
import threading

import pytest

from ini_to_prefab import pipeline
from ini_to_prefab.core import ConversionResult
from ini_to_prefab.prefab_batch import run_batch, scan_existing
from ini_to_prefab.prefab_output import PrefabPaths
from ini_to_prefab.toolkit import call_json, read_json, write_json
from test_report_cli import client_fixture
from test_widget_export import interface


@pytest.fixture(autouse=True)
def tool(tmp_path, monkeypatch):
    project = tmp_path / 'tool'
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', project)
    return project


@pytest.fixture
def roots(tmp_path):
    source = tmp_path / 'client/ui/Config/Default'
    prefabs = tmp_path / 'project/assets/BatchTest'
    source.mkdir(parents=True)
    prefabs.mkdir(parents=True)
    return source, prefabs


def placeholder(path):
    # The matching pass only needs directory entries, never the file contents.
    path.parent.mkdir(exist_ok=True, parents=True)
    path.touch()
    return path


def matches(roots):
    return {row.prefab: row.ini for row in scan_existing(*roots).items}


def test_scan_only_existing_relative_paths_and_nested_groups(roots, tool):
    source, root = roots
    direct = placeholder(root / 'Panels/Box.prefab')
    grouped = placeholder(root / 'Other/Box/Box.prefab')
    missing = placeholder(root / 'Box.prefab')
    child = placeholder(root / 'Other/Box/WidgetRow.prefab')
    dotted = placeholder(root / 'A.B/A.B.prefab')
    placeholder(root / 'Box.prefab.meta')
    placeholder(source / 'OnlySource.ini')
    expected = {direct: placeholder(source / 'Panels/Box.ini'),
                grouped: placeholder(source / 'Other/Box.ini'),
                dotted: placeholder(source / 'A.B.ini'), missing: None, child: None}
    assert matches(roots) == expected
    assert not tool.exists()
    assert not (root / 'OnlySource.prefab').exists()
    with pytest.raises(ValueError, match='Default'):
        scan_existing(source / 'Panels', root)
    with pytest.raises(ValueError, match='不存在'):
        scan_existing(source, root / 'missing')


def test_ambiguous_source_and_widget_use_bundle_ownership(roots, tool):
    source, root = roots
    main = placeholder(root / 'Screen/Screen.prefab')
    outer = placeholder(source / 'Screen.ini')
    inner = placeholder(source / 'Screen/Screen.ini')
    assert matches(roots) == {main: None}
    record = PrefabPaths.from_source(outer, root).state_path(tool / 'state/publications')
    write_json(record, dict(source=str(outer), grouped=True, names=[['x', 'Cell', 'WidgetCell']]))
    child = placeholder(main.parent / 'WidgetCell.prefab')
    placeholder(inner.parent / 'WidgetCell.ini')
    assert matches(roots) == {main: outer, child: None}
    outer.unlink()
    assert matches(roots) == {main: None, child: None}


def test_ambiguous_duplicates_require_one_confirmed_main(roots, tool):
    source, root = roots
    flat = placeholder(root / 'Screen.prefab')
    grouped = placeholder(root / 'Screen/Screen.prefab')
    ini = placeholder(source / 'Screen.ini')
    assert matches(roots) == {flat: None, grouped: None}
    report = dict(kind='ini-final-conversion', ok=True, input=str(ini), output=str(flat))
    write_json(tool / 'reports/publish_a/result.json', report)
    write_json(tool / 'reports/publish_b/result.json', dict(report, ok=False, output=str(grouped)))
    assert matches(roots) == {flat: ini, grouped: None}
    write_json(tool / 'reports/publish_c/result.json', dict(report, output=str(grouped)))
    assert matches(roots) == {flat: None, grouped: None}
    record = PrefabPaths.from_source(ini, root).state_path(tool / 'state/publications')
    write_json(record, dict(source=str(ini), grouped=True, names=[]))
    assert matches(roots) == {flat: None, grouped: ini}


def test_new_ambiguity_during_review_does_not_overwrite_or_add_tasks(roots, monkeypatch):
    source, root = roots
    grouped = placeholder(root / 'Screen/Screen.prefab')
    placeholder(source / 'Screen.ini')
    scan = scan_existing(*roots)
    placeholder(source / 'Screen/Screen.ini')
    placeholder(source / 'Other.ini')
    placeholder(root / 'Other.prefab')
    monkeypatch.setattr(pipeline, 'automatic_convert', lambda *args, **kwargs: pytest.fail('unexpected conversion'))
    result = read_json(run_batch(scan, {grouped}, atlas_output_root=root.parent / 'UIAtlas'))
    assert result['counts'] == {'skipped': 1}
    assert '匹配关系已改变' in result['items'][0]['reason']


def test_batch_selection_failed_results_exceptions_and_missing_files(roots, monkeypatch):
    source, root = roots
    atlas = root.parent / 'UIAtlas'
    manifest = placeholder(source.parent / 'manifest.json')
    prefabs = [placeholder(root / f'{name}.prefab') for name in 'ABCDEFG']
    sources = [placeholder(source / f'{name}.ini') for name in 'ABCDEF']
    scan = scan_existing(*roots)
    sources[3].unlink()
    prefabs[4].unlink()
    calls = []

    def convert(ini, **kwargs):
        calls.append(ini)
        assert kwargs['refresh_target'] == root / (ini.stem + '.prefab')
        assert kwargs['prefab_root'] == root and kwargs['atlas_output_root'] == atlas
        assert kwargs['generate_prefab_meta'] and kwargs['preserve_hierarchy']
        assert kwargs['dependency_report'] == manifest and kwargs['include_ai_widgets']
        if ini == sources[0]:
            raise OSError('busy')
        return ConversionResult(ini != sources[1], kwargs['refresh_target'], root / 'report.json',
                                {'error': 'bad input'})

    monkeypatch.setattr(pipeline, 'automatic_convert', convert)
    with pytest.raises(ValueError, match='匹配成功'):
        run_batch(scan, {prefabs[-1]}, atlas_output_root=atlas)
    with pytest.raises(ValueError, match='检测结果'):
        run_batch(scan, {prefabs[0]}, atlas_output_root=atlas, include_ai_widgets=True)
    path = run_batch(scan, set(prefabs[:5]), atlas_output_root=atlas, dependency_report=manifest,
                     generate_prefab_meta=True, include_ai_widgets=True)
    data = read_json(path)
    assert calls == sources[:3]
    assert data['counts'] == dict(failed=2, success=1, skipped=3, unselected=1)
    assert [row['reason'] for row in data['items'][:2]] == ['busy', 'bad input']
    assert data['items'][2]['report'] == str(root / 'report.json')
    assert not prefabs[4].exists()


def test_stop_finishes_current_item_and_writes_incremental_results(roots, monkeypatch):
    source, root = roots
    stop = threading.Event()
    selected = {placeholder(root / f'{name}.prefab') for name in 'AB'}
    for name in 'AB':
        placeholder(source / f'{name}.ini')
    seen = []

    def convert(ini, **kwargs):
        seen.append(ini)
        stop.set()
        return ConversionResult(True, kwargs['refresh_target'], root / 'one.json', {})

    reports = []
    def notify(kind, payload):
        if kind == 'report':
            reports.append(payload)
        elif kind == 'finish':
            assert read_json(reports[0])['counts'] == dict(success=1, pending=1)

    monkeypatch.setattr(pipeline, 'automatic_convert', convert)
    path = run_batch(scan_existing(*roots), selected, atlas_output_root=root.parent / 'UIAtlas',
                     stop=stop, notify=notify)
    assert seen == [source / 'A.ini']
    data = read_json(path)
    assert data['status'] == 'stopped' and data['counts'] == dict(success=1, stopped=1)


def test_real_refresh_keeps_meta_and_lua_binding_and_does_not_recreate_missing_main(tmp_path):
    _, ini = client_fixture(tmp_path)
    assets = tmp_path / 'project/assets'
    root, atlas = assets / 'Prefab', assets / 'UIAtlas'
    opts = dict(prefab_root=root, atlas_output_root=atlas)
    first = pipeline.automatic_convert(ini, **opts)
    assert first.ok, first.report.get('error')
    main = first.prefab_path
    meta = main.with_suffix('.prefab.meta')
    previous_meta = meta.read_bytes()
    call_json('prefab_tool', 'add-component', main, '--node', 'Screen', '--type', 'cc.LuaBind',
              '--allow-unknown', '--force', '--set', 'scriptPath=Lua/UI/Batch.lua')
    scan = scan_existing(ini.parent, root)
    for generate in (False, True):
        report = read_json(run_batch(scan, {main}, atlas_output_root=atlas, generate_prefab_meta=generate))
        assert report['counts'] == {'success': 1}, report
        single = read_json(Path(report['items'][0]['report']))
        assert single['luaBindMerge']['components'] == 1 and single['finalValidation']['errors'] == 0
        assert meta.read_bytes() == previous_meta
    missing = root / 'Elsewhere.prefab'
    result = pipeline.automatic_convert(ini, refresh_target=missing, **opts)
    assert not result.ok and '路径将改变' in result.report['error']
    main.rename(missing)
    result = pipeline.automatic_convert(ini, refresh_target=main, **opts)
    assert not result.ok and '已不存在' in result.report['error']
    assert not main.exists() and meta.read_bytes() == previous_meta


def test_real_grouped_widgets_refresh_once_and_refuse_implicit_move(interface, tmp_path):
    ini, _, manifest = interface
    assets = tmp_path / 'project/assets'
    root, atlas = assets / 'Prefab', assets / 'UIAtlas'
    first = pipeline.automatic_convert(ini, prefab_root=root, atlas_output_root=atlas, dependency_report=manifest)
    assert first.ok, first.report.get('error')
    scan = scan_existing(ini.parent, root)
    selected = {m.prefab for m in scan.items if m.ini}
    assert selected == {first.prefab_path}
    batch = read_json(run_batch(scan, selected, atlas_output_root=atlas, dependency_report=manifest))
    assert batch['counts'] == dict(success=1, skipped=2), batch
    single = read_json(Path(batch['items'][0]['report']))
    assert len(single['widgets']) == 2 and all(w['validation']['errors'] == 0 for w in single['widgets'])
    blocked = read_json(run_batch(scan, selected, atlas_output_root=atlas))
    assert blocked['counts'] == dict(failed=1, skipped=2)
    assert '路径将改变' in blocked['items'][0]['reason']
    assert first.prefab_path.is_file() and not (root / 'Screen.prefab').exists()
