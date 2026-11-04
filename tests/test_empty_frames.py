"""Empty source slots are intentional null images, never renumbered or substituted."""
import struct
import subprocess
import copy
import plistlib
from pathlib import Path

import pytest
from PIL import Image

from ini_to_prefab import atlas, toolkit, visual
from ini_to_prefab.core import AtlasResolver, ConversionOptions, prepare_atlases
from ini_to_prefab.resource_identity import source_fingerprint
from ini_to_prefab.toolkit import read_json, write_json
from test_native_mapping import build, component, node
from test_atlas_pipeline import live_atlas, prepare
from test_atlas_cache import cached_atlas


def uitex(path, sizes):
    path.parent.mkdir(parents=True, exist_ok=True)
    header = struct.pack('<6I', 0x14955, 12, 12, len(sizes), 0, 0)
    path.write_bytes(header + path.with_suffix('.Tga').name.encode().ljust(64, b'\0') +
                     b''.join(struct.pack('<5i', 0, 0, 0, w, h) for w, h in sizes))
    Image.new('RGBA', (12, 12), (50, 100, 150, 255)).save(path.with_suffix('.Tga'))
    return path


@pytest.mark.parametrize('sizes,indices', [([(0, 0), (4, 4)], [1]),
    ([(4, 4), (0, 4), (4, 0), (4, 4)], [0, 3]), ([(0, 0), (0, 4)], [])])
def test_real_cli_extract_preserves_sparse_indices(tmp_path, sizes, indices):
    source = uitex(tmp_path/'Sparse.UITex', sizes)
    before = source.read_bytes(), source.with_suffix('.Tga').read_bytes()
    cuts = atlas.extract_frames(source, tmp_path/'cuts')
    assert [p.name for p in cuts] == [f'frame_{i:04d}.png' for i in indices]
    assert sorted(p.name for p in (tmp_path/'cuts').iterdir()) == sorted(p.name for p in cuts)
    for cut in cuts:
        with Image.open(cut) as image:
            assert image.size == (4, 4) and image.getpixel((0, 0)) == (50, 100, 150, 255)
    assert before == (source.read_bytes(), source.with_suffix('.Tga').read_bytes())


@pytest.mark.parametrize('size', [(-1, 4), (0, -1)])
def test_negative_size_is_not_an_empty_slot(tmp_path, size):
    source = uitex(tmp_path/'Invalid.UITex', [size])
    with pytest.raises(ValueError, match='Invalid UITex frame metadata'):
        atlas.extract_frames(source, tmp_path/'cuts')


@pytest.mark.parametrize('failure', ['missing_output', 'nonzero_exit', 'error_status'])
def test_valid_frame_export_failure_is_not_silently_skipped(tmp_path, monkeypatch, failure):
    source = uitex(tmp_path/'Valid.UITex', [(4, 4)])
    run = subprocess.run
    def broken(args, **kwargs):
        if 'extract' in args:
            if failure == 'nonzero_exit':
                raise subprocess.CalledProcessError(2, args)
            if failure == 'error_status':
                Image.new('RGBA', (4, 4)).save(Path(args[4])/'frame_0.tga')
                return subprocess.CompletedProcess(args, 0, b'{"status":"error"}', b'')
            return subprocess.CompletedProcess(args, 0, b'{"status":"ok"}', b'')
        return run(args, **kwargs)
    monkeypatch.setattr(atlas.subprocess, 'run', broken)
    with pytest.raises((FileNotFoundError, subprocess.CalledProcessError, RuntimeError)):
        atlas.extract_frames(source, tmp_path/'cuts')


@pytest.mark.parametrize('image_type', [0, 10, 11, 12, 17, 18, 19])
def test_empty_image_keeps_node_and_sprite_with_null_bindings(image_type):
    assets = {'fonts': {}, 'images': {'a': {'rawPath': 'a', 'emptyFrames': [17], 'groups': {}}}}
    b, objects, report = build({'Empty': {'._WndType': 'Image', '._Parent': 'Root',
        'Width': '90', 'Height': '40', 'Left': '12', 'Top': '18', 'Image': 'a',
        'Frame': '17', 'ImageType': str(image_type)}}, visual_assets=assets,
        visual_facts={'nodes': {}})
    sprite = component(objects, 'cc.Sprite')
    assert sprite['_spriteFrame'] is None and sprite['_atlas'] is None
    assert node(objects, 'Empty')['_contentSize'] == {'__type__': 'cc.Size', 'width': 90.0, 'height': 40.0}
    warnings = [w for w in report['warnings'] if w['code'] == 'atlas_empty_frame']
    assert len(warnings) == 1 and warnings[0]['node'] == 'Empty' and warnings[0]['frame'] == 17
    assert not report['errors']


def test_empty_state_and_animation_keep_sequence_and_timing():
    sequence = [{'frame_index': i, 'interval_ms': 100*(i+1)} for i in (0, 1, 2)]
    assets = {'fonts': {}, 'images': {'a': {'rawPath': 'a', 'emptyFrames': [0, 1],
                                                   'groups': {'1': sequence}}}}
    b, objects, report = build({'A': {'._WndType': 'Animate', '._Parent': 'Root',
        'Image': 'a', 'Group': '1'}}, visual_assets=assets, visual_facts={'nodes': {}})
    assert component(objects, 'cc.Sprite')['_spriteFrame'] is None
    clip = b.animation_assets[0]['data']
    keys = clip['curveData']['comps']['cc.Sprite']['spriteFrame']
    assert [k['frame'] for k in keys] == [0, .1, .3, .6]
    assert [k['value'] for k in keys] == [None, None, {'__uuid__': 'frame-2'}, None]
    assert b.visual_bindings['A']['defaultFrames'] == sequence
    b, objects, report = build({'B': {'._WndType': 'WndButton', '._Parent': 'Root',
        'Image': 'a', 'NormalGroup': '1'}}, visual_assets=assets, visual_facts={'nodes': {}})
    assert component(objects, 'cc.Button')['_N$normalSprite'] is None
    assert [f['frame_index'] for f in b.visual_bindings['B']['spriteStates']['normal']] == [0, 1, 2]


@pytest.mark.parametrize('frame', [0, 3])
def test_all_empty_atlas_is_recorded_without_packing(tmp_path, monkeypatch, frame):
    client = tmp_path/'client'
    raw = 'ui/Image/Empty.UITex'
    uitex(client/raw, [(0, 0), (0, 4)])
    monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
    def forbidden(*args, **kwargs):
        raise AssertionError('An empty atlas must not be packed or published')
    monkeypatch.setattr(atlas, 'pack_images', forbidden)
    monkeypatch.setattr(visual, 'publish_atlas', forbidden)
    audit = {'sections': {'Empty': {'._WndType': 'Image', 'Image': raw, 'Frame': str(frame), 'ImageType': '10'}},
             'visual': {'nodes': {}}}
    manifest = visual.prepare_visual_assets([audit], client, tmp_path/'old', tmp_path/'assets')
    record = next(iter(manifest['images'].values()))
    assert record['emptyFrames'] == [0, 1] and record['packingStatus'] == 'empty'
    assert not manifest['outputs'] and not manifest['sourceFrames']
    assert not Path(record['target'] + '.png').exists()
    assert bool(manifest['unknowns']) == (frame == 3)
    if frame == 3:
        assert manifest['unknowns'][0]['code'] == 'atlas_frame_out_of_range'
    options = ConversionOptions(tmp_path/'A.ini', tmp_path/'Prefab', client, tmp_path/'old',
                                visual_assets=manifest, work_root=tmp_path/'work').resolve()
    report = {'warnings': [], 'errors': [], 'resources': []}
    prepare_atlases(options, audit['sections'], report)
    assert report['resources'][0]['status'] == 'empty' and not report['warnings']
    resolver = AtlasResolver(options, report)
    assert resolver.resolve(raw, 0, 10) is None and not report['warnings']


def test_cached_uitex_repeats_preserving_empty_information(live_atlas, monkeypatch):
    data = live_atlas
    raw = 'ui/Image/Common/Test.UITex'
    source = uitex(data['client']/raw, [(12, 12), (0, 0)])
    data['audit']['sections']['Image'].update(Image=raw, Frame='1', ImageType='10')
    data['audit']['visual']['nodes']['Image']['resource'].update(selectedFrame=1, imageType=10)
    cache = read_json(data['cache'])
    cache['fingerprint'] = {'packing': 'fixture', **source_fingerprint(source)}
    write_json(data['cache'], cache)
    def forbidden(*args, **kwargs):
        raise AssertionError('A cache hit must not repack or re-extract valid cuts')
    monkeypatch.setattr(atlas, 'pack_images', forbidden)
    monkeypatch.setattr(atlas, 'extract_frames', forbidden)
    for name in ('first', 'second'):
        pub, manifest, _ = prepare(data, name)
        record = next(iter(manifest['images'].values()))
        assert record['emptyFrames'] == [1] and record['packingStatus'] == 'reused'
        assert not manifest['unknowns']
        pub.commit(lambda: None)
        assert read_json(data['cache'])['emptyFrames'] == [1]


def test_known_empty_slot_overrides_stale_atlas_metadata(tmp_path):
    options = ConversionOptions(tmp_path/'A.ini', tmp_path/'Prefab', tmp_path/'client', tmp_path/'atlas',
        visual_assets={'images': {'a': {'rawPath': 'ui/Image/A.UITex', 'emptyFrames': [17]}}})
    report = {'warnings': []}
    resolver = AtlasResolver(options, report)
    # Even an already cached successful resolution cannot override source emptiness.
    resolver.frames[('ui/image/a.uitex', 17, 0)] = {'uuid': 'stale-pixels'}
    assert resolver.resolve('ui/Image/A.UITex', 17) is None
    assert not report['warnings']


def test_only_confirmed_empty_shared_frames_may_be_removed(cached_atlas):
    from ini_to_prefab.resource_identity import preserve_atlas
    _, _, _, _, base, *_ = cached_atlas
    packed = plistlib.loads(atlas.asset_file(base, '.plist').read_bytes())
    texture = read_json(atlas.asset_file(base, '.png.meta'))
    meta = read_json(atlas.asset_file(base, '.plist.meta'))
    new_frame = copy.deepcopy(packed['frames']['legacy_0000.png'])
    new_meta = copy.deepcopy(meta['subMetas']['legacy_0000.png'])
    new_meta['uuid'] = 'new-frame-two'
    packed['frames'] = {'new_0002.png': new_frame}
    meta['subMetas'] = {'new_0002.png': new_meta}
    with pytest.raises(ValueError, match='remove an existing shared frame'):
        preserve_atlas(base, packed, texture, meta)
    result, _, mapped = preserve_atlas(base, packed, texture, meta, empty_frames=[0])
    assert set(result['frames']) == {'new_0002.png'}
    assert set(mapped['subMetas']) == {'new_0002.png'}


def test_page_default_empty_state_clears_previous_atlas():
    from test_page_defaults import sections, build as build_pages
    cfg = sections()
    for tab in ('TabFirst', 'TabLater'):
        cfg[tab].update(Image='a', UnCheckAndEnable='1', CheckAndEnable='2')
    assets = {'fonts': {}, 'images': {'a': {'rawPath': 'a', 'emptyFrames': [12],
        'groups': {'1': [{'frame_index': 11, 'interval_ms': 100}],
                   '2': [{'frame_index': 12, 'interval_ms': 100}]}}}}
    b, objects, _, toggles, _ = build_pages(cfg, visual_assets=assets,
        visual_facts={'nodes': {'TabFirst': {'state': {'checked': False}}}})
    assert toggles['TabFirst']['_N$normalSprite'] is None
    owner = objects[b.sprite_targets['TabFirst']]
    sprite = next(objects[r['__id__']] for r in owner['_components']
                  if objects[r['__id__']]['__type__'] == 'cc.Sprite')
    assert sprite['_spriteFrame'] is None and sprite['_atlas'] is None


def test_unresolved_resources_fail_before_planning(tmp_path, monkeypatch):
    from ini_to_prefab import pipeline
    source = tmp_path/'client/ui/Config/Default/Test.ini'
    source.parent.mkdir(parents=True)
    source.write_text('[Root]', encoding='ascii')
    monkeypatch.setattr(pipeline, 'verify_tools', lambda: {'ok': True})
    monkeypatch.setattr(pipeline, 'audit_ini', lambda *a, **kw: {
        'graph': {'cycles': [], 'missingParents': [], 'roots': ['Root']}})
    unknown = {'code': 'atlas_frame_out_of_range', 'node': 'Image', 'image': 'ui/Image/Test.UITex', 'frame': 3}
    monkeypatch.setattr(pipeline, 'prepare_visual_assets', lambda *a, **kw: {'unknowns': [unknown]})
    monkeypatch.setattr(pipeline, 'create_migration_plan', lambda *a, **kw: pytest.fail('must stop before planning'))
    result = pipeline.automatic_convert(source, out_root=tmp_path/'output')
    assert not result.ok and result.report['stages']['resources'] == 'failed'
    assert result.report['resourceUnknowns'] == [unknown]
    assert 'atlas_frame_out_of_range' in result.report['error']
    assert not result.prefab_path.exists()
