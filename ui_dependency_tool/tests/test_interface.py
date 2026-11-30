from pathlib import Path
import json

from ui_dependency_tool.scanner import scan
from ui_dependency_tool.report import save_report, sources_for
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
