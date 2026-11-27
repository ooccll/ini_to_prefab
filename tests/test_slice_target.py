import json
from pathlib import Path
import plistlib

from PIL import Image
import pytest

from ini_to_prefab.atlas import asset_file
from ini_to_prefab.creator_atlas import game_frames, merge_metas
from ini_to_prefab.single_image import image_meta
from ini_to_prefab.slice_scan import IniSliceUse
from ini_to_prefab.slice_target import plan_slices
from ini_to_prefab.toolkit import read_json, write_json


def make_single(base):
    base.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGBA', (18, 12)).save(asset_file(base, '.png'))
    meta = image_meta(base, 18, 12, {})
    write_json(asset_file(base, '.png.meta'), meta)
    return meta


def make_atlas(base, *, size=18, raw_size=18):
    base.parent.mkdir(parents=True, exist_ok=True)
    Image.new('RGBA', (64, 32)).save(asset_file(base, '.png'))
    names = ['frame_a_99.png', 'frame_b_9.png', 'frame_c_7.png', 'frame_d_0.png']
    packed = {'metadata': {'size': '{64,32}', 'textureFileName': base.name + '.png',
                           'realTextureFileName': base.name + '.png'}, 'frames': {
        name: {'frame': '{{0,0},{%d,12}}' % size, 'sourceSize': '{%d,12}' % raw_size, 'offset': '{0,0}',
               'rotated': False} for name in names}}
    asset_file(base, '.plist').write_bytes(plistlib.dumps(packed))
    texture, atlas = merge_metas(packed, 64, 32, {}, {})
    write_json(asset_file(base, '.png.meta'), texture)
    write_json(asset_file(base, '.plist.meta'), atlas)
    entries = game_frames(atlas)
    for row, index in zip(entries, [7, 9, 12, 42]):
        row['frame'] = index
        row['custom'] = {'path': 'old\\unrelated\\field'}
    entries.append({'name': 'animates', 'animates': {0: [{'frame': 12}], 1: [{'frame': 7}, {'frame': 9}]}})
    write_json(asset_file(base, '.json'), entries)
    write_json(asset_file(base, '.json.meta'), {'uuid': 'asset-json'})
    return names


def use(image, mode=11, frame='0', *, kind='Image', ini='first.ini', **cfg):
    cfg = {'Image': image, '._WndType': kind, 'ImageType': str(mode), **dict(Frame=frame), **cfg}
    return IniSliceUse(Path(ini), 'image', image, mode, cfg, {})


def updated(plan, base, suffix):
    return json.loads(plan.outputs[asset_file(base, suffix)].decode('utf-8-sig'))


def test_atlas_uses_installed_png_spelling_when_ini_case_differs(tmp_path):
    base = tmp_path / 'UIAtlas/PanelBg10'
    make_atlas(base)
    if not (base.parent / 'PanelBG10.png').is_file():
        pytest.skip('Requires a case-insensitive volume')
    plan = plan_slices([use('ui/Image/PanelBG10.UITex', frame='7')], tmp_path)
    assert not plan.warnings
    assert Path(plan.changes[0]['target']).name == 'PanelBg10.plist.meta'


def test_cross_ini_atlas_uses_official_frame_group_defaults_keeps_other_fields(tmp_path):
    selected = tmp_path / 'assets'
    base = selected / 'UIAtlas/Panel/Tab'
    names = make_atlas(base)
    ini_path = r'\ui\Image\Panel\Tab.UITex'
    uses = [use(ini_path, 18, '7'), use(ini_path, 12, '-1', kind='WndButton', ini='other.ini',
                                         NormalGroup='1', DisableGroup='-1')]
    plan = plan_slices(uses, selected)
    assert not plan.warnings
    assert [(r['frame'], r['after']) for r in plan.changes] == [
        (7, [6, 6, 4, 4]), (9, [0, 0, 4, 4]), (12, [0, 0, 4, 4])]
    assert plan.changes[0]['name'] == names[0]
    assert [src['ini'] for src in plan.changes[0]['sources']] == ['first.ini', 'other.ini']
    assert plan.changes[0]['notes']
    assert set(plan.outputs) == {asset_file(base, '.plist.meta'), asset_file(base, '.json')}
    before = read_json(asset_file(base, '.json'))
    after = updated(plan, base, '.json')
    assert after[-2:] == before[-2:]
    assert after[0] == dict(before[0], centerRect={'x': 6, 'y': 4, 'w': 6, 'h': 4})
    subs = read_json(asset_file(base, '.plist.meta'))['subMetas']
    assert updated(plan, base, '.plist.meta')['subMetas'][names[0]] == dict(
        subs[names[0]], borderLeft=6, borderRight=6, borderTop=4, borderBottom=4)
    for path, payload in plan.outputs.items():
        path.write_bytes(payload)
    rerun = plan_slices(uses, selected)
    assert not rerun.outputs and not rerun.changes and rerun.matching and rerun.unchanged == 3


def test_single_custom_borders_and_one_frame_icon_reject_out_of_range(tmp_path):
    root = tmp_path / 'native'
    base = root / 'Texture/icon/One'
    meta = make_single(base)
    frame = meta['subMetas']['One']
    frame.update(borderTop=3, borderBottom=5, extra={'path': r'd:\test\literal'})
    write_json(asset_file(base, '.png.meta'), meta)
    src = 'ui/Image/icon/One.UITex'
    plan = plan_slices([use(src), use(src, 10, '9')], root)
    assert [w['code'] for w in plan.warnings] == ['frame_missing']
    assert plan.warnings[0]['frame'] == 9
    change, = plan.changes
    assert (change['before'], change['after']) == ([0, 0, 3, 5], [6, 6, 4, 4])
    assert any('自定义边距' in n for n in change['notes'])
    assert updated(plan, base, '.png.meta')['subMetas']['One'] == dict(
        frame, borderLeft=6, borderRight=6, borderTop=4, borderBottom=4)
    make_atlas(root / 'UIAtlas/icon/One')
    ambiguous = plan_slices([use(src)], root)
    assert not ambiguous.outputs and ambiguous.warnings[0]['code'] == 'ambiguous_target'


def test_matching_json_only_repair_and_missing_group_for_one_state(tmp_path):
    root = tmp_path / 'UIAtlas'
    base = root / 'Panel/Tab'
    names = make_atlas(base)
    meta = read_json(asset_file(base, '.plist.meta'))
    meta['subMetas'][names[0]].update(borderLeft=6, borderRight=6)
    write_json(asset_file(base, '.plist.meta'), meta)
    image = 'ui/Image/Panel/Tab.UITex'
    u = use(image, kind='WndButton', NormalGroup='1', MouseOverGroup='-1', DisableGroup='-1', MouseDownGroup='8')
    plan = plan_slices([u], root / 'Panel')
    assert [w['code'] for w in plan.warnings] == ['group_missing']
    assert [r['frame'] for r in plan.changes] == [7, 9]
    assert plan.changes[0]['before'] == plan.changes[0]['after'] and plan.changes[0]['notes']
    js_only = plan_slices([use(image, frame='7')], root / 'Panel')
    assert set(js_only.outputs) == {asset_file(base, '.json')}


def test_invalid_center_and_bad_frame_table_skip_only_their_assets(tmp_path):
    root = tmp_path / 'assets'
    narrow = root / 'UIAtlas/Panel/Narrow'
    bad = root / 'UIAtlas/Panel/Bad'
    make_atlas(narrow, size=4, raw_size=30)
    make_atlas(bad)
    entries = read_json(asset_file(bad, '.json'))
    entries[0]['frame'] = entries[1]['frame']
    write_json(asset_file(bad, '.json'), entries)
    safe = root / 'Texture/Other/Narrow'
    make_single(safe)
    plan = plan_slices([use('ui/Image/Panel/Narrow.UITex', frame='7'),
                        use('ui/Image/Panel/Bad.UITex', frame='7'),
                        use('ui/Image/Other/Narrow.tga')], root)
    assert {w['code'] for w in plan.warnings} == {'invalid_slice', 'invalid_resource'}
    assert set(plan.outputs) == {asset_file(safe, '.png.meta')}


@pytest.mark.parametrize('image', ['ui/Image/../../evil.tga', 'C:/tmp/evil.png', '//server/share/p.png'])
def test_only_complete_safe_relative_paths_are_accepted(tmp_path, image):
    make_single(tmp_path / 'Texture/A/same')
    plan = plan_slices([use(image), use('ui/Image/B/same.tga')], tmp_path)
    assert not plan.changes
    assert {w['code'] for w in plan.warnings} == {'invalid_path', 'target_missing'}


def test_custom_root_and_selected_named_subtree_never_writes_siblings(tmp_path):
    custom = tmp_path / 'output'
    base = custom / 'group/Tab'
    make_atlas(base)
    make_single(custom / 'Texture/other/Tab')
    src = 'ui/Image/group/Tab.UITex'
    plan = plan_slices([use(src, frame='7')], custom)
    assert len(plan.changes) == 1
    assert plan.changes[0]['target'] == str(asset_file(base, '.plist.meta'))
    root = tmp_path / 'UIAtlas'
    for name in ('group/Tab', 'other/Tab'):
        make_atlas(root / name)
    limited = plan_slices([use(src, frame='7'), use('ui/Image/other/Tab.UITex', frame='7')], root / 'group')
    assert len(limited.changes) == 1 and len(limited.warnings) == 1
    make_atlas(root / 'group/group/Tab')
    assert plan_slices([use(src, frame='7')], root / 'group').warnings[0]['code'] == 'ambiguous_target'


def test_one_pixel_axis_skips_two_pixel_axis_keeps_empty_center_and_bad_xml_is_reported(tmp_path):
    root = tmp_path / 'assets'
    for size in (1, 2):
        base = root / 'Texture' / f'small{size}'
        base.parent.mkdir(exist_ok=True, parents=True)
        Image.new('RGBA', (12, size)).save(asset_file(base, '.png'))
        meta = image_meta(base, 12, size, {})
        meta['subMetas'][base.name].update(borderLeft=4, borderRight=4)
        write_json(asset_file(base, '.png.meta'), meta)
    broken = root / 'UIAtlas/broken'
    make_atlas(broken)
    asset_file(broken, '.plist').write_bytes(b'<?xml version="1.0"?><plist><dict>')
    uses = [use(f'ui/Image/small{size}.png', mode=10) for size in [1, 2]]
    plan = plan_slices(uses + [use('ui/Image/broken.UITex')], root)
    assert not plan.matching
    change, = plan.changes
    assert change['after'] == [4, 4, 1, 1]
    assert '中心高度为 0' in change['notes']
    assert sorted(w['code'] for w in plan.warnings) == ['invalid_resource', 'invalid_slice']
