from pathlib import Path
import pytest

from ini_to_prefab import toolkit
from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.publication import Publication
from ini_to_prefab.visual import prepare_visual_assets, path_key
from ini_to_prefab.toolkit import sha256, write_json
from test_visual import _fallback_font_fixture, Resolver


def hashes(root):
    return {p.relative_to(root).as_posix(): sha256(p) for p in root.rglob('*') if p.is_file()}


@pytest.mark.parametrize('broken', ['file', 'meta', 'uuid', 'importer'])
def test_invalid_matching_font_falls_back_without_repairing_it(tmp_path, monkeypatch, broken):
    client, source, fonts, _, audit = _fallback_font_fixture(tmp_path, monkeypatch)
    match = fonts / 'same.ttf'
    match.write_bytes(source.read_bytes())
    meta = Path(str(match) + '.meta')
    write_json(meta, {'uuid': '24c1d6bf-8bd1-4f60-a000-65990e3b9772', 'importer': 'ttf-font'})
    if broken == 'file': match.unlink()
    elif broken == 'meta': meta.unlink()
    elif broken == 'uuid': write_json(meta, {'uuid': 'invalid', 'importer': 'ttf-font'})
    else: write_json(meta, {'uuid': '24c1d6bf-8bd1-4f60-a000-65990e3b9772', 'importer': 'sprite-frame'})
    before = hashes(fonts)
    result = prepare_visual_assets([audit], client, tmp_path/'old', tmp_path/'stage/assets', fonts)
    assert result['fonts'][path_key(source)]['fallback']
    assert hashes(fonts) == before


def test_nested_matching_font_uses_top_level_fallback(tmp_path, monkeypatch):
    client, source, fonts, fallback, audit = _fallback_font_fixture(tmp_path, monkeypatch)
    match = fonts / 'Nested/same.ttf'
    match.parent.mkdir()
    match.write_bytes(source.read_bytes())
    write_json(Path(str(match) + '.meta'), {'uuid': '24c1d6bf-8bd1-4f60-a000-65990e3b9772', 'importer': 'ttf-font'})
    result = prepare_visual_assets([audit], client, tmp_path/'old', tmp_path/'stage/assets', fonts)
    assert result['fonts'][path_key(source)]['path'] == str(fallback.resolve())
    assert result['fonts'][path_key(source)]['fallbackReason'] == 'missing_matching_cocos_font'


@pytest.mark.parametrize('source_missing', [True, False])
def test_missing_source_or_default_font_mapping_uses_fzht(tmp_path, monkeypatch, source_missing):
    client, source, fonts, _, audit = _fallback_font_fixture(tmp_path, monkeypatch)
    if source_missing:
        source.unlink()
    else:
        monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
        audit['visual']['nodes'] = {}
        audit['sections']['Text'].pop('FontScheme')
    result = prepare_visual_assets([audit], client, tmp_path/'old', tmp_path/'stage/assets', fonts)
    assert result['fallbackFont']['uuid'] == 'ef8a26b9-cbe0-45cd-ad34-21230a241cff'
    assert not result['unknowns']
    assert any(w['code'] == 'font_fallback_to_fzht' for w in result['warnings'])
    assert result['fontStyles']['18' if source_missing else '0']['fontUuid'] == result['fallbackFont']['uuid']


def test_text_and_edit_placeholder_keep_styles_with_shared_fallback(tmp_path, monkeypatch):
    client, source, fonts, _, _ = _fallback_font_fixture(tmp_path, monkeypatch)
    def read_ini(path):
        return {'18': {'FontID': '0', 'FontScale': '1.5', 'Color': 'white', 'BorderSize': '2',
                       'ProjectionSize': '1'}} if path.name == 'Font.ini' else {'0': {'File': 'ui/Font/other.ttf', 'Size': '16'}}
    monkeypatch.setattr(toolkit, 'read_ini', read_ini)
    sections = {'Root': {'._WndType': 'WndFrame'},
        'Text': {'._WndType': 'Text', '._Parent': 'Root', 'FontScheme': '18', 'FontSpacing': '2'},
        'Edit': {'._WndType': 'WndEdit', '._Parent': 'Root', 'FontScheme': '18', 'PlaceholderFontScheme': '18',
                 '$Text': 'input', 'OrgText': '1', '$Placeholder': 'hint', 'OrgPlaceholder': '1', 'Width':'100', 'Height':'40'}}
    facts = {'nodes': {'Text': {'text': {'fontPath': str(source), 'fontSize':24,
        'resolved':'中文测试', 'color':[120,130,140,255], 'stroke':2, 'strokeColor':[1,2,3,255],
        'shadow':1, 'shadowColor':[4,5,6,255]}}}}
    result = prepare_visual_assets([{'sections': sections, 'visual':facts}], client, tmp_path/'old', tmp_path/'stage/assets', fonts)
    objects = PrefabBuilder('Root', sections, {'warnings':[]}, Resolver(), visual_assets=result, visual_facts=facts).build()
    labels = [o for o in objects if o.get('__type__') == 'cc.Label']
    assert len(labels) == 3
    assert all(o['_N$file'] == {'__uuid__':result['fallbackFont']['uuid']} and not o['_isSystemFontUsed'] for o in labels)
    assert {o['_string'] for o in labels} == {'中文测试', 'input', 'hint'}
    assert all(o['_fontSize'] == 24 for o in labels)
    text = next(o for o in labels if o['_string']=='中文测试')
    assert text['_spacingX']==3
    node = objects[text['node']['__id__']]
    assert node['_color']['r']==120
    assert {objects[r['__id__']]['__type__'] for r in node['_components']} == {'cc.Label','cc.LabelOutline','cc.LabelShadow'}


@pytest.mark.parametrize('failure', ['validation', 'font_changed'])
def test_publication_never_writes_fonts_and_watches_selected_font(tmp_path, monkeypatch, failure):
    client, source, fonts, fallback, audit = _fallback_font_fixture(tmp_path, monkeypatch)
    before = hashes(fonts)
    work = tmp_path/'work'
    pub = Publication(work, tmp_path/'journals', [tmp_path/'live'])
    result = prepare_visual_assets([audit], client, tmp_path/'old', work/'assets', fonts, publication=pub)
    staged = work/'candidate.json'; write_json(staged, {'test': True})
    target = tmp_path/'live/result.json'; pub.add(staged,target)
    assert not any(p.is_relative_to(fonts.resolve()) for p in pub.files)
    if failure == 'font_changed':
        fallback.write_bytes(b'externally changed')
        before = hashes(fonts)
    def validate():
        if failure == 'validation': raise RuntimeError('injected validation failure')
    with pytest.raises((RuntimeError, ValueError)):
        pub.commit(validate)
    assert hashes(fonts) == before
    assert not target.exists()
    assert result['fonts'][path_key(source)]['publish'] is False


def test_prepared_policy_does_not_silently_fall_back_to_arial():
    sections = {'Root': {'._WndType':'WndFrame'}, 'Text':{'._WndType':'Text','._Parent':'Root'}}
    with pytest.raises(ValueError, match='font_mapping_unresolved'):
        PrefabBuilder('Root', sections, {'warnings':[]}, Resolver(),
                      visual_assets={'fontPolicy':'existing-or-fzht','fonts':{},'images':{}}).build()
