from pathlib import Path
import json

from ui_dependency_tool.scanner import scan
from ui_dependency_tool.report import refresh_conversion_report, save_report, sources_for
import pytest


def test_single_ini_limits_lua_and_exports_target_only_template(tmp_path):
    root = tmp_path / 'client/ui/Config/Default'
    root.mkdir(parents=True)
    (root / 'Panel.ini').write_text('[Panel]\n._WndType=WndFrame\n._Parent=Normal\n[Mod]\n._WndType=Handle\n._Parent=Panel\n', encoding='gbk')
    (root / 'Panel.lua').write_text('local INI="ui/Config/Default/Panel.ini"\nfunction Draw(h) h:AppendItemFromIni(INI,"Mod") end\n', encoding='gbk')
    (root / 'Unrelated.lua').write_text('h:AppendItemFromIni("ui/Config/Default/Panel.ini","Mod")', encoding='gbk')
    report, sources = scan(root / 'Panel.ini')
    assert report['scan_mode'] == 'interface'
    assert report['analyzed_lua'] == ['ui/Config/Default/Panel.lua']
    assert report['summary']['lua_files'] == 1 and report['summary']['indexed_lua_files'] == 2
    assert 'AppendItemFromIni' in sources.read('ui/Config/Default/Unrelated.lua', check_hash=True)
    assert len(report['records']) == 1 and report['records'][0]['status'] == 'unresolved'
    out = tmp_path / 'output'
    save_report(report, out)
    manifest = json.loads((out / 'conversion-manifest.json').read_text(encoding='utf-8'))
    interface = manifest['interfaces']['ui/Config/Default/Panel.ini']
    assert len(interface['templates']) == 1
    assert interface['templates'][0]['node'] == 'Mod'
    assert not interface['templates'][0]['origins'][0]['host_proven']
    assert sources_for(report).selected_ini == root / 'Panel.ini'


def test_single_ini_literal_dependencies_and_recursive_references(tmp_path):
    root = tmp_path / 'client/ui/Config/Default'
    root.mkdir(parents=True)
    script = root.parent.parent / 'Script'
    script.mkdir()
    (root / 'A.ini').write_text('[A]\n._WndType=WndFrame\nRefPath=ui/Config/Default/B.ini\nRefNode=Used\n', encoding='gbk')
    (root / 'B.ini').write_text('[Used]\n._WndType=WndWindow\nRefPath=ui/Config/Default/C.ini\nRefNode=Leaf\n[Unused]\n._WndType=WndWindow\nRefPath=Bad.ini\nRefNode=Bad\n', encoding='gbk')
    (root / 'C.ini').write_text('[Leaf]\n._WndType=WndWindow\n', encoding='gbk')
    (root / 'A.lua').write_text('dofile("ui/Script/Helper.lua")', encoding='gbk')
    with (root / 'A.lua').open('a', encoding='gbk') as out:
        out.write('\n-- dofile("ui/Script/Unrelated.lua")\n')
    (script / 'Unrelated.lua').write_text('bad:AppendItemFromIni("bad.ini","Bad")', encoding='gbk')
    (script / 'Helper.lua').write_text('function f(h) h:AppendItemFromIni("ui/Config/Default/C.ini","Leaf") end', encoding='gbk')
    report, _ = scan(root / 'A.ini')
    assert len(report['analyzed_lua']) == 2
    assert report['lua_dependencies'] == {'ui/Config/Default/A.lua': ['ui/Script/Helper.lua']}
    refs = [r for r in report['records'] if r['kind'] == 'ini_reference']
    assert len(refs) == 2
    assert all(r['status'] == 'resolved' for r in refs)
    assert not any('Bad.ini' in r['source'] for r in refs)


@pytest.mark.parametrize('selected_name', ['conversion-manifest.json', 'scan.json', 'copied-manifest.json',
                                          'copied-scan.json', 'scan-with-unrelated-companion'])
def test_refresh_conversion_report_updates_nested_inputs(tmp_path, selected_name):
    from ui_dependency_tool.manifest import build_manifest

    root = tmp_path / 'client/ui/Config/Default'
    root.mkdir(parents=True)
    main = root / 'Main.ini'
    middle = root / 'Middle.ini'
    leaves = [root / 'First.ini', root / 'Second.ini']
    main.write_text('[Main]\n._WndType=WndFrame\nRefPath=Middle.ini\nRefNode=Content\n', encoding='utf-8')
    middle.write_text('[Content]\n._WndType=WndWindow\n' + ''.join(
        f'[{leaf.stem}]\n._Parent=Content\nRefPath={leaf.name}\nRefNode=Item\n' for leaf in leaves
    ), encoding='utf-8')
    for leaf in leaves:
        leaf.write_text('[Item]\n._WndType=WndWindow\n', encoding='utf-8')
    (root / 'Other.ini').write_text('[Other]\n._WndType=WndFrame\n', encoding='utf-8')
    report, _ = scan(root)
    output = tmp_path / 'out'
    save_report(report, output, incremental=True)
    selected = output / selected_name
    read = lambda path: json.loads(path.read_text(encoding='utf-8'))
    old_manifest = read(output / 'conversion-manifest.json')
    if selected_name.startswith('copied-'):
        selected = tmp_path / selected_name
        original = output / ('scan.json' if selected_name.endswith('scan.json') else 'conversion-manifest.json')
        selected.write_bytes(original.read_bytes())
    elif selected_name == 'scan-with-unrelated-companion':
        selected = output / 'scan.json'
        old_manifest['scan_id'] = 'unrelated'
        (output / 'conversion-manifest.json').write_text(json.dumps(old_manifest), encoding='utf-8')
    selected.write_bytes(b'\xef\xbb\xbf' + selected.read_bytes())

    for leaf in leaves:
        leaf.write_text('[Item]\n._WndType=WndWindow\nWidth=33\n', encoding='utf-8')
    refresh_conversion_report(selected, main, stale_source=leaves[0])
    result = read(selected)
    new_manifest = build_manifest(result) if 'records' in result else result
    prefix = 'ui/Config/Default/'
    assert new_manifest['interfaces'][prefix + 'Other.ini'] == old_manifest['interfaces'][prefix + 'Other.ini']
    for leaf in leaves:
        key = prefix + leaf.name
        assert new_manifest['interfaces'][prefix + 'Middle.ini']['inputs'][key] != old_manifest['interfaces'][prefix + 'Middle.ini']['inputs'][key]
        assert new_manifest['interfaces'][prefix + 'Middle.ini']['inputs'][key] == new_manifest['interfaces'][key]['inputs'][key]
    if selected_name.startswith('copied-') or selected_name == 'scan-with-unrelated-companion':
        assert read(output / 'conversion-manifest.json') == old_manifest
    else:
        assert read(output / 'scan.json')['scan_id'] == read(output / 'conversion-manifest.json')['scan_id'] == new_manifest['scan_id']


def test_directory_manifest_can_export_known_templates_with_unknown_host(tmp_path):
    from ui_dependency_tool.manifest import build_manifest
    root = tmp_path / 'client/ui/Config/Default'
    root.mkdir(parents=True)
    (root / 'A.ini').write_text('[A]\n._WndType=WndFrame\n[Mod]\n._WndType=Handle\n._Parent=A\n', encoding='gbk')
    (root / 'A.lua').write_text('function Draw(h) h:AppendItemFromIni("ui/Config/Default/A.ini","Mod") end', encoding='gbk')
    report, _ = scan(root)
    manifest = build_manifest(report)
    row, = manifest['interfaces']['ui/Config/Default/A.ini']['templates']
    assert row['node'] == 'Mod'
    assert row['origins'][0]['host_proven'] is False


def test_default_subdirectory_keeps_selected_scope_and_cross_directory_access(tmp_path):
    from ui_dependency_tool.source import default_path
    from ui_dependency_tool.manifest import build_manifest
    root = tmp_path / 'client/ui/Config/Default'
    selected = root / 'ChatPanel/SubPage'
    selected.mkdir(parents=True)
    script = root.parent.parent / 'Script'
    script.mkdir()
    ini = selected / 'Panel.ini'
    ini.write_text('[Panel]\n._WndType=WndFrame\n', encoding='gbk')
    (selected / 'Panel.lua').write_text('dofile("ui/Script/Shared.lua")\nh:AppendItemFromIni("ui/Config/Default/Templates.ini","Mod")', encoding='gbk')
    (script / 'Shared.lua').write_text('function helper(h) h:AppendItemFromIni("ui/Config/Default/Templates.ini","Mod") end', encoding='gbk')
    (root / 'Templates.ini').write_text('[Mod]\n._WndType=Handle\n', encoding='gbk')
    (root / 'Unrelated.ini').write_text('[Unrelated]\n._WndType=WndFrame\nRefPath=Missing.ini\nRefNode=Missing\n', encoding='gbk')
    (root / 'Unrelated.lua').write_text('h:AppendItemFromIni("Missing.ini","Missing")', encoding='gbk')
    assert default_path(selected) == root
    report, sources = scan(selected)
    assert report['scan_mode'] == 'subdirectory'
    assert report['selected_directory'] == 'ui/Config/Default/ChatPanel/SubPage'
    assert report['entry_ini'] == ['ui/Config/Default/ChatPanel/SubPage/Panel.ini']
    assert set(report['analyzed_lua']) == {'ui/Config/Default/ChatPanel/SubPage/Panel.lua', 'ui/Script/Shared.lua'}
    assert report['lua_dependencies'] == {'ui/Config/Default/ChatPanel/SubPage/Panel.lua': ['ui/Script/Shared.lua']}
    assert len(report['records']) == 2
    assert all('Unrelated' not in r['file'] for r in report['records'])
    assert sources.ini('ui/Config/Default/Templates.ini') is not None
    assert sources_for(report).selected_directory == selected
    manifest = build_manifest(report)
    assert 'ui/Config/Default/Unrelated.ini' not in manifest['interfaces']
    assert len(manifest['interfaces'][report['entry_ini'][0]]['templates']) == 1
    full, _ = scan(root)
    assert full['scan_id'] != report['scan_id']
    assert full['lua_dependencies'] == report['lua_dependencies']
    assert len(full['records']) > len(report['records'])


def test_empty_default_subdirectory_does_not_scan_other_interfaces(tmp_path):
    root = tmp_path / 'client/ui/Config/Default'
    selected = root / 'Empty'
    selected.mkdir(parents=True)
    (root / 'Other.lua').write_text('h:AppendItemFromIni("Bad.ini","Bad")', encoding='gbk')
    report, _ = scan(selected)
    assert report['summary']['records'] == 0
    assert report['analyzed_lua'] == [] and report['analyzed_ini'] == []


@pytest.mark.parametrize('scope', ['default', 'subdirectory'])
def test_directory_scans_follow_ini_scripts_and_ignore_orphans(tmp_path, scope):
    root = tmp_path / 'client/ui/Config/Default'
    panel = root / 'Panel'
    panel.mkdir(parents=True)
    public = root.parent.parent / 'Script'
    public.mkdir()
    prefix = 'ui/Config/Default/Panel/'
    for name in ('Main', 'Fallback', 'Static'):
        (panel / f'{name}.ini').write_text(f'[{name}]\n._WndType=WndFrame\n', encoding='utf-8')
    (panel / 'Main.lua').write_text(
        f'require("Shared")\nh:AppendItemFromIni("{prefix}Main.ini", "Main")\n', encoding='utf-8')
    (panel / 'FallbackController.lua').write_text(
        f'dofile("ui/Script/Shared.lua")\noh:AppendItemFromIni("{prefix}Fallback.ini", "Fallback")\n', encoding='utf-8')
    (panel / 'ExtraMain.lua').write_text(f'h:AppendItemFromIni("{prefix}Main.ini", "Main")\n', encoding='utf-8')
    (panel / 'CommentOnly.lua').write_text(
        f'-- "{prefix}Fallback.ini"\nh:AppendItemFromIni("OtherFallback.ini", "Other")\n', encoding='utf-8')
    (public / 'Shared.lua').write_text('loadfile("Leaf.lua")\nh:AppendItemFromData(items)\n', encoding='utf-8')
    (public / 'Leaf.lua').write_text('h:AppendItemFromData(items)\n', encoding='utf-8')
    (public / 'Unused.lua').write_text('h:AppendItemFromData(items)\nfunction broken(\n', encoding='utf-8')

    report, sources = scan(root if scope == 'default' else panel)
    shared_scripts = {'ui/Script/Shared.lua', 'ui/Script/Leaf.lua'}
    analyzed = {prefix + 'Main.lua', prefix + 'FallbackController.lua', *shared_scripts}
    assert set(report['entry_ini']) == {prefix + name + '.ini' for name in ('Main', 'Fallback', 'Static')}
    assert set(report['interface_lua'][prefix + 'Main.ini']) == {prefix + 'Main.lua', *shared_scripts}
    assert set(report['interface_lua'][prefix + 'Fallback.ini']) == {prefix + 'FallbackController.lua', *shared_scripts}
    assert not report['interface_lua'].get(prefix + 'Static.ini')
    assert set(report['analyzed_lua']) == analyzed
    assert sorted(row['file'] for row in report['records']) == sorted(analyzed)
    assert report['summary']['lua_files'] == 4 and report['summary']['indexed_lua_files'] == 7
    assert not any(warning['path'].endswith('Unused.lua') for warning in report['warnings'])
    assert 'OtherFallback.ini' in sources.read(prefix + 'CommentOnly.lua', check_hash=True)
    assert 'AppendItemFromData' in sources.read('ui/Script/Unused.lua', check_hash=True)


def test_partial_rescan_drops_dependency_after_last_ini_stops_using_it(tmp_path):
    from ui_dependency_tool.report import dynamic_load_groups
    root = tmp_path / 'client/ui/Config/Default'
    root.mkdir(parents=True)
    public = root.parent.parent / 'Script'
    public.mkdir()
    shared = public / 'Shared.lua'
    call = 'h:AppendItemFromData(items)\n'
    shared.write_text(call, encoding='utf-8')
    for name in ('First', 'Second'):
        (root / f'{name}.ini').write_text(f'[{name}]\n._WndType=WndFrame\n', encoding='utf-8')
        (root / f'{name}.lua').write_text('dofile("ui/Script/Shared.lua")\n' + call, encoding='utf-8')

    output = tmp_path / 'out'
    report, _ = scan(root)
    save_report(report, output, incremental=True)
    shared_path = 'ui/Script/Shared.lua'
    shared_id, = [row['id'] for row in report['records'] if row['file'] == shared_path]

    (root / 'First.lua').write_text(call, encoding='utf-8')
    refreshed, _ = scan(root / 'First.ini')
    save_report(refreshed, output, incremental=True)
    groups = dynamic_load_groups(refreshed)
    assert shared_id not in groups['ui/Config/Default/First.ini']
    assert shared_id in groups['ui/Config/Default/Second.ini']

    (root / 'Second.lua').write_text(call, encoding='utf-8')
    refreshed, _ = scan(root / 'Second.ini')
    save_report(refreshed, output, incremental=True)
    assert shared_path not in refreshed['analyzed_lua']
    assert all(row['id'] != shared_id for row in refreshed['records'])
    assert shared_path in {entry['path'] for entry in refreshed['files']}


def test_default_like_sibling_is_rejected_and_parent_shortcuts_preserved(tmp_path):
    from ui_dependency_tool.source import Sources, default_path
    root = tmp_path / 'client/ui/Config/Default'
    root.mkdir(parents=True)
    wrong = root.with_name('DefaultBackup') / 'Child'
    wrong.mkdir(parents=True)
    with pytest.raises(ValueError):
        Sources(wrong)
    for path in (root, root.parent.parent, root.parent.parent.parent, tmp_path):
        assert default_path(path) == root
        assert Sources(path).selected_directory is None
