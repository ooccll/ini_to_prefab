from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from ini_to_prefab.pipeline import automatic_convert
from ini_to_prefab.toolkit import call_json
from ini_to_prefab.widget_export import load_manifest, subtree_audit
from ui_dependency_tool.report import save_report
from ui_dependency_tool.scanner import scan


@pytest.fixture
def interface(tmp_path):
    client = tmp_path / 'client'
    root = client / 'ui/Config/Default'
    root.mkdir(parents=True)
    elem = client / 'ui/Scheme/Elem'
    elem.mkdir(parents=True)
    (elem / 'Font.ini').write_text('[0]\nFontID=0\n', encoding='gbk')
    (elem / 'fontlist.ini').write_text('[0]\n', encoding='gbk')
    ini = root / 'Screen.ini'
    ini.write_text('''[Screen]
._WndType=WndFrame
._Parent=Normal
Width=400
Height=300
[WndList]
._WndType=WndContainer
._Parent=Screen
Width=300
Height=100
[Handle_List]
._WndType=Handle
._Parent=WndList
Width=300
Height=100
[Handle_Cell]
._WndType=Handle
._Parent=Handle_List
Width=120
Height=20
[Image_Badge]
._WndType=Image
._Parent=Handle_Cell
Width=6
Height=6
Left=3
Top=4
[Sibling]
._WndType=Handle
._Parent=Handle_List
Width=10
Height=10
''', encoding='gbk')
    (root / 'Templates.ini').write_text('''[Templates]
._WndType=WndFrame
._Parent=Normal
Width=100
Height=100
[Handle_Cross]
._WndType=Handle
._Parent=Templates
Width=80
Height=20
''', encoding='gbk')
    ini.with_suffix('.lua').write_text('''local INI="ui/Config/Default/Screen.ini"
function Draw()
 local h=Station.Lookup("Normal/Screen"):Lookup("WndList", "")
 h:AppendItemFromIni(INI, "Handle_Cell", "Cell1")
 h:AppendItemFromIni(INI, "Handle_Cell", "Cell2")
 h:AppendItemFromIni("ui/Config/Default/Templates.ini", "Handle_Cross")
 h:AppendItemFromIni(INI, "Handle_"..unknown)
end
''', encoding='gbk')
    report, _ = scan(ini)
    output = tmp_path / 'scan'
    save_report(report, output)
    return ini, client, output / 'conversion-manifest.json'


def test_manifest_dedup_identity_and_stale_snapshot(interface):
    ini, client, manifest = interface
    data = json.loads(manifest.read_text(encoding='utf-8'))
    entry = data['interfaces'][ini.relative_to(client).as_posix()]
    for row in entry['templates']:
        row['prefab_name'] = f"Widget{row['node']}_0123456789"
    manifest.write_text(json.dumps(data), encoding='utf-8')
    loaded = load_manifest(manifest, ini, client)
    names = {row['node']: row['prefab_name'] for row in loaded['templates']}
    assert len(loaded['templates']) == 2
    assert names == {'Handle_Cell': 'WidgetHandle_Cell', 'Handle_Cross': 'WidgetHandle_Cross'}
    raw_scan = load_manifest(manifest.with_name('scan.json'), ini, client)
    assert {row['node']: row['prefab_name'] for row in raw_scan['templates']} == names
    assert len(loaded['pending']) == 1
    ini.with_suffix('.lua').write_text('-- changed', encoding='gbk')
    with pytest.raises(ValueError, match='changed'):
        load_manifest(manifest, ini, client)


def test_manifest_distinguishes_same_section_in_different_source_files(interface):
    ini, client, manifest = interface
    for source in (ini.with_name('Templates.ini'), ini.with_suffix('.lua')):
        source.write_text(source.read_text(encoding='gbk').replace('Handle_Cross', 'Handle_Cell'), encoding='gbk')
    report, _ = scan(ini)
    save_report(report, manifest.parent)

    def names():
        loaded = load_manifest(manifest, ini, client)
        return {row['ini']: row['prefab_name'] for row in loaded['templates']}

    expected = names()
    assert len(expected) == 2
    assert len({name.casefold() for name in expected.values()}) == 2
    assert all('Handle_Cell' in name and not re.search(r'_[0-9a-f]{10}$', name) for name in expected.values())

    data = json.loads(manifest.read_text(encoding='utf-8'))
    data['interfaces'][ini.relative_to(client).as_posix()]['templates'].reverse()
    manifest.write_text(json.dumps(data), encoding='utf-8')
    assert names() == expected


def test_ai_templates_require_explicit_opt_in(interface):
    from ui_dependency_tool.manifest import widget_name
    ini, client, manifest = interface
    data = json.loads(manifest.read_text(encoding='utf-8'))
    entry = data['interfaces']['ui/Config/Default/Screen.ini']
    row = dict(entry['templates'][0], node='Sibling', prefab_name=widget_name('ui/Config/Default/Screen.ini', 'Sibling'), resolution='ai_suggestion')
    entry['ai_templates'] = [row]
    manifest.write_text(json.dumps(data), encoding='utf-8')
    normal = load_manifest(manifest, ini, client)
    assert len(normal['templates']) == 2 and normal['excludedAi'] == 1
    assert len(load_manifest(manifest, ini, client, include_ai=True)['templates']) == 3


def test_package_emits_main_and_only_template_subtrees(interface, tmp_path):
    ini, client, manifest = interface
    package = tmp_path / 'package'
    messages = []
    result = automatic_convert(ini, out_root=package, dependency_report=manifest, progress=messages.append)
    assert result.ok, result.report
    assert result.prefab_path.parent.name == 'Screen'
    assert len(result.report['widgets']) == 2
    assert '正在生成 2 个动态模板 Widget 预制' in messages
    mapping_path = Path(result.report['artifacts']['widgets'])
    assert mapping_path == package / 'widgets.json'
    assert not list(result.prefab_path.parent.glob('*.widgets.json'))
    mapping = json.loads(mapping_path.read_text(encoding='utf-8'))
    assert mapping['sourceIni'] == ini.relative_to(client).as_posix()
    assert mapping['mainPrefab'] == 'Screen.prefab'
    assert {row['sourceNode'] for row in mapping['widgets']} == {'Handle_Cell', 'Handle_Cross'}
    for widget in result.report['widgets']:
        prefab = Path(widget['prefab'])
        assert prefab.parent == result.prefab_path.parent
        assert prefab.name == f"Widget{widget['sourceNode']}.prefab"
        tree = call_json('prefab_tool', 'tree', prefab)
        assert call_json('prefab_tool', 'validate', prefab).get('errors', 0) == 0
        matches = call_json('prefab_tool', 'find', prefab, '--name', '^' + widget['name'] + '$')['matches']
        assert len(matches) == 1
        if widget['sourceNode'] == 'Handle_Cell':
            assert len(call_json('prefab_tool', 'find', prefab, '--name', '^Image_Badge$')['matches']) == 1
            assert not call_json('prefab_tool', 'find', prefab, '--name', '^Sibling$')['matches']
        assert prefab.with_suffix('.prefab.meta').is_file()


@pytest.mark.parametrize('publish', [True, False], ids=['publish', 'package'])
def test_empty_manifest_writes_only_main_in_prefab_root(interface, tmp_path, publish):
    ini, _, manifest = interface
    ini.with_suffix('.lua').write_text('-- no dynamic templates\n', encoding='gbk')
    report, _ = scan(ini)
    save_report(report, manifest.parent)
    if publish:
        assets = tmp_path / 'project/assets'
        output = dict(prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas')
    else:
        package = tmp_path / 'package'
        assets = package / 'project/assets'
        output = dict(out_root=package)
    messages = []
    result = automatic_convert(ini, dependency_report=manifest, progress=messages.append, **output)
    assert result.ok, result.report
    assert '检测清单中没有可导出的动态模板，跳过 Widget 生成' in messages
    assert not any('动态模板 Widget 预制' in message for message in messages)
    assert result.prefab_path == assets / 'Prefab/Screen.prefab'
    assert list(result.prefab_path.parent.glob('*.prefab')) == [result.prefab_path]
    assert not (assets / 'Prefab/Screen').exists()
    assert result.report['widgets'] == []
    mapping = json.loads((result.report_path.parent / 'widgets.json').read_text(encoding='utf-8'))
    assert mapping['widgets'] == []


@pytest.mark.parametrize('include_ai', [False, True], ids=['exclude-ai', 'include-ai'])
def test_ai_only_templates_group_prefabs_only_when_adopted(interface, tmp_path, include_ai):
    ini, client, manifest = interface
    data = json.loads(manifest.read_text(encoding='utf-8'))
    entry = data['interfaces'][ini.relative_to(client).as_posix()]
    entry['ai_templates'] = [dict(entry['templates'][0], resolution='ai_suggestion')]
    entry['templates'] = []
    manifest.write_text(json.dumps(data), encoding='utf-8')
    assets = tmp_path / 'project/assets'
    result = automatic_convert(ini, prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas',
                               dependency_report=manifest, include_ai_widgets=include_ai)
    assert result.ok, result.report
    assert result.report['widgetManifest']['excludedAi'] == (0 if include_ai else 1)
    if include_ai:
        widget, = result.report['widgets']
        assert Path(widget['prefab']) == assets / 'Prefab/Screen/WidgetHandle_Cell.prefab'
        assert result.prefab_path == assets / 'Prefab/Screen/Screen.prefab'
    else:
        assert result.report['widgets'] == []
        assert result.prefab_path == assets / 'Prefab/Screen.prefab'
        assert not (assets / 'Prefab/Screen').exists()


def test_widget_failure_does_not_publish_main(interface, tmp_path):
    ini, client, manifest = interface
    data = json.loads(manifest.read_text(encoding='utf-8'))
    data['interfaces']['ui/Config/Default/Screen.ini']['templates'][0]['node'] = 'Missing'
    manifest.write_text(json.dumps(data), encoding='utf-8')
    assets = tmp_path / 'project/assets'
    result = automatic_convert(ini, prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas', dependency_report=manifest)
    assert not result.ok
    assert not (assets / 'Prefab/Screen/Screen.prefab').exists()


@pytest.mark.parametrize('report_name', ['conversion-manifest.json', 'scan.json'])
def test_final_conversion_refreshes_stale_referenced_ini(interface, tmp_path, report_name):
    ini, client, manifest = interface
    target = ini.parent / 'BaseClassWnd/SearchWnd.ini'
    target.parent.mkdir()
    target.write_text('''[SearchTemplate]
._WndType=WndContainer
._Parent=Normal
Width=100
Height=100
[OldChild]
._WndType=WndContainer
._Parent=SearchTemplate
Width=30
Height=20
''', encoding='gbk')
    target_key = target.relative_to(client).as_posix()
    with ini.open('a', encoding='gbk') as config:
        config.write(f'''[Wnd_Search]
._WndType=WndContainer
._Parent=Screen
RefPath={target_key}
RefNode=SearchTemplate
''')
    unrelated = ini.with_name('Unrelated.ini')
    unrelated.write_text('[Unrelated]\n._WndType=WndFrame\n._Parent=Normal\n', encoding='gbk')
    report, _ = scan(ini.parent)
    save_report(report, manifest.parent, incremental=True)
    selected = manifest.with_name(report_name)
    unrelated_key = unrelated.relative_to(client).as_posix()
    original = json.loads(manifest.read_text(encoding='utf-8'))
    source_key = ini.relative_to(client).as_posix()
    original_hash = original['interfaces'][source_key]['inputs'][target_key]

    target.write_text(target.read_text(encoding='gbk').replace('OldChild', 'UpdatedChild'), encoding='gbk')
    current_hash = hashlib.sha256(target.read_bytes()).hexdigest()
    assert current_hash != original_hash

    assets = tmp_path / 'project/assets'
    options = dict(prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas', dependency_report=selected)
    messages = []
    result = automatic_convert(ini, progress=messages.append, **options)

    assert result.ok, result.report
    assert any('重新扫描' in message for message in messages)
    assert result.prefab_path == assets / 'Prefab/Screen/Screen.prefab'
    assert result.prefab_path.is_file()
    widget, = [w for w in result.report['widgets'] if w['sourceNode'] == 'SearchTemplate']
    assert call_json('prefab_tool', 'find', Path(widget['prefab']), '--name', '^UpdatedChild$')['matches']
    refreshed = json.loads(manifest.read_text(encoding='utf-8'))
    assert refreshed['interfaces'][source_key]['inputs'][target_key] == current_hash
    assert refreshed['interfaces'][unrelated_key] == original['interfaces'][unrelated_key]
    assert load_manifest(manifest.with_name('scan.json'), ini, client)['scanId'] == refreshed['scan_id']

    messages.clear()
    again = automatic_convert(ini, progress=messages.append, **options)
    assert again.ok, again.report
    assert not any('重新扫描' in message for message in messages)


def test_widget_final_publication_is_grouped_and_preserves_meta(interface, tmp_path):
    ini, client, manifest = interface
    assets = tmp_path / 'project/assets'
    kwargs = dict(prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas', dependency_report=manifest)
    result = automatic_convert(ini, **kwargs)
    assert result.ok, result.report
    assert result.prefab_path == assets / 'Prefab/Screen/Screen.prefab'
    metas = {Path(w['prefab']): Path(w['prefab']).with_suffix('.prefab.meta').read_bytes() for w in result.report['widgets']}
    assert len(metas) == 2
    assert all(w['validation']['errors'] == 0 for w in result.report['widgets'])
    mapping = Path(result.report['artifacts']['widgets'])
    assert mapping == result.report_path.parent / 'widgets.json'
    assert mapping.is_file()
    assert json.loads(mapping.read_text(encoding='utf-8'))['sourceIni'] == ini.relative_to(client).as_posix()
    assert not list(result.prefab_path.parent.glob('*.widgets.json'))
    widget = next(iter(metas))
    call_json('prefab_tool', 'add-component', widget, '--node', widget.stem, '--type', 'cc.LuaBind',
              '--allow-unknown', '--force', '--set', 'scriptPath=Lua/UI/ExistingWidget.lua')
    again = automatic_convert(ini, **kwargs)
    assert again.ok, again.report
    merged, = [w for w in again.report['widgets'] if 'luaBindMerge' in w]
    assert Path(merged['prefab']) == widget and merged['luaBindMerge']['components'] == 1
    binding, = call_json('prefab_tool', 'find', widget, '--comp', 'cc.LuaBind')['matches']
    component = call_json('prefab_tool', 'info', widget, '--id', binding['componentId'])['object']
    assert component['scriptPath'] == 'Lua/UI/ExistingWidget.lua'
    assert all(path.with_suffix('.prefab.meta').read_bytes() == value for path, value in metas.items())
    assert Path(again.report['artifacts']['widgets']).is_file()

    other = ini.parent / 'other' / ini.name
    other.parent.mkdir()
    other.write_bytes(ini.read_bytes())
    lua = ini.with_suffix('.lua').read_text(encoding='gbk')
    other.with_suffix('.lua').write_text(lua.replace('Default/Screen.ini', 'Default/other/Screen.ini'), encoding='gbk')
    other_report, _ = scan(other)
    other_scan = tmp_path / 'other_scan'
    save_report(other_report, other_scan)
    other_manifest = other_scan / manifest.name
    assert load_manifest(other_manifest, other, client)['templates']
    second = automatic_convert(other, **(kwargs | {'dependency_report': other_manifest}))
    assert second.ok, second.report.get('error')
    assert second.prefab_path == assets / 'Prefab/other/Screen/Screen.prefab'
    assert all(Path(w['prefab']).parent == second.prefab_path.parent for w in second.report['widgets'])
    assert all(path.with_suffix('.prefab.meta').read_bytes() == value for path, value in metas.items())


@pytest.mark.parametrize('old_alias', [None, 'WidgetScreen_Handle_Cell_2'])
def test_existing_widget_is_overwritten_with_its_bindings(interface, tmp_path, monkeypatch, old_alias):
    from ini_to_prefab import pipeline
    from ini_to_prefab.prefab_output import PrefabPaths
    from ini_to_prefab.toolkit import read_json, write_json

    ini, client, manifest = interface
    tool_root = tmp_path / 'tool'
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tool_root)
    assets = tmp_path / 'project/assets'
    paths = PrefabPaths.from_source(ini, assets / 'Prefab')
    widget = paths.grouped.parent / 'WidgetHandle_Cell.prefab'
    widget.parent.mkdir(parents=True)
    original_uuid = '94f9351c-a18f-4156-b7dc-4a1b272b1e55'
    graph = {
        'kind': 'prefab-create-plan', 'root': 'root', 'assetUuid': original_uuid,
        'nodes': [{'key': 'root', 'name': widget.stem, 'parent': None},
                  {'key': 'old', 'name': 'OldContainer', 'parent': 'root'},
                  {'key': 'badge', 'name': 'Image_Badge', 'parent': 'old'}],
        'components': [{'key': 'bind', 'type': 'cc.LuaBind', 'node': 'root', 'attrs': {
            'scriptPath': 'Lua/UI/Cell.lua', 'variables': [{'$ref': 'variable'}, {'$ref': 'container'}]}}],
        'objects': [{'key': 'variable', 'type': 'cc.LuaVariable', 'attrs': {
            'name': 'Badge', 'type': 0, '_node': {'$ref': 'badge'}}},
            {'key': 'container', 'type': 'cc.LuaVariable', 'attrs': {
                'name': 'Container', 'type': 1, '_node': {'$ref': 'root'}}}],
    }
    call_json('prefab_tool', 'create', widget, '--plan', '-', '--force', '--allow-unknown', request=graph)
    meta = widget.with_suffix('.prefab.meta')
    assert read_json(meta)['uuid'] == original_uuid
    original_meta = meta.read_bytes()
    state = paths.state_path(tool_root / 'state/publications')
    source = ini.relative_to(client).as_posix().casefold()
    if old_alias:
        alias = widget.with_name(old_alias + '.prefab')
        call_json('prefab_tool', 'create', alias, '--plan', '-', '--force', request={
            'kind': 'prefab-create-plan', 'root': 'root',
            'nodes': [{'key': 'root', 'name': old_alias, 'parent': None}], 'components': []})
        alias_bytes = alias.read_bytes()
        write_json(state, {'source': str(ini), 'grouped': True, 'names': [[source, 'Handle_Cell', old_alias]]})

    result = automatic_convert(ini, prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas',
                               dependency_report=manifest, generate_prefab_meta=old_alias is None)
    assert result.ok, result.report.get('error')
    row = next(w for w in result.report['widgets'] if w['sourceNode'] == 'Handle_Cell')
    assert Path(row['prefab']) == widget and row['luaBindMerge']['components'] == 1
    assert not any(w['code'] == 'lua_bind_type_mismatch' for w in row['warnings'])
    assert [source, 'Handle_Cell', widget.stem] in read_json(state)['names']
    assert meta.read_bytes() == original_meta
    expected_names = {'Screen', 'WidgetHandle_Cell', 'WidgetHandle_Cross'}
    if old_alias:
        assert alias.read_bytes() == alias_bytes
        expected_names.add(old_alias)
    assert {p.stem for p in widget.parent.glob('*.prefab')} == expected_names
    objects = call_json('prefab_tool', 'info', widget, '--id', 'all')['objects']
    assert all(obj.get('_name') != 'OldContainer' for obj in objects)
    bind, = [obj for obj in objects if obj['__type__'] == 'cc.LuaBind']
    assert bind['scriptPath'] == 'Lua/UI/Cell.lua'
    variable = objects[bind['variables'][0]['__id__']]
    assert variable['name'] == 'Badge'
    assert objects[variable['_node']['__id__']]['_name'] == 'Image_Badge'
    container = objects[bind['variables'][1]['__id__']]
    assert container['type'] == 1 and container['_node'] == objects[0]['data']


def test_same_source_relocates_main_and_preserves_legacy_meta_when_layout_changes(interface, tmp_path, monkeypatch):
    from ini_to_prefab import pipeline

    ini, client, manifest = interface
    assets = tmp_path / 'project/assets'
    output = dict(prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas', dependency_report=manifest)
    grouped = automatic_convert(ini, **output)
    assert grouped.ok, grouped.report
    assert grouped.prefab_path == assets / 'Prefab/Screen/Screen.prefab'
    grouped_meta = grouped.prefab_path.with_suffix('.prefab.meta')
    meta = grouped_meta.read_bytes()
    call_json('prefab_tool', 'add-component', grouped.prefab_path, '--node', 'Screen', '--type', 'cc.LuaBind',
              '--allow-unknown', '--force', '--set', 'scriptPath=Lua/UI/Relocated.lua')
    widget_paths = {Path(row['prefab']) for row in grouped.report['widgets']}
    assert widget_paths

    targets = [Path(row['target']) for row in grouped.report['files']]
    state, = (target for target in targets if target.parent.name == 'widget-bundles')
    record = json.loads(state.read_text(encoding='utf-8'))
    state.write_text(json.dumps({key: record[key] for key in ('source', 'names')}), encoding='utf-8')
    original = manifest.read_bytes()
    data = json.loads(original)
    data['interfaces'][ini.relative_to(client).as_posix()]['templates'] = []
    manifest.write_text(json.dumps(data), encoding='utf-8')
    flat_path = assets / 'Prefab/Screen.prefab'
    flat_meta = flat_path.with_suffix('.prefab.meta')

    def reject_flat_output(tool, command, path, *args, **kwargs):
        if tool == 'prefab_tool' and command == 'validate' and path == flat_path:
            return {'errors': 1}
        return call_json(tool, command, path, *args, **kwargs)

    with monkeypatch.context() as context:
        context.setattr(pipeline, 'call_json', reject_flat_output)
        failed = automatic_convert(ini, generate_prefab_meta=False, **output)
    assert not failed.ok and 'Final prefab validation failed' in failed.report['error']
    assert grouped.prefab_path.is_file() and grouped_meta.read_bytes() == meta
    assert not flat_path.exists() and not flat_meta.exists()

    flat = automatic_convert(ini, generate_prefab_meta=False, **output)
    assert flat.ok, flat.report
    assert flat.report['luaBindMerge']['bindings'][0]['scriptPath'] == 'Lua/UI/Relocated.lua'
    assert flat.prefab_path == flat_path
    assert flat_meta.read_bytes() == meta
    assert not grouped.prefab_path.exists()
    assert not grouped_meta.exists()
    assert all(path.is_file() for path in widget_paths)

    manifest.write_bytes(original)
    restored = automatic_convert(ini, **output)
    assert restored.ok, restored.report
    assert restored.report['luaBindMerge']['bindings'] == flat.report['luaBindMerge']['bindings']
    assert restored.prefab_path == grouped.prefab_path
    assert grouped_meta.read_bytes() == meta
    assert not flat.prefab_path.exists()
    assert not flat_meta.exists()
    assert {Path(row['prefab']) for row in restored.report['widgets']} == widget_paths


def test_widget_final_validation_failure_rolls_back_entire_bundle(interface, tmp_path, monkeypatch):
    import ini_to_prefab.pipeline as pipeline
    ini, client, manifest = interface
    assets = tmp_path / 'project/assets'
    kwargs = dict(prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas', dependency_report=manifest)
    first = automatic_convert(ini, **kwargs)
    assert first.ok, first.report
    before = {p: p.read_bytes() for p in first.prefab_path.parent.glob('*') if p.is_file()}
    original = pipeline.call_json
    def fail_widget_validation(tool, *args, **kwargs):
        if tool == 'prefab_tool' and args[0] == 'validate' and Path(args[1]).name.startswith('Widget'):
            raise RuntimeError('injected final Widget validation failure')
        return original(tool, *args, **kwargs)
    monkeypatch.setattr(pipeline, 'call_json', fail_widget_validation)
    result = automatic_convert(ini, **kwargs)
    assert not result.ok and 'injected' in result.report['error']
    assert all(path.read_bytes() == payload for path, payload in before.items())


@pytest.mark.parametrize('has_state', [True, False], ids=['bundle-record', 'historical-report'])
def test_nested_ini_migrates_legacy_bundle_with_bindings_and_uuid(interface, tmp_path, tmp_path_factory, monkeypatch, has_state):
    from ini_to_prefab import pipeline
    from ini_to_prefab.prefab_output import PrefabPaths, repair_paths

    original, client, manifest = interface
    ini = original.parent / 'MessageBox/Tasks/Screen.ini'
    ini.parent.mkdir(parents=True)
    ini.write_bytes(original.read_bytes())
    ini.with_suffix('.lua').write_text(original.with_suffix('.lua').read_text('gbk').replace(
        'Default/Screen.ini', 'Default/MessageBox/Tasks/Screen.ini'), encoding='gbk')
    scanned, _ = scan(ini)
    save_report(scanned, manifest.parent)
    project = tmp_path_factory.mktemp('publisher')
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', project)
    assets = tmp_path / 'project/assets'
    root = assets / 'Prefab'
    kwargs = dict(prefab_root=root, atlas_output_root=assets / 'UIAtlas', dependency_report=manifest)
    with monkeypatch.context() as legacy:
        legacy.setattr(PrefabPaths, 'from_source', PrefabPaths.in_directory)
        first = automatic_convert(ini, **kwargs)
    assert first.ok, first.report.get('error')
    old = first.prefab_path
    assert old == root / 'Screen/Screen.prefab'
    if not has_state:
        PrefabPaths.in_directory(ini, root).state_path(project / 'state/publications').unlink()
    assert repair_paths(ini, root, project) == [old]
    widget, retained = [Path(w['prefab']) for w in first.report['widgets']]
    # Report-only releases can identify the main file by its published digest.
    for path in ((old, widget) if has_state else (widget,)):
        call_json('prefab_tool', 'add-component', path, '--node', path.stem, '--type', 'cc.LuaBind',
                  '--allow-unknown', '--force', '--set', 'scriptPath=Lua/Retain.lua')
    old_files = [old, widget, retained]
    metadata = {p.name: p.with_suffix('.prefab.meta').read_bytes() for p in old_files}
    manifest_data = json.loads(manifest.read_text('utf-8'))
    entry = manifest_data['interfaces'][ini.relative_to(client).as_posix()]
    entry['templates'] = [r for r in entry['templates'] if 'Widget' + r['node'] == widget.stem]
    manifest.write_text(json.dumps(manifest_data), encoding='utf-8')
    destination = root / 'MessageBox/Tasks/Screen/Screen.prefab'

    def fail_validation(tool, command, path, *args, **options):
        if tool == 'prefab_tool' and command == 'validate' and path == destination:
            return {'errors': 1}
        return call_json(tool, command, path, *args, **options)

    with monkeypatch.context() as failure:
        failure.setattr(pipeline, 'call_json', fail_validation)
        failed = automatic_convert(ini, generate_prefab_meta=False, **kwargs)
    assert not failed.ok and 'Final prefab validation failed' in failed.report['error']
    assert all(p.is_file() and p.with_suffix('.prefab.meta').read_bytes() == metadata[p.name] for p in old_files)
    assert repair_paths(ini, root, project) == [old]
    assert not destination.exists()

    migrated = automatic_convert(ini, generate_prefab_meta=False, **kwargs)
    assert migrated.ok, migrated.report.get('error')
    assert migrated.prefab_path == destination
    if has_state:
        assert migrated.report['luaBindMerge']['bindings'][0]['scriptPath'] == 'Lua/Retain.lua'
    active, = migrated.report['widgets']
    assert active['luaBindMerge']['bindings'][0]['scriptPath'] == 'Lua/Retain.lua'
    assert repair_paths(ini, root, project) == [destination]
    for path in old_files:
        assert not path.exists() and not path.with_suffix('.prefab.meta').exists()
        new = destination.with_name(path.name)
        assert new.is_file() and new.with_suffix('.prefab.meta').read_bytes() == metadata[path.name]
    again = automatic_convert(ini, generate_prefab_meta=False, **kwargs)
    assert again.ok, again.report.get('error')


def test_widget_reference_repair_finds_shared_bundle_identity_report(tmp_path, monkeypatch):
    import ini_to_prefab.reference_repair as repair
    root = tmp_path / 'tool'
    report = root / 'reports/task/result.json'
    report.parent.mkdir(parents=True)
    widget = tmp_path / 'project/assets/Prefab/Screen/WidgetCell.prefab'
    report.write_text(json.dumps({'kind': 'ini-final-conversion', 'ok': True, 'output': str(widget.with_name('Screen.prefab')),
                                  'widgets': [{'prefab': str(widget)}]}), encoding='utf-8')
    identity = report.parent / 'resource-identities.json'
    identity.write_text('[]', encoding='utf-8')
    monkeypatch.setattr(repair, 'PROJECT_ROOT', root)
    assert repair.find_identity_report(widget) == identity


def test_widgets_respect_disabled_meta_output(interface, tmp_path):
    ini, client, manifest = interface
    result = automatic_convert(ini, out_root=tmp_path / 'no-meta-package', dependency_report=manifest, generate_prefab_meta=False)
    assert result.ok, result.report
    assert not list(result.prefab_path.parent.glob('*.prefab.meta'))
    assert len(list(result.prefab_path.parent.glob('Widget*.prefab'))) == 2


@pytest.fixture
def editor_note_conversion(interface, tmp_path, monkeypatch):
    from ini_to_prefab import pipeline
    from test_hd_frame_drag import hd_assets
    ini, client, manifest = interface
    ini.with_suffix('.lua').write_text('''function Draw()
 local h=Station.Lookup("Normal/Screen"):Lookup("WndList", "")
 h:AppendItemFromIni("ui/Config/Default/Templates.ini", "Handle_Cross", "RowA")
 h:AppendItemFromIni("ui/Config/Default/Templates.ini", "Handle_Cross", "RowB")
end
''', encoding='gbk')
    report, _ = scan(ini)
    save_report(report, manifest.parent)
    assets = hd_assets(tmp_path)
    components = assets.parent.parent / 'engine/cocos2d/core/components'
    parser = assets.parent / 'packages/creator-luacpp-support/core/parser'
    (components / 'index.js').write_text("require('./CCNodeLoadPrefabEditorOnly')")
    (components / 'CCNodeLoadPrefabEditorOnly.js').write_text("name: 'cc.NodeLoadPrefab-EditorOnly' Flags.EditorOnly prefabPath:")
    (parser / 'ConvertFireToJson.js').write_text("'cc.NodeLoadPrefab-EditorOnly' owner._components.filter")
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    options = dict(client_root=client, prefab_root=assets / 'Prefab/Custom/Bundles',
                   atlas_output_root=assets / 'UIAtlas')
    return ini, manifest, assets, options


NOTE_TYPE = 'cc.NodeLoadPrefab-EditorOnly'
AUTHORED_WIDGET_PATH = 'Prefab/MessageBox/WidgetMessageBoxPropItem.prefab'


def editor_note(prefab, node_name, expected):
    match, = call_json('prefab_tool', 'find', prefab, '--comp', NOTE_TYPE)['matches']
    assert match['name'] == node_name
    owner = call_json('prefab_tool', 'info', prefab, '--id', match['id'])['object']
    attached = [(ref['__id__'], call_json('prefab_tool', 'info', prefab, '--id', ref['__id__'])['object'])
                for ref in owner['_components']]
    (component_id, note), = [(index, item) for index, item in attached if item['__type__'] == NOTE_TYPE]
    assert note['prefabPath'] == expected and note['_objFlags'] & 16
    return match['id'], component_id


def test_editor_note_points_at_published_widget_and_preserves_its_host(editor_note_conversion):
    ini, manifest, assets, options = editor_note_conversion
    result = automatic_convert(ini, dependency_report=manifest, **options)
    assert result.ok, result.report.get('error')
    widget, = result.report['widgets']
    expected = Path(widget['prefab']).relative_to(assets).as_posix()
    assert expected == 'Prefab/Custom/Bundles/Screen/WidgetHandle_Cross.prefab'
    binding = result.report['visualBindings']['Handle_List']['nodeLoadPrefab']
    assert binding['status'] == 'mapped' and binding['prefabPath'] == expected
    assert len(binding['origins']) == 2
    editor_note(result.prefab_path, 'Handle_List', expected)
    assert not call_json('prefab_tool', 'find', widget['prefab'], '--comp', NOTE_TYPE)['matches']


def write_authored_note_prefab(path, *, parent_name='WndList', duplicate=False,
                              prefab_path=AUTHORED_WIDGET_PATH, ini_source=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    nodes = [{'key': 'root', 'name': 'AuthoredScreen', 'parent': None},
             {'key': 'parent', 'name': parent_name, 'parent': 'root'},
             {'key': 'list', 'name': 'Handle_List', 'parent': 'parent'}]
    if duplicate:
        nodes.append({'key': 'duplicate', 'name': 'Handle_List', 'parent': 'parent'})
    graph = {'kind': 'prefab-create-plan', 'root': 'root', 'nodes': nodes,
             'components': [{'key': 'note', 'type': NOTE_TYPE, 'node': 'list',
                             'attrs': {'_objFlags': 16, 'prefabPath': prefab_path,
                                       **({'iniSource': ini_source} if ini_source is not None else {})}}]}
    call_json('prefab_tool', 'create', path, '--plan', '-', '--force', '--allow-unknown', request=graph)


CROSS_SOURCE = 'ui/Config/Default/Templates.ini#Handle_Cross'
CELL_SOURCE = 'ui/Config/Default/Screen.ini#Handle_Cell'


@pytest.fixture
def source_notes(editor_note_conversion):
    ini, manifest, assets, options = editor_note_conversion
    definition = assets.parent.parent / 'engine/cocos2d/core/components/CCNodeLoadPrefabEditorOnly.js'
    with definition.open('a', encoding='utf-8') as stream:
        stream.write(' iniSource:')
    return ini, manifest, assets, options


@pytest.fixture
def shared_definition(source_notes):
    host, manifest, _, options = source_notes
    source = host.parent / 'BaseClassWnd/Search.ini'
    source.parent.mkdir()
    source.write_text('''[Root]
._WndType=WndFrame
._Parent=Normal
Width=400
Height=300
[SearchA]
._WndType=WndContainer
._Parent=Root
Width=80
Height=20
[Contents]
._WndType=Handle
._Parent=SearchA
Width=50
Height=20
[SearchB]
._WndType=WndContainer
._Parent=Root
Width=90
Height=20
''', encoding='gbk')
    for name, node in [('HostA', 'SearchA'), ('HostB', 'SearchB'), ('HostC', 'SearchA')]:
        host.with_name(name + '.ini').write_text(
            f'[{name}]\n._WndType=WndFrame\n._Parent=Normal\n[Slot]\n._WndType=WndWindow\n'
            f'._Parent={name}\nRefPath=BaseClassWnd/Search.ini\nRefNode={node}\n', encoding='gbk')
    save_report(scan(host.parent)[0], manifest.parent)
    return source, manifest, dict(options, preserve_hierarchy=True)


def test_shared_definition_exports_incoming_sections_only_and_preserves_identity(shared_definition):
    source, manifest, options = shared_definition
    directory = options['prefab_root'] / 'BaseClassWnd/Search'
    original = manifest.read_bytes()
    first = automatic_convert(source, dependency_report=manifest, **options)
    assert first.ok, first.report.get('error')
    assert first.prefab_path == directory / 'Search.prefab'
    assert {p.name for p in directory.glob('*.prefab')} == {
        'Search.prefab', 'WidgetSearchA.prefab', 'WidgetSearchB.prefab'}
    assert {w['sourceNode']: len(w['origins']) for w in first.report['widgets']} == {'SearchA': 2, 'SearchB': 1}
    assert all(w['action'] == 'created' and w['shared'] for w in first.report['widgets'])
    assert not any(w['code'] == 'node_load_prefab_host_unresolved' for w in first.report['warnings'])
    assert not call_json('prefab_tool', 'find', first.prefab_path, '--comp', NOTE_TYPE)['matches']
    metas = {p: p.read_bytes() for p in directory.glob('*.prefab.meta')}
    assert len(metas) == 3
    again = automatic_convert(source, dependency_report=manifest.with_name('scan.json'), **options)
    assert again.ok, again.report.get('error')
    assert len(again.report['widgets']) == 2 and all(w['action'] == 'refreshed' for w in again.report['widgets'])
    assert all(p.read_bytes() == content for p, content in metas.items())
    assert manifest.read_bytes() == original


def test_incoming_templates_respect_scope_ai_and_refresh_shared_snapshots(shared_definition):
    from ini_to_prefab.widget_export import load_current_manifest
    source, manifest, options = shared_definition
    client = options['client_root']
    host = source.parent.parent / 'HostB.ini'
    single = manifest.parent / 'single'
    save_report(scan(host)[0], single)
    loaded = load_manifest(single / manifest.name, source, client)
    assert [r['node'] for r in loaded['templates']] == ['SearchB']
    data = json.loads(manifest.read_text(encoding='utf-8'))
    entry = data['interfaces'][host.relative_to(client).as_posix()]
    row, = entry['templates']
    entry['ai_templates'] = [dict(row, resolution='ai_suggestion')]
    entry['templates'] = []
    selected = manifest.parent / 'ai.json'
    selected.write_text(json.dumps(data), encoding='utf-8')
    normal = load_manifest(selected, source, client)
    assert normal['excludedAi'] == 1 and [r['node'] for r in normal['templates']] == ['SearchA']
    reviewed = load_manifest(selected, source, client, include_ai=True)
    assert {r['node'] for r in reviewed['templates']} == {'SearchA', 'SearchB'}
    assert not load_manifest(manifest, source.parent.parent / 'Templates.ini', client)['templates']
    host.write_text(host.read_text(encoding='gbk').replace('SearchB', 'SearchA'), encoding='gbk')
    source.write_text(source.read_text(encoding='gbk').replace('Width=80', 'Width=75'), encoding='gbk')
    current = load_current_manifest(manifest, source, client)
    only, = current['templates']
    assert only['node'] == 'SearchA' and len(only['origins']) == 3
    assert load_manifest(manifest.with_name('scan.json'), source, client)['scanId'] == current['scanId']


def test_incoming_lua_loads_do_not_import_the_hosts_other_templates(shared_definition):
    source, manifest, options = shared_definition
    host = source.parent.parent / 'Screen.ini'
    lua = host.with_suffix('.lua')
    script = lua.read_text(encoding='gbk')
    extra = ' h:AppendItemFromIni("ui/Config/Default/BaseClassWnd/Search.ini", "Contents", "RowC")\n'
    lua.write_text(script.replace('end\n', extra + 'end\n'), encoding='gbk')
    save_report(scan(host)[0], manifest.parent)
    loaded = load_manifest(manifest, source, options['client_root'])
    row, = loaded['templates']
    assert row['node'] == 'Contents' and row['source_path'] == source
    origin, = row['origins']
    assert origin['reverse_reference'] and origin['kind'] == 'lua_load'


def test_adopt_moved_shared_main_and_extracted_widget_only_with_matching_subtree(shared_definition, tmp_path):
    from ini_to_prefab.prefab_output import PrefabPaths
    from ini_to_prefab.toolkit import read_json, write_json
    source, manifest, options = shared_definition
    result = automatic_convert(source, dependency_report=manifest, **options)
    assert result.ok, result.report.get('error')
    paths = PrefabPaths.from_source(source, options['prefab_root'])
    state = paths.state_path(tmp_path / 'tool/state/publications')
    write_json(state, dict(read_json(state), grouped=False))
    main = call_json('prefab_tool', 'info', paths.grouped, '--id', 'all')['objects']
    main_info = main[main[0]['data']['__id__']]['_prefab']['__id__']
    original_id = main[main_info]['fileId']
    call_json('prefab_tool', 'set', paths.grouped, '--id', main_info, '--attr', 'fileId',
              '--value', 'BBBBBBBBBBBBBBBBBBBBBB', '--force')
    foreign = automatic_convert(source, dependency_report=manifest, **options)
    assert not foreign.ok and '迁移目标已被占用' in foreign.report['error']
    call_json('prefab_tool', 'set', paths.grouped, '--id', main_info, '--attr', 'fileId',
              '--value', original_id, '--force')
    widget = paths.grouped.parent / 'WidgetSearchA.prefab'
    metas = {p: p.read_bytes() for p in widget.parent.glob('*.prefab.meta')}
    objects = call_json('prefab_tool', 'info', widget, '--id', 'all')['objects']
    root = objects[0]['data']['__id__']
    child = objects[root]['_children'][0]['__id__']
    info = objects[root]['_prefab']['__id__']

    def set_attr(index, attr, value):
        call_json('prefab_tool', 'set', widget, '--id', index, '--attr', attr, '--value', value, '--force')

    set_attr(root, '_name', 'SearchA')
    set_attr(info, 'fileId', 'AAAAAAAAAAAAAAAAAAAAAA')
    set_attr(child, '_name', 'OtherContents')
    # An extracted root keeps the original section's parent-relative Widget.
    call_json('prefab_tool', 'add-component', widget, '--node', 'SearchA', '--type', 'cc.Widget', '--force')
    call_json('prefab_tool', 'add-component', widget, '--node', 'SearchA', '--type', 'cc.LuaBind',
              '--allow-unknown', '--force', '--set', 'scriptPath=Lua/UI/Extracted.lua')
    blocked = automatic_convert(source, dependency_report=manifest, **options)
    assert not blocked.ok and '无法确认来源' in blocked.report['error']
    assert not read_json(state)['grouped']
    set_attr(child, '_name', 'Contents')
    paths.flat.with_suffix('.prefab.meta').write_bytes(metas[paths.grouped.with_suffix('.prefab.meta')])
    blocked = automatic_convert(source, dependency_report=manifest, **options)
    assert not blocked.ok and '迁移目标已被占用' in blocked.report['error']
    paths.flat.with_suffix('.prefab.meta').unlink()
    again = automatic_convert(source, dependency_report=manifest, **options)
    assert again.ok, again.report.get('error')
    assert read_json(state)['grouped'] and not paths.flat.exists()
    assert all(p.read_bytes() == content for p, content in metas.items())
    refreshed = next(w for w in again.report['widgets'] if w['sourceNode'] == 'SearchA')
    assert refreshed['action'] == 'refreshed' and refreshed['luaBindMerge']['components'] == 1
    assert call_json('prefab_tool', 'find', widget, '--comp', 'cc.LuaBind')['matches']


def test_shared_section_reused_then_refreshed_only_from_defining_ini(source_notes):
    ini, manifest, assets, options = source_notes
    shared = ini.parent / 'BaseClassWnd/Search.ini'
    shared.parent.mkdir()
    shared.write_bytes(ini.with_name('Templates.ini').read_bytes())
    ref = 'RefPath=BaseClassWnd/Search.ini\nRefNode=Handle_Cross\n'
    original = ini.read_text(encoding='gbk').replace('[WndList]\n', '[WndList]\n' + ref)
    ini.write_text(original, encoding='gbk')
    other = ini.with_name('Other.ini')
    other.write_text(original.replace('Screen', 'Other'), encoding='gbk')
    report, _ = scan(other)
    save_report(report, manifest.parent)
    first = automatic_convert(ini, generate_prefab_meta=False, **options)
    assert first.ok, first.report.get('error')
    one, = first.report['widgets']
    asset = options['prefab_root'] / 'BaseClassWnd/Search/WidgetHandle_Cross.prefab'
    assert one['action'] == 'created' and Path(one['prefab']) == asset
    call_json('prefab_tool', 'add-component', asset, '--node', asset.stem, '--type', 'cc.LuaBind',
              '--allow-unknown', '--force', '--set', 'scriptPath=Lua/UI/SharedSearch.lua')
    def snapshot(path):
        return path.read_bytes(), path.stat().st_mtime_ns

    edited = snapshot(asset)
    meta = asset.with_suffix('.prefab.meta')
    assert not meta.exists()
    shared.write_text(shared.read_text(encoding='gbk').replace('Width=80', 'Width=75'), encoding='gbk')
    for iteration in range(2):
        second = automatic_convert(other, dependency_report=manifest, **options)
        assert second.ok, second.report.get('error')
        reused, = second.report['widgets']
        assert reused['action'] == 'reused' and snapshot(asset) == edited
        assert any(w['code'] == 'shared_widget_source_changed' for w in reused['warnings'])
        assert Path(reused['prefab']) == asset and not list(second.prefab_path.parent.glob('Widget*.prefab'))
        editor_note(second.prefab_path, 'WndList', asset.relative_to(assets).as_posix())
        if iteration == 0:
            identity = snapshot(meta)
        assert snapshot(meta) == identity
    refreshed = automatic_convert(shared, **options)
    assert refreshed.ok, refreshed.report.get('error')
    widget, = refreshed.report['widgets']
    assert widget['action'] == 'refreshed' and Path(widget['prefab']) == asset
    assert widget['luaBindMerge']['components'] == 1
    assert snapshot(asset) != edited and snapshot(meta) == identity
    final = automatic_convert(ini, **options)
    assert final.ok and final.report['widgets'][0]['warnings'] == []


@pytest.mark.parametrize('note', ['generated', 'path_only', 'custom'])
def test_shared_lua_load_migrates_only_confirmed_bundle_path(source_notes, monkeypatch, note):
    from ini_to_prefab.shared_widgets import SharedWidgets
    ini, manifest, assets, options = source_notes
    target = ini.parent / 'BaseClassWnd/Templates.ini'
    target.parent.mkdir()
    target.write_bytes(ini.with_name('Templates.ini').read_bytes())
    lua = ini.with_suffix('.lua')
    lua.write_text(lua.read_text(encoding='gbk').replace('Default/Templates', 'Default/BaseClassWnd/Templates'),
                   encoding='gbk')
    report, _ = scan(ini)
    save_report(report, manifest.parent)
    # Produce an actual previous-version bundle and ownership record.
    with monkeypatch.context() as old:
        old.setattr(SharedWidgets, 'discover', lambda self, ini, manifest: manifest)
        first = automatic_convert(ini, dependency_report=manifest, **options)
    assert first.ok, first.report.get('error')
    before, = first.report['widgets']
    private = Path(before['prefab'])
    old_bytes = private.read_bytes()
    _, note_id = editor_note(first.prefab_path, 'Handle_List', private.relative_to(assets).as_posix())
    if note == 'custom':
        call_json('prefab_tool', 'set', first.prefab_path, '--id', note_id, '--attr', 'prefabPath',
                  '--value', AUTHORED_WIDGET_PATH, '--force')
    if note == 'path_only':
        call_json('prefab_tool', 'del-attr', first.prefab_path, '--id', note_id, '--attr', 'iniSource', '--force')
    # No manifest on the migration turn. The old note alone identifies the template.
    migrated = automatic_convert(ini, **options)
    assert migrated.ok, migrated.report.get('error')
    public = options['prefab_root'] / 'BaseClassWnd/Templates/WidgetHandle_Cross.prefab'
    expected = AUTHORED_WIDGET_PATH if note == 'custom' else public.relative_to(assets).as_posix()
    editor_note(migrated.prefab_path, 'Handle_List', expected)
    assert private.read_bytes() == old_bytes
    assert public.is_file()
    if note == 'custom':
        assert not (assets / AUTHORED_WIDGET_PATH).exists()
        assert any(w['code'] == 'shared_widget_custom_path_preserved' for w in migrated.report['warnings'])
    else:
        assert migrated.report['widgets'][0]['action'] == 'created'
        again = automatic_convert(ini, dependency_report=manifest, **options)
        assert again.ok and again.report['widgets'][0]['action'] == 'reused'


def test_nested_public_reference_dedup_and_conflicting_occupant(source_notes):
    ini, _, assets, options = source_notes
    public = ini.parent / 'BaseClassWnd'
    public.mkdir()
    template = ini.with_name('Templates.ini').read_text(encoding='gbk')
    outer, inner = public / 'Outer.ini', public / 'Inner.ini'
    outer.write_text(template + '[InnerHost]\n._WndType=Handle\n._Parent=Handle_Cross\n'
                     'RefPath=BaseClassWnd/Inner.ini\nRefNode=Handle_Cross\n', encoding='gbk')
    inner.write_text(template, encoding='gbk')
    source = 'ui/Config/Default/BaseClassWnd/Outer.ini#Handle_Cross'
    main = options['prefab_root'] / 'Screen.prefab'
    write_authored_note_prefab(main, prefab_path='', ini_source=source)
    result = automatic_convert(ini, **options)
    assert result.ok, result.report.get('error')
    paths = {Path(w['sourceIni']): Path(w['prefab']) for w in result.report['widgets']}
    assert set(paths) == {outer, inner}
    editor_note(paths[outer], 'InnerHost', paths[inner].relative_to(assets).as_posix())
    previous = main.read_bytes()
    wrong = paths[outer]
    wrong.write_bytes(paths[inner].read_bytes())
    failed = automatic_convert(ini, **options)
    assert not failed.ok and '无法确认来源' in failed.report['error']
    assert main.read_bytes() == previous and wrong.read_bytes() == paths[inner].read_bytes()


def test_standalone_package_resolves_shared_sections_without_manifest(interface, tmp_path):
    ini, _, _ = interface
    target = ini.parent / 'BaseClassWnd/Search.ini'
    target.parent.mkdir()
    target.write_bytes(ini.with_name('Templates.ini').read_bytes())
    with ini.open('a', encoding='gbk') as stream:
        stream.write('RefPath=BaseClassWnd/Search.ini\nRefNode=Handle_Cross\n'
                     '[Missing]\n._WndType=WndWindow\n._Parent=Screen\n'
                     'RefPath=BaseClassWnd/Search.ini\nRefNode=Undefined\n')
    package = tmp_path / 'standalone'
    result = automatic_convert(ini, out_root=package)
    assert result.ok, result.report.get('error')
    widget, = result.report['widgets']
    asset = package / 'project/assets/Prefab/BaseClassWnd/Search/WidgetHandle_Cross.prefab'
    assert Path(widget['prefab']) == asset and asset.is_file()
    assert not list(result.prefab_path.parent.glob('Widget*.prefab'))
    assert len(result.report['widgetManifest']['pending']) == 1
    mapping = json.loads((package / 'widgets.json').read_text(encoding='utf-8'))
    assert mapping['unresolvedLoads'][0]['target_node'] == 'Undefined'


def test_shared_widget_does_not_embed_first_hosts_private_widget_path(tmp_path):
    from ini_to_prefab.node_prefab_loads import collect_prefab_loads
    public_ini = 'ui/Config/Default/BaseClassWnd/Search.ini'
    main = dict(input=str(tmp_path / 'Host.ini'), sections={'Host': {}})
    widget = dict(input=str(tmp_path / public_ini), sections={'Search': {}, 'Slot': {'._Parent': 'Search'}})
    public = dict(shared=True, asset_path='Prefab/BaseClassWnd/Search/WidgetSearch.prefab', ini=public_ini,
                  node='Search', origins=[])
    origin = dict(kind='ini_reference', host_ini=public_ini, host_node='Slot', host_path='Search/Slot',
                  host_proven=True, file=public_ini, record_id='slot')
    private = dict(ini='Private.ini', node='Cell', prefab_name='WidgetCell', origins=[origin])
    collect_prefab_loads(main, [(public, widget)], {Path(a['input']): a for a in (main, widget)},
                         dict(templates=[public, private], unresolvedLoads=[]),
                         tmp_path, tmp_path / 'assets/Prefab/Host/Host.prefab')
    note, = widget['nodeLoadPrefabs']['Slot']
    assert note['prefabPath'] is None
    warning, = main['nodeLoadPrefabWarnings']
    assert warning['code'] == 'shared_widget_host_specific_load'
    assert warning['prefabPath'] == 'Prefab/Host/WidgetCell.prefab'


def add_source_note(prefab, owner, source, path):
    call_json('prefab_tool', 'add-component', prefab, '--node', owner, '--type', NOTE_TYPE,
              '--force', '--allow-unknown', '--set', '_objFlags=16',
              '--set', f'prefabPath={json.dumps(path)}', '--set', f'iniSource={json.dumps(source)}')


def write_bound_widget(path, *, missing_clip=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    graph = {
        'kind': 'prefab-create-plan', 'root': 'root', 'assetUuid': '94f9351c-a18f-4156-b7dc-4a1b272b1e55',
        'nodes': [{'key': 'root', 'name': path.stem, 'parent': None},
                  {'key': 'toggle', 'name': 'ToggleSelect', 'parent': 'root'}],
        'components': [{'key': 'bind', 'type': 'cc.LuaBind', 'node': 'root', 'attrs': {
            'scriptPath': 'Lua/UI/Common/Box/UIItemBox.lua', 'variables': [{'$ref': 'variable'}],
            'fadeInClips': [{'__uuid__': 'missing-clip'}] if missing_clip else []}}],
        'objects': [{'key': 'variable', 'type': 'cc.LuaVariable', 'attrs': {
            'name': 'ToggleSelect', '_node': {'$ref': 'root' if missing_clip else 'toggle'}}}],
    }
    call_json('prefab_tool', 'create', path, '--plan', '-', '--force', '--allow-unknown', request=graph)


@pytest.mark.parametrize('generate_meta', [False, True])
def test_batch_keeps_incompatible_authored_widget_and_refreshes_main(source_notes, generate_meta):
    from ini_to_prefab.prefab_batch import run_batch, scan_existing
    from ini_to_prefab.toolkit import read_json, sha256

    ini, _, assets, options = source_notes
    main = options['prefab_root'] / 'Screen.prefab'
    widget = assets / AUTHORED_WIDGET_PATH
    write_authored_note_prefab(main, ini_source=CROSS_SOURCE)
    write_bound_widget(widget)
    nested = 'Prefab/MessageBox/WidgetNested.prefab'
    add_source_note(widget, widget.stem, CELL_SOURCE, nested)
    before = {p: sha256(p) for p in (widget, widget.with_suffix('.prefab.meta'))}
    old_main = sha256(main)
    logs = []
    batch = read_json(run_batch(scan_existing(ini.parent, options['prefab_root']), {main},
                                atlas_output_root=options['atlas_output_root'], generate_prefab_meta=generate_meta,
                                notify=lambda kind, data: logs.append(data) if kind == 'log' else None))
    assert batch['counts'] == {'success': 1}, batch
    item, = batch['items']
    assert item['retainedWidgets'] == [str(widget)]
    report = read_json(Path(item['report']))
    assert report['stages']['publication'] == 'success' and sha256(main) != old_main
    assert all(sha256(p) == digest for p, digest in before.items())
    assert not before.keys() & {Path(f['target']) for f in report['files']}
    assert not (assets / nested).exists()
    _, component = editor_note(main, 'Handle_List', AUTHORED_WIDGET_PATH)
    assert call_json('prefab_tool', 'info', main, '--id', component)['object']['iniSource'] == CROSS_SOURCE
    kept, = report['widgets']
    assert kept['action'] == 'reused' and kept['validation']['errors'] == 0
    assert kept['assetPath'] == AUTHORED_WIDGET_PATH and kept['hostNode'] == 'Handle_List'
    warning, = kept['warnings']
    assert warning['code'] == 'widget_lua_bind_unmatched' and warning in report['warnings']
    assert warning['nodePath'] == widget.stem + '/ToggleSelect'
    assert 'ToggleSelect' in warning['reason'] and 'UIItemBox.lua' in warning['reason']
    assert sum('沿用原 Widget' in line and widget.name in line and 'ToggleSelect' in line for line in logs) == 1
    assert read_json(Path(report['artifacts']['widgets']))['widgets'][0]['warnings'] == [warning]


@pytest.mark.parametrize('missing_clip', [False, True], ids=['missing-node', 'missing-asset'])
def test_manifest_only_reuses_widget_for_node_mismatch(interface, tmp_path, monkeypatch, missing_clip):
    from ini_to_prefab import pipeline
    from ini_to_prefab.toolkit import sha256

    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    ini, _, manifest = interface
    assets = tmp_path / 'project/assets'
    options = dict(prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas', dependency_report=manifest)
    widget = assets / 'Prefab/Screen/WidgetHandle_Cell.prefab'
    write_bound_widget(widget, missing_clip=missing_clip)
    before = sha256(widget)
    result = automatic_convert(ini, **options)
    assert sha256(widget) == before
    if missing_clip:
        assert not result.ok and 'missing-clip' in result.report['error']
        assert not result.prefab_path.exists()
        return
    assert result.ok, result.report.get('error')
    kept, = [w for w in result.report['widgets'] if w.get('action') == 'reused']
    assert Path(kept['prefab']) == widget
    assert (widget.parent / 'WidgetHandle_Cross.prefab').is_file()


def test_manifest_fills_source_and_grouped_bundle_round_trips_without_manifest(source_notes):
    ini, manifest, assets, options = source_notes
    first = automatic_convert(ini, dependency_report=manifest, **options)
    assert first.ok, first.report.get('error')
    widget, = first.report['widgets']
    path = Path(widget['prefab'])
    _, component = editor_note(first.prefab_path, 'Handle_List', path.relative_to(assets).as_posix())
    note = call_json('prefab_tool', 'info', first.prefab_path, '--id', component)['object']
    assert note['iniSource'] == CROSS_SOURCE
    meta = path.with_suffix('.prefab.meta').read_bytes()
    for _ in range(2):
        again = automatic_convert(ini, **options)
        assert again.ok, again.report.get('error')
        assert again.prefab_path == first.prefab_path
        rebuilt, = again.report['widgets']
        assert Path(rebuilt['prefab']) == path and rebuilt['resolution'] == 'existing_prefab'
        assert again.report['visualBindings']['Handle_List']['nodeLoadPrefab']['iniSource'] == CROSS_SOURCE
        assert path.with_suffix('.prefab.meta').read_bytes() == meta


def test_authored_source_allocates_path_and_rebuilds_nested_widget_in_place(source_notes):
    ini, _, assets, options = source_notes
    main = options['prefab_root'] / 'Screen.prefab'
    first = main.with_name('WidgetHandle_Cross.prefab')
    write_authored_note_prefab(main, prefab_path='', ini_source=CROSS_SOURCE)
    write_authored_note_prefab(first, prefab_path='', ini_source=None)
    add_source_note(first, 'AuthoredScreen', CELL_SOURCE, AUTHORED_WIDGET_PATH)
    for iteration in range(2):
        result = automatic_convert(ini, **options)
        assert result.ok, result.report.get('error')
        assert result.prefab_path == main
        assert {Path(w['prefab']) for w in result.report['widgets']} == {first, assets / AUTHORED_WIDGET_PATH}
        assert result.report['visualBindings']['Handle_List']['nodeLoadPrefab']['prefabPath'] == first.relative_to(assets).as_posix()
        assert call_json('prefab_tool', 'find', assets / AUTHORED_WIDGET_PATH, '--name', '^Image_Badge$')['matches']
        if iteration == 0:
            add_source_note(assets / AUTHORED_WIDGET_PATH, Path(AUTHORED_WIDGET_PATH).stem,
                            CROSS_SOURCE, first.relative_to(assets).as_posix())


@pytest.mark.parametrize(('source', 'reason'), [
    ('ui/Config/Default/Deleted.ini#Item', 'ini_missing'),
    ('ui/Config/Default/Templates.ini#Deleted', 'section_missing'),
    ('../outside.ini#Item', 'invalid_ini_source'),
])
def test_missing_source_preserves_note_and_previous_widget(source_notes, source, reason):
    ini, _, assets, options = source_notes
    main = options['prefab_root'] / 'Screen.prefab'
    target = assets / AUTHORED_WIDGET_PATH
    write_authored_note_prefab(main, ini_source=source)
    write_authored_note_prefab(target)
    from ini_to_prefab.toolkit import sha256
    before = sha256(target)
    result = automatic_convert(ini, **options)
    assert result.ok, result.report.get('error')
    assert not result.report.get('widgets') and sha256(target) == before
    _, component = editor_note(main, 'Handle_List', AUTHORED_WIDGET_PATH)
    assert call_json('prefab_tool', 'info', main, '--id', component)['object']['iniSource'] == source
    assert any(w['code'] == 'node_load_prefab_' + reason for w in result.report['warnings'])


def test_authored_outputs_deduplicate_and_conflict_is_atomic(source_notes):
    ini, _, assets, options = source_notes
    main = options['prefab_root'] / 'Screen.prefab'
    path = assets / AUTHORED_WIDGET_PATH
    write_authored_note_prefab(main, ini_source=CROSS_SOURCE)
    add_source_note(main, 'WndList', CROSS_SOURCE, AUTHORED_WIDGET_PATH)
    result = automatic_convert(ini, **options)
    assert result.ok, result.report.get('error')
    widget, = result.report['widgets']
    assert Path(widget['prefab']) == path
    call_json('prefab_tool', 'set', main, '--id', f'Screen/WndList#{NOTE_TYPE}',
              '--attr', 'iniSource', '--value', json.dumps(CELL_SOURCE), '--force')
    from ini_to_prefab.toolkit import sha256
    files = [main, path, main.with_suffix('.prefab.meta'), path.with_suffix('.prefab.meta')]
    before = list(map(sha256, files))
    failed = automatic_convert(ini, **options)
    assert not failed.ok and '动态预制来源冲突' in failed.report['error']
    assert list(map(sha256, files)) == before


@pytest.mark.parametrize('same_target', [True, False])
def test_path_only_note_gets_source_only_for_its_own_target(source_notes, same_target):
    ini, manifest, assets, options = source_notes
    grouped = options['prefab_root'] / 'Screen/Screen.prefab'
    expected = (grouped.parent / 'WidgetHandle_Cross.prefab').relative_to(assets).as_posix()
    path = expected if same_target else AUTHORED_WIDGET_PATH
    write_authored_note_prefab(grouped, prefab_path=path)
    result = automatic_convert(ini, dependency_report=manifest, **options)
    assert result.ok, result.report.get('error')
    _, component = editor_note(grouped, 'Handle_List', path)
    note = call_json('prefab_tool', 'info', grouped, '--id', component)['object']
    assert note.get('iniSource', '') == (CROSS_SOURCE if same_target else '')


def test_unmatched_authored_source_does_not_generate_widget(source_notes):
    ini, _, assets, options = source_notes
    main = options['prefab_root'] / 'Screen.prefab'
    write_authored_note_prefab(main, ini_source=CROSS_SOURCE, parent_name='OtherBranch')
    result = automatic_convert(ini, **options)
    assert result.ok, result.report.get('error')
    assert not result.report.get('widgets') and not (assets / AUTHORED_WIDGET_PATH).exists()
    assert any(w.get('existingIniSource') == CROSS_SOURCE and w['code'].endswith('node_unmatched')
               for w in result.report['warnings'])


def test_authored_copies_in_different_folders_include_template_only_image(source_notes):
    import subprocess
    from PIL import Image
    from ini_to_prefab.toolkit import tool
    ini, _, assets, options = source_notes
    image = options['client_root'] / 'ui/Image/dynamic.png'
    image.parent.mkdir(parents=True)
    Image.new('RGBA', (6, 6), 'red').save(image)
    source = ini.with_name('Templates.ini')
    for key, value in {'._WndType': 'Image', '._Parent': 'Handle_Cross', 'Image': 'ui/Image/dynamic.png',
                       'Width': '6', 'Height': '6'}.items():
        subprocess.run([tool('ini_tool'), 'set', source, 'TemplateImage', key, value], check=True, capture_output=True)
    main = options['prefab_root'] / 'Screen.prefab'
    paths = [AUTHORED_WIDGET_PATH, 'Prefab/Other/' + Path(AUTHORED_WIDGET_PATH).name]
    write_authored_note_prefab(main, ini_source=CROSS_SOURCE, prefab_path=paths[0])
    add_source_note(main, 'WndList', CROSS_SOURCE, paths[1])
    result = automatic_convert(ini, **options)
    assert result.ok, result.report.get('error')
    targets = [Path(w['prefab']) for w in result.report['widgets']]
    assert set(targets) == {assets / p for p in paths}
    assert len({json.loads(p.with_suffix('.prefab.meta').read_text())['uuid'] for p in targets}) == 2
    for path in targets:
        refs = call_json('prefab_tool', 'uuid', path, '--resolve')['refs']
        assert any('dynamic' in ref['asset'] for ref in refs)


def test_rebuild_preserves_authored_editor_note_without_dependency_manifest(editor_note_conversion, tmp_path):
    ini, manifest, assets, options = editor_note_conversion
    prefab = options['prefab_root'] / 'Screen.prefab'
    write_authored_note_prefab(prefab)

    result = automatic_convert(ini, **options)
    assert result.ok, result.report.get('error')
    assert result.prefab_path == prefab
    node_id, _ = editor_note(prefab, 'Handle_List', AUTHORED_WIDGET_PATH)
    binding = result.report['visualBindings']['Handle_List']['nodeLoadPrefab']
    assert binding['source'] == 'existing_prefab' and binding['prefabPath'] == AUTHORED_WIDGET_PATH
    # The generated fileId still identifies the same node after a Creator rename.
    call_json('prefab_tool', 'set', prefab, '--id', node_id, '--attr', '_name', '--value', 'RenamedInCreator', '--force')
    again = automatic_convert(ini, **options)
    assert again.ok, again.report.get('error')
    editor_note(prefab, 'Handle_List', AUTHORED_WIDGET_PATH)

    package = automatic_convert(ini, client_root=options['client_root'], out_root=tmp_path / 'standalone')
    assert package.ok, package.report.get('error')
    assert not call_json('prefab_tool', 'find', package.prefab_path, '--comp', NOTE_TYPE)['matches']

    # Converting with widgets changes the final main Prefab path to a grouped layout.
    relocated = automatic_convert(ini, dependency_report=manifest, **options)
    assert relocated.ok, relocated.report.get('error')
    assert relocated.prefab_path == prefab.parent / 'Screen/Screen.prefab'
    widget, = relocated.report['widgets']
    editor_note(relocated.prefab_path, 'Handle_List', Path(widget['prefab']).relative_to(assets).as_posix())


def test_existing_editor_note_has_priority_and_empty_note_uses_automatic_path(editor_note_conversion):
    ini, manifest, assets, options = editor_note_conversion
    result = automatic_convert(ini, dependency_report=manifest, **options)
    assert result.ok, result.report.get('error')
    prefab = result.prefab_path
    widget, = result.report['widgets']
    widget_prefab = Path(widget['prefab'])
    inferred_path = widget_prefab.relative_to(assets).as_posix()
    _, component_id = editor_note(prefab, 'Handle_List', inferred_path)
    call_json('prefab_tool', 'set', prefab, '--id', component_id, '--attr', 'prefabPath', '--value', '""', '--force')
    editor_note(prefab, 'Handle_List', '')

    fallback = automatic_convert(ini, dependency_report=manifest, **options)
    assert fallback.ok, fallback.report.get('error')
    _, component_id = editor_note(prefab, 'Handle_List', inferred_path)
    call_json('prefab_tool', 'set', prefab, '--id', component_id, '--attr', 'prefabPath',
              '--value', json.dumps(AUTHORED_WIDGET_PATH), '--force')
    call_json('prefab_tool', 'add-component', widget_prefab, '--node', widget['name'], '--type', NOTE_TYPE,
              '--force', '--allow-unknown', '--set', '_objFlags=16',
              '--set', f'prefabPath={json.dumps(AUTHORED_WIDGET_PATH)}')

    result = automatic_convert(ini, dependency_report=manifest, **options)
    assert result.ok, result.report.get('error')
    editor_note(prefab, 'Handle_List', AUTHORED_WIDGET_PATH)
    editor_note(widget_prefab, widget['name'], AUTHORED_WIDGET_PATH)
    warning, = [item for item in result.report['warnings'] if item['code'] == 'node_load_prefab_existing_conflict']
    assert warning['existingPrefabPath'] == warning['prefabPath'] == AUTHORED_WIDGET_PATH
    assert warning['automaticPrefabPath'] == inferred_path


@pytest.mark.parametrize(('parent_name', 'duplicate'), [('OtherBranch', False), ('WndList', True)])
def test_editor_note_needs_a_unique_matching_node(editor_note_conversion, parent_name, duplicate):
    ini, _, _, options = editor_note_conversion
    prefab = options['prefab_root'] / 'Screen.prefab'
    write_authored_note_prefab(prefab, parent_name=parent_name, duplicate=duplicate)

    result = automatic_convert(ini, **options)
    assert result.ok, result.report.get('error')
    assert not call_json('prefab_tool', 'find', prefab, '--comp', NOTE_TYPE)['matches']
    warning, = [item for item in result.report['warnings'] if item['code'] == 'node_load_prefab_existing_node_unmatched']
    assert warning['existingNodePath'] == f'AuthoredScreen/{parent_name}/Handle_List'
    assert warning['existingPrefabPath'] == AUTHORED_WIDGET_PATH and Path(warning['sourcePrefab']) == prefab


def test_editor_note_reports_multiple_and_unresolved_targets(interface, tmp_path):
    ini, client, manifest = interface
    result = automatic_convert(ini, out_root=tmp_path / 'candidate', dependency_report=manifest)
    assert result.ok, result.report.get('error')
    binding = result.report['visualBindings']['Handle_List']['nodeLoadPrefab']
    assert binding['status'] == 'multiple_targets' and len(binding['candidates']) == 2
    assert any(origin['prefabPath'] is None and 'node_expression_unresolved' in origin['reasons']
               for origin in binding['origins'])
    assert not call_json('prefab_tool', 'find', result.prefab_path, '--comp', 'cc.NodeLoadPrefab-EditorOnly')['matches']


def test_legacy_manifest_recovers_only_supplied_origins_from_matching_scan(interface):
    ini, client, manifest = interface
    data = json.loads(manifest.read_text(encoding='utf-8'))
    key = ini.relative_to(client).as_posix()
    entry = data['interfaces'][key]
    entry.pop('unresolved_loads')
    # The supplied list is authoritative even if its paired scan offers more targets.
    entry['templates'] = entry['templates'][:1]
    for origin in entry['templates'][0]['origins']:
        for field in ('host_ini', 'receiver_ini', 'instance_name', 'instance_path'):
            origin.pop(field)
    manifest.write_text(json.dumps(data), encoding='utf-8')
    recovered = load_manifest(manifest, ini, client)
    assert len(recovered['templates']) == 1
    assert recovered['templates'][0]['origins'][0]['receiver_ini'] == key
    assert recovered['unresolvedLoads'][0]['host_node'] == 'Handle_List'
    assert recovered['legacyPending'] == {}
    assert str(manifest.with_name('scan.json')) in {item['path'] for item in recovered['inputs']}
    # A scan from another run must never fill the old manifest's provenance.
    data['scan_id'] += '-other-run'
    manifest.write_text(json.dumps(data), encoding='utf-8')
    fallback = load_manifest(manifest, ini, client)
    assert fallback['legacyPending'] == {key.casefold(): entry['pending']}
    result = automatic_convert(ini, out_root=manifest.parent.parent / 'legacy', dependency_report=manifest)
    assert result.ok, result.report.get('error')
    binding = result.report['visualBindings']['Handle_List']['nodeLoadPrefab']
    assert binding['status'] == 'legacy_manifest_needs_rescan'
    assert binding['pendingRecords'] == entry['pending']


def test_reviewed_cross_file_instance_selects_only_its_actual_widget(tmp_path):
    from ini_to_prefab.node_prefab_loads import bind_prefab_loads, collect_prefab_loads
    from types import SimpleNamespace
    group, source = 'ui/Config/Default/A.ini', 'ui/Config/Default/B.ini'
    def audit(ini, hierarchy):
        return {'input': str(tmp_path / ini), 'sections': {n: {'._Parent': p} for n, p in hierarchy.items()}}
    main = audit(group, {'A': '', 'List': 'A'})
    original = audit(source, {'B': '', 'Parent': 'B', 'Child': 'Parent', 'Slot': 'Child', 'Cell': 'B', 'Other': 'B'})
    parent = audit(source, {'Parent': '', 'Child': 'Parent', 'Slot': 'Child'})
    child = audit(source, {'Child': '', 'Slot': 'Child'})
    def origin(node, path, **extra):
        defaults = dict(host_ini=group, receiver_ini=source, file='A.lua', line=3, kind='lua_load',
                        method='AppendItemFromIni', record_id='load', host_proven=True)
        return dict(defaults | extra, host_node=node, host_path=path)
    def target(node, *origins):
        return dict(node=node, ini=source, prefab_name='Widget' + node, origins=origins)
    mount = origin('List', 'A/List', receiver_ini=group, instance_name='RenamedParent')
    row = target('Parent', mount)
    nested = target('Child', origin('List', 'A/List', receiver_ini=group, instance_name='OtherChild'))
    ai = origin('Slot', 'A/List/RenamedParent/Child/Slot', host_proven=False, reviewed_ai=True)
    templates = [row, nested, target('Cell', ai, origin('Slot', 'A/List/Missing/Child/Slot',
                                          host_proven=False, reviewed_ai=True))]
    def collect():
        collect_prefab_loads(main, [(row, parent), (nested, child)], {tmp_path/group: main, tmp_path/source: original},
                             {'templates': templates, 'unresolvedLoads': []}, tmp_path,
                             tmp_path/'assets/Prefab/A/A.prefab')
    collect()
    assert child.get('nodeLoadPrefabs', {}) == {}
    fact, = parent['nodeLoadPrefabs']['Slot']
    assert fact['source'] == 'reviewed_ai' and fact['prefabPath'] == 'Prefab/A/WidgetCell.prefab'
    assert any('Missing' in w['host_path'] for w in main['nodeLoadPrefabWarnings'])
    templates.append(target('Other', origin('Slot', ai['host_path'])))
    collect()
    builder = SimpleNamespace(report={'warnings': []}, visual_bindings={})
    bind_prefab_loads(builder, parent)
    assert builder.visual_bindings['Slot']['nodeLoadPrefab']['status'] == 'multiple_targets'
    assert child.get('nodeLoadPrefabs', {}) == {}


def test_nested_load_on_returned_content_with_implicit_instance_name(interface, tmp_path):
    ini, client, manifest = interface
    ini.with_suffix('.lua').write_text('''function Draw()
 local wnd=Station.Lookup("Normal/Screen"):Lookup("WndList")
 local row=wnd:AppendContentFromIni("ui/Config/Default/Screen.ini", "WndList")
 row:Lookup("", ""):AppendItemFromIni("ui/Config/Default/Templates.ini", "Handle_Cross")
end
''', encoding='gbk')
    report, _ = scan(ini)
    save_report(report, manifest.parent)
    creation, = [record for record in report['records'] if record['method'] == 'AppendContentFromIni']
    assert creation['relations'][0]['instance_path'] == 'Screen/WndList/WndList'
    assert creation['relations'][0]['instance_name'] == ''
    result = automatic_convert(ini, out_root=tmp_path / 'nested', dependency_report=manifest)
    assert result.ok, result.report.get('error')
    widget, = [w for w in result.report['widgets'] if w['sourceNode'] == 'WndList']
    assert widget['visualBindings']['Handle_List']['nodeLoadPrefab']['candidates'] == ['Prefab/Screen/WidgetHandle_Cross.prefab']
    assert 'nodeLoadPrefab' not in result.report['visualBindings'].get('Handle_List', {})


def test_ini_reference_annotates_definition_but_cache_does_not_create_a_load(tmp_path):
    from types import SimpleNamespace
    from ini_to_prefab.node_prefab_loads import bind_prefab_loads, collect_prefab_loads
    ini = 'ui/Config/Default/Source.ini'
    sections = {'Screen': {}, 'Host': {'._Parent': 'Screen'}}
    main = {'input': str(tmp_path / ini), 'sections': sections}
    widget = {'input': str(tmp_path / ini), 'sections': {'Host': {}}}
    fields = dict(host_ini=ini, receiver_ini=ini, host_node='Host', host_path='Screen/Host',
                  host_proven=True, line=9, file=ini, record_id='reference')
    note = dict(fields, kind='ini_reference', method='RefPath/RefNode')
    cache = dict(fields, kind='template_cache', method='CreateItemData')
    rows = [dict(ini=ini, node='Cell', prefab_name='WidgetCell', origins=[note]),
            dict(ini=ini, node='Other', prefab_name='WidgetOther', origins=[cache])]
    collect_prefab_loads(main, [({'node': 'Host'}, widget)], {tmp_path / ini: main},
                         {'templates': rows, 'unresolvedLoads': []}, tmp_path, tmp_path / 'assets/Prefab/Screen.prefab')
    for audit in (main, widget):
        builder = SimpleNamespace(report={'warnings': []}, visual_bindings={}, visual_assets={'hdCapabilities': {}})
        bind_prefab_loads(builder, audit)
        binding = builder.visual_bindings['Host']['nodeLoadPrefab']
        assert binding['status'] == 'component_unavailable' and binding['candidates'] == ['Prefab/WidgetCell.prefab']
