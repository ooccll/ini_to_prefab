from pathlib import Path

import pytest

from ini_to_prefab.audit import audit_ini
from ini_to_prefab.core import ConversionOptions, PrefabBuilder, _load_colors, create_migration_plan
from ini_to_prefab.toolkit import write_json
from ini_to_prefab.visual import prepare_visual_assets
from test_visual import Resolver


FONT_UUID = '0367ddad-800f-43e1-84af-0c19d206589f'


@pytest.fixture
def hd_font_project(tmp_path):
    product = tmp_path / 'JX3Client'
    project = product / 'Tools/CocosCreator/project_hd'
    engine = project.parent / 'engine'
    write_json(project / 'project.json', {'version': '2.4.9', 'ui_solution': 'hd'})
    write_json(engine / 'package.json', {'version': '2.4.9'})
    component = engine / 'cocos2d/core/components/CCLabelExt.js'
    component.parent.mkdir(parents=True)
    component.write_text('fontSchemeId: 0, fontSchemeColorName: ""', encoding='utf-8')
    parser = project / 'packages/creator-luacpp-support/core/parser'
    parser.mkdir(parents=True)
    (parser / 'Label.js').write_text(
        'cc.LabelExt FontSchemes.labelReference FontSchemes.labelColor', encoding='utf-8')
    (parser / 'FontSchemes.js').write_text('labelReference getSchemeStyle', encoding='utf-8')
    source = tmp_path / 'client'
    for ui in [source / 'ui', product / 'JX3Native/ui']:
        elem = ui / 'Scheme/Elem'
        elem.mkdir(parents=True)
        (elem / 'Font.ini').write_bytes(
            b'[22]\r\nFontID=0\r\nColor=white\r\nBorderSize=1\r\nBorderColor=black\r\n'
            b'ProjectionSize=2\r\nProjectionColor=black\r\n')
        (elem / 'fontlist.ini').write_bytes(b'[0]\r\nFile=ui/Font/example.ttf\r\nSize=20\r\n')
        (elem / 'Color.txt').write_bytes(
            b'Name\tR\tG\tB\r\nwhite\t240\t240\t240\r\nblack\t0\t0\t0\r\n'
            b'red6\t255\t27\t27\r\nRED6\t239\t55\t12\r\n')
    source_font = source / 'ui/Font/example.ttf'
    source_font.parent.mkdir()
    source_font.write_bytes(b'test font bytes')
    fonts = project / 'assets/Fonts'
    fonts.mkdir(parents=True)
    for name, data, uuid in [('example.ttf', source_font.read_bytes(), FONT_UUID),
                             ('fzht_GBK.TTF', b'fallback', 'ef8a26b9-cbe0-45cd-ad34-21230a241cff')]:
        (fonts / name).write_bytes(data)
        write_json(fonts / (name + '.meta'), {'uuid': uuid, 'importer': 'ttf-font'})
    return source, project, product / 'JX3Native/ui/Scheme/Elem'


def build_label(tmp_path, source, project, **overrides):
    sections = {'Root': {'._WndType': 'WndFrame'}, 'Label': {
        '._WndType': 'Text', '._Parent': 'Root', '$Text': 'example',
        'OrgText': '1', 'FontScheme': '22', **overrides}}
    assets = prepare_visual_assets(
        [{'sections': sections, 'visual': {'nodes': {}}}],
        source, tmp_path / 'old', tmp_path / 'asset-stage', project / 'assets/Fonts')
    report = {'warnings': []}
    objects = PrefabBuilder('Root', sections, report, Resolver(), visual_assets=assets,
                            colors=_load_colors(source / 'ui/Scheme/Elem/Color.txt')).build()
    extension = next((o for o in objects if o.get('__type__') == 'cc.LabelExt'), None)
    return objects, extension, report


def test_named_color_uses_first_row_and_follows_interactive_label(tmp_path, hd_font_project):
    source, project, _ = hd_font_project
    objects, extension, report = build_label(tmp_path, source, project, FontColor='RED6', EventID='1')
    assert extension['fontSchemeId'] == 22 and extension['fontSchemeColorName'] == 'RED6'
    assert not extension['fontSchemeUseNodeColor']
    assert all(extension['_gradientColor_' + corner]['r'] == 255 for corner in ('bl', 'br', 'tl', 'tr'))
    label = next(o for o in objects if o.get('__type__') == 'cc.Label')
    assert label['node'] == extension['node']
    node = objects[label['node']['__id__']]
    assert node['_name'] == 'Label__text'
    assert [node['_color'][k] for k in 'rgb'] == [255, 27, 27]
    assert label['_fontSize'] == 20 and label['_N$file'] == {'__uuid__': FONT_UUID}
    component_types = {objects[ref['__id__']]['__type__'] for ref in node['_components']}
    assert {'cc.LabelOutline', 'cc.LabelShadow'}.isdisjoint(component_types)
    assert not report['warnings']


def test_mismatched_scheme_keeps_static_font_with_independent_named_color(tmp_path, hd_font_project):
    source, project, elem = hd_font_project
    (elem / 'Font.ini').write_bytes((elem / 'Font.ini').read_bytes().replace(b'BorderSize=1', b'BorderSize=2'))
    objects, extension, report = build_label(tmp_path, source, project, FontColor='red6')
    assert extension['fontSchemeId'] == -1 and extension['fontSchemeColorName'] == 'red6'
    node = objects[extension['node']['__id__']]
    assert {objects[ref['__id__']]['__type__'] for ref in node['_components']} == {
        'cc.Label', 'cc.LabelExt', 'cc.LabelOutline', 'cc.LabelShadow'}
    assert any(w['code'] == 'hd_font_scheme_static' for w in report['warnings'])


def test_fallback_font_does_not_bind_an_incompatible_scheme(tmp_path, hd_font_project):
    source, project, _ = hd_font_project
    (source / 'ui/Font/example.ttf').write_bytes(b'unavailable font in target')
    objects, extension, report = build_label(tmp_path, source, project)
    assert extension is None
    assert next(o for o in objects if o.get('__type__') == 'cc.Label')['_N$file'] == {
        '__uuid__': 'ef8a26b9-cbe0-45cd-ad34-21230a241cff'}
    assert any(w['code'] == 'hd_font_scheme_static' for w in report['warnings'])


def test_old_project_does_not_generate_label_extension(tmp_path, hd_font_project):
    source, project, _ = hd_font_project
    write_json(project / 'project.json', {'version': '2.4.9', 'ui_solution': 'mb'})
    _, extension, _ = build_label(tmp_path, source, project, FontColor='red6')
    assert extension is None


def test_direct_plan_uses_existing_ttf_uuid_without_staging_fonts(hd_font_project):
    source, project, elem = hd_font_project
    ini = source / 'ui/Config/Default/Screen.ini'
    ini.parent.mkdir(parents=True)
    ini.write_bytes(b'[Screen]\r\n._WndType=WndFrame\r\nWidth=100\r\nHeight=100\r\n'
                    b'[Title]\r\n._WndType=Text\r\n._Parent=Screen\r\nFontScheme=22\r\n'
                    b'FontColor=RED6\r\n$Text=title\r\nOrgText=1\r\n')
    audit = audit_ini(ini)
    # Source renderer needs a real TTF for measurements. Supply the measured font
    # style here while keeping the resource and plan checks at their normal entry.
    audit['visual']['nodes']['Title']['text'].update(
        fontSize=20, color=[255, 27, 27, 255], stroke=1, strokeColor=[0, 0, 0, 255],
        shadow=2, shadowColor=[0, 0, 0, 255])
    options = ConversionOptions(ini, project / 'assets/Prefab', source, font_uuid=FONT_UUID)
    plan = create_migration_plan(options, audit)
    components = plan['graphPlan']['components']
    extension = next(c for c in components if c['type'] == 'cc.LabelExt')
    assert extension['attrs']['fontSchemeId'] == 22
    assert extension['attrs']['fontSchemeColorName'] == 'RED6'
    assert {'cc.LabelOutline', 'cc.LabelShadow'}.isdisjoint(c['type'] for c in components)
    assert any(Path(record['path']) == elem / 'Font.ini' for record in plan['resources'])
