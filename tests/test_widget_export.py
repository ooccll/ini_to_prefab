from __future__ import annotations

import json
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
    loaded = load_manifest(manifest, ini, client)
    assert len(loaded['templates']) == 2
    assert len({r['prefab_name'] for r in loaded['templates']}) == 2
    assert len(loaded['pending']) == 1
    ini.with_suffix('.lua').write_text('-- changed', encoding='gbk')
    with pytest.raises(ValueError, match='changed'):
        load_manifest(manifest, ini, client)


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
    result = automatic_convert(ini, out_root=tmp_path / 'package', dependency_report=manifest)
    assert result.ok, result.report
    assert result.prefab_path.parent.name == 'Screen'
    assert len(result.report['widgets']) == 2
    mapping = json.loads(result.prefab_path.with_suffix('.widgets.json').read_text(encoding='utf-8'))
    assert mapping['mainPrefab'] == 'Screen.prefab'
    assert len(mapping['widgets']) == 2
    for widget in result.report['widgets']:
        prefab = Path(widget['prefab'])
        assert prefab.parent == result.prefab_path.parent
        assert prefab.name.startswith('Widget')
        tree = call_json('prefab_tool', 'tree', prefab)
        assert call_json('prefab_tool', 'validate', prefab).get('errors', 0) == 0
        matches = call_json('prefab_tool', 'find', prefab, '--name', '^' + widget['name'] + '$')['matches']
        assert len(matches) == 1
        if widget['sourceNode'] == 'Handle_Cell':
            assert len(call_json('prefab_tool', 'find', prefab, '--name', '^Image_Badge$')['matches']) == 1
            assert not call_json('prefab_tool', 'find', prefab, '--name', '^Sibling$')['matches']
        assert prefab.with_suffix('.prefab.meta').is_file()


def test_widget_failure_does_not_publish_main(interface, tmp_path):
    ini, client, manifest = interface
    data = json.loads(manifest.read_text(encoding='utf-8'))
    data['interfaces']['ui/Config/Default/Screen.ini']['templates'][0]['node'] = 'Missing'
    manifest.write_text(json.dumps(data), encoding='utf-8')
    assets = tmp_path / 'project/assets'
    result = automatic_convert(ini, prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas', dependency_report=manifest)
    assert not result.ok
    assert not (assets / 'Prefab/Screen/Screen.prefab').exists()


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
    assert Path(result.report['artifacts']['widgetMapping']).is_file()
    again = automatic_convert(ini, **kwargs)
    assert again.ok, again.report
    assert all(path.with_suffix('.prefab.meta').read_bytes() == value for path, value in metas.items())
    assert Path(again.report['artifacts']['widgets']).is_file()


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
