from pathlib import Path
import json

from ui_dependency_tool.scanner import scan
from ui_dependency_tool.report import save_report, sources_for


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
