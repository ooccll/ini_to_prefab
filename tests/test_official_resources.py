"""Exercise the installed official converters on disposable source fixtures."""
from pathlib import Path
import struct
import subprocess
import sys
import uuid

import pytest
from PIL import Image

from ini_to_prefab import official_resources as official, single_image, toolkit, visual
from ini_to_prefab.atlas import asset_file, check_texture_links
from ini_to_prefab.core import AtlasResolver, ConversionOptions, PrefabBuilder, prepare_atlases
from ini_to_prefab.creator_atlas import IdentityStore
from ini_to_prefab.planning import check_snapshot, symbolic_plan
from ini_to_prefab.publication import Publication
from ini_to_prefab.toolkit import read_json, write_json, sha256
from ini_to_prefab.workspace import filesystem_path, safe_remove_task

OFFICIAL = Path('G:/HD/sword3-products/tools/CocosCreator/project/Tools/TexUnpacker/TexUnpackerCode')


@pytest.fixture
def installed(tmp_path, monkeypatch):
    if not (OFFICIAL / 'TGAToPNG.py').is_file():
        pytest.skip('Installed official converters required')
    monkeypatch.setattr(official, 'script_path', lambda client, name: OFFICIAL / (name + '.py'))
    client = tmp_path / '中文工程/client'
    (client / 'ui/Image/Panel').mkdir(parents=True)
    return client


def make_tga(client, mode='RGBA'):
    source = client / 'ui/Image/Panel/Background.tga'
    image = Image.new(mode, (12, 8))
    for y in range(8):
        for x in range(12):
            image.putpixel((x, y), (x * 20, y * 30, 70, (x + y) * 12)[:len(mode)])
    image.save(source)
    return source


def make_uitex(client, name='Panel/Frames', sizes=((4, 4), (0, 0), (6, 3))):
    source = client / ('ui/Image/' + name + '.UITex')
    source.parent.mkdir(parents=True, exist_ok=True)
    frames = b''.join(struct.pack('<5i', 0, 0, 0, w, h) for w, h in sizes)
    groups = struct.pack('<i4i', 2, 0, 100, len(sizes) - 1, 250) + struct.pack('<i', 0)
    source.write_bytes(struct.pack('<6I', 0x14955, 12, 8, len(sizes), 2, 0)
                      + source.with_suffix('.Tga').name.encode().ljust(64, b'\0') + frames + groups)
    Image.new('RGBA', (12, 8), (50, 100, 150, 190)).save(source.with_suffix('.Tga'))
    return source


def write_authored_animation(prefab, name, frame_ids):
    clip = prefab.parent.parent / 'Animation' / prefab.stem / f'{name}.anim'
    keys = [{'frame': t, 'value': {'__uuid__': frame_uuid}}
            for t, frame_uuid in zip((0, .1, .35), frame_ids, strict=True)]
    write_json(clip, {'__type__': 'cc.AnimationClip', '_name': name, '_duration': .35,
                      'sample': 60, 'speed': 1, 'wrapMode': 2, 'events': [],
                      'curveData': {'comps': {'cc.Sprite': {'spriteFrame': keys}}}})
    clip_uuid = str(uuid.uuid4())
    write_json(clip.with_suffix('.anim.meta'), {'ver': '2.1.2', 'uuid': clip_uuid,
                                              'importer': 'animation-clip', 'subMetas': {}})
    return clip, clip_uuid


@pytest.mark.parametrize('mode', ['RGB', 'RGBA'])
@pytest.mark.parametrize('cfg,size', [(None, (12, 8)), ('[PreSize]\nWidth=9\nHeight=5', (9, 5)),
    ('[PreSize]\nWidth=12\nHeight=8', (12, 8)), ('[PreSize]\nWidth=bad\nHeight=5', (12, 8))])
def test_single_png_matches_official_pixels_and_cfg(installed, tmp_path, cfg, size, mode):
    source = make_tga(installed, mode)
    if cfg is not None: source.with_suffix('.cfg').write_text(cfg, encoding='utf-8')
    before = {p: sha256(p) for p in source.parent.iterdir()}
    dest = tmp_path / 'assets/UIAtlas2/dx/Panel/Background'
    result = single_image.prepare(source, dest, installed, tmp_path / 'work')
    subprocess.run([sys.executable, '-B', str(OFFICIAL / 'TGAToPNG.py'), '-i', str(source),
        '--src-root', str(installed / 'ui/Image'), '--dst-root', str(tmp_path / 'reference'), '--overwrite'],
        check=True, capture_output=True)
    with Image.open(asset_file(dest, '.png')) as actual, Image.open(tmp_path / 'reference/Panel/Background.png') as expected:
        assert actual.size == expected.size == size
        assert actual.mode == expected.mode == 'RGBA'
        assert actual.tobytes() == expected.tobytes()
    assert sorted(p.name for p in dest.parent.iterdir()) == ['Background.png', 'Background.png.meta']
    assert bool(result['warnings']) == bool(cfg and 'bad' in cfg)
    assert {p: sha256(p) for p in before} == before
    assert single_image.validate(dest)['subMetas']['Background']['rawWidth'] == size[0]


def test_invalid_cfg_size_and_atlas_companion_fail(installed, tmp_path):
    source = make_tga(installed)
    source.with_suffix('.cfg').write_text('[PreSize]\nWidth=0\nHeight=5')
    with pytest.raises(RuntimeError, match='转换失败'):
        single_image.prepare(source, tmp_path / 'bad/Image', installed, tmp_path / 'work')
    source.with_suffix('.cfg').unlink()
    source.with_suffix('.uitex').write_bytes(b'atlas-companion')
    with pytest.raises(RuntimeError, match='未生成 PNG'):
        single_image.prepare(source, tmp_path / 'skipped/Image', installed, tmp_path / 'work')
    assert not (tmp_path / 'skipped/Image.png').exists()


def test_official_atlas_sparse_frames_animations_and_slices(installed, tmp_path):
    source = make_uitex(installed)
    options = ConversionOptions(source, tmp_path / 'assets/Prefab', installed,
                                tmp_path / 'assets/UIAtlas2/dx', work_root=tmp_path / 'work').resolve()
    report = {'warnings': [], 'errors': [], 'resources': []}
    prepare_atlases(options, {'a': {'._WndType': 'Animate', 'Image': 'ui/Image/Panel/Frames.UITex',
                                  'Group': '0', 'ImageType': '11'}}, report)
    assert not report['warnings'], report
    base = options.atlas_root / 'Panel/Frames'
    assert not list((tmp_path / 'work').rglob('*.ktx'))
    assert not asset_file(base, '.ktx').exists()
    assert not asset_file(base, '.ktx.meta').exists()
    fingerprint = official.tool_fingerprint(installed, True)
    assert fingerprint['arguments'] == ['--keep-slices']
    assert not any('astcenc' in path.casefold() for path in fingerprint['tools'])
    meta = check_texture_links(base)
    assert set(meta['subMetas']) == {'Panel_Frames_0.png', 'Panel_Frames_2.png'}
    entries = read_json(asset_file(base, '.json'))
    assert entries[-1] == {'name': 'animates', 'animates': {
        '0': [{'frame': 0, 'interval': 100}, {'frame': 2, 'interval': 250}], '1': []}}
    cuts = [Path(p) for p in report['resources'][0]['sourceFrames']]
    assert {p.name for p in cuts} == set(meta['subMetas'])
    assert all(p.parent.parts[-2:] == ('Frames_slices', 'Frames') for p in cuts)
    assert AtlasResolver(options, report).resolve('ui/Image/Panel/Frames.UITex', 2)['uuid'] == meta['subMetas']['Panel_Frames_2.png']['uuid']
    resolver = AtlasResolver(options, report)
    sub = meta['subMetas']['Panel_Frames_2.png']
    assert [sub[k] for k in ('borderLeft', 'borderRight', 'borderTop', 'borderBottom')] == [2, 2, 0, 0]
    for image_type in (10, 11, 12):
        frame = resolver.resolve('ui/Image/Panel/Frames.UITex', 2, image_type)
        assert frame['uuid'] == sub['uuid'] and 'embeddedFrame' not in frame
    from ini_to_prefab.animations import clip_dependencies, find_existing_clips
    sections = {'Root': {'._WndType': 'WndFrame'}, 'Animated': {
        '._WndType': 'Animate', '._Parent': 'Root', 'Image': 'ui/Image/Panel/Frames.UITex',
        'Group': '0', 'ImageType': '11'}}
    assets = {'fonts': {}, 'images': {'frames': {'rawPath': 'ui/Image/Panel/Frames.UITex',
        'groups': {0: [{'frame_index': 0, 'interval_ms': 100}, {'frame_index': 2, 'interval_ms': 250}]}}}}
    prefab = options.prefab_root / 'Screen.prefab'
    frames = [meta['subMetas'][f'Panel_Frames_{i}.png']['uuid'] for i in (0, 2, 0)]
    clip, clip_uuid = write_authored_animation(prefab, 'Animated', frames)
    before = clip.read_bytes()
    assets['existingAnimationClips'], warnings = find_existing_clips(prefab, sections)
    assert not warnings
    builder = PrefabBuilder('Root', sections, report, resolver, visual_assets=assets)
    objects = builder.build()
    prefab.parent.mkdir(parents=True, exist_ok=True)
    toolkit.call_json('prefab_tool', 'create', prefab, '--plan', '-', '--force', '--allow-unknown',
                      request=symbolic_plan(objects, 'official-sparse-atlas-test'))
    refs = toolkit.call_json('prefab_tool', 'uuid', prefab, '--resolve')['refs']
    assert clip_dependencies(prefab, refs) == {'ok': True, 'clips': 1, 'references': 3, 'missing': []}
    assert {ref['field'] for ref in refs if ref['uuid'] == clip_uuid} == {'_defaultClip', '_clips.0'}
    assert clip.read_bytes() == before
    assert not (clip.parents[1] / 'IniConverted').exists()
    texture_meta = asset_file(base, '.plist.meta')
    original = texture_meta.read_bytes()
    texture = read_json(texture_meta); texture['subMetas']['Panel_Frames_2.png']['uuid'] = 'missing-frame-for-test'
    write_json(texture_meta, texture)
    assert not clip_dependencies(prefab, refs)['ok']
    texture_meta.write_bytes(original)
    from ini_to_prefab.validation import render_prefab
    rendered = render_prefab(prefab, tmp_path / 'atlas-preview.png', (100, 100))
    assert rendered.get('nativeSpriteFramePreview', {}).get('frames', 0) == 0
    assert rendered.get('missingSpriteFrames', 0) == 0


def test_unbound_animation_keeps_source_timing_evidence_and_static_frame(installed, tmp_path, monkeypatch):
    source = make_uitex(installed, sizes=((4, 4), (6, 3)))
    raw = source.relative_to(installed).as_posix()
    frame_table_end = 88 + 20 * 2
    source.write_bytes(source.read_bytes()[:frame_table_end] + struct.pack('<8i', 3, 0, 100, 99, 250, 1, 150, 0))
    monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
    sections = {'Root': {'._WndType': 'WndFrame'}, 'Animation': {
        '._WndType': 'Animate', '._Parent': 'Root', 'Image': raw, 'Group': '0'}}
    facts = {'nodes': {}}
    assets = tmp_path / 'assets'
    manifest = visual.prepare_visual_assets([{'sections': sections, 'visual': facts}], installed,
        tmp_path / 'old', assets, work_root=tmp_path / 'work')

    assert not manifest['unknowns']
    assert [w for w in manifest['warnings'] if w['code'] == 'missing_image_reference'] == [{
        'code': 'missing_image_reference', 'node': 'Animation', 'image': raw, 'reason': 'frame_out_of_range',
        'frame': 99, 'state': 'normal',
    }]
    record = manifest['images'][visual.path_key(source)]
    assert record['groups'][0] == [{'frame_index': i, 'interval_ms': ms} for i, ms in [(0, 100), (99, 250), (1, 150)]]
    target = Path(record['target'])
    assert read_json(asset_file(target, '.json'))[-1] == {'name': 'animates', 'animates': {
        '0': [{'frame': 0, 'interval': 100}, {'frame': 1, 'interval': 150}], '1': [],
    }}

    options = ConversionOptions(source, assets / 'Prefab', installed, Path(manifest['atlasAssetRoot']),
                                visual_assets=manifest)
    report = {'warnings': list(manifest['warnings']), 'errors': []}
    builder = PrefabBuilder('Root', sections, report, AtlasResolver(options, report), visual_assets=manifest,
                            visual_facts=facts)
    objects = builder.build()
    frame0 = builder.resolver.resolve(raw, 0)['uuid']
    sprite = next(obj for obj in objects if obj['__type__'] == 'cc.Sprite')
    assert sprite['_spriteFrame'] == {'__uuid__': frame0}
    assert not any(obj['__type__'] == 'cc.Animation' for obj in objects)
    assert builder.visual_bindings['Animation']['defaultFrames'] == record['groups'][0]


def test_missing_animations_publish_in_source_order_and_reuse_on_retry(installed, tmp_path, monkeypatch):
    from ini_to_prefab import pipeline

    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    make_uitex(installed)
    ini = installed / 'ui/Config/Default/Login/Screen.ini'
    ini.parent.mkdir(parents=True)
    ini.write_text('[Screen]\n._WndType=WndFrame\nWidth=100\nHeight=100\n' + ''.join(
        f'[{name}]\n._WndType=Animate\n._Parent=Screen\nImage=ui/Image/Panel/Frames.UITex\n'
        f'Group={group}\nLoopCount={loops}\nReverse={reverse}\n'
        for name, group, loops, reverse in [('Loop', 0, -1, 0), ('Back', 0, 2, 1),
                                            ('Stopped', 0, 0, 0), ('Empty', 1, -1, 0)]), encoding='ascii')
    schemes = installed / 'ui/Scheme/Elem'
    schemes.mkdir(parents=True)
    for filename in ('Font.ini', 'fontlist.ini'):
        (schemes / filename).write_text('[0]\n', encoding='ascii')
    assets = tmp_path / 'project/assets'
    options = ConversionOptions(ini, assets / 'Prefab', installed, assets / 'UIAtlas',
                                work_root=tmp_path / 'work').resolve()
    prepare_atlases(options, toolkit.read_ini(ini), {'warnings': [], 'errors': [], 'resources': []})
    destination = assets / 'Animation/Login/Screen'
    old_meta = destination / 'Loop.anim.meta'
    old_uuid = str(uuid.uuid4())
    write_json(old_meta, {'uuid': old_uuid, 'importer': 'animation-clip', 'custom': 'keep'})
    old_hash = sha256(old_meta)

    def convert():
        result = pipeline.automatic_convert(ini, prefab_root=assets / 'Prefab',
                                            atlas_output_root=assets / 'UIAtlas')
        assert result.ok, result.report.get('error')
        return result.report

    report = convert()
    bindings = report['visualBindings']
    assert bindings['Loop']['animationClip'] == old_uuid
    assert bindings['Loop']['animationSource'] == bindings['Back']['animationSource'] == 'generated'
    assert bindings['Stopped']['playbackMode'] == 'stopped'
    assert bindings['Empty']['playbackImplemented'] is False
    assert [w['node'] for w in report['warnings'] if w['code'] == 'animation_clip_missing'] == ['Empty']
    assert not report['finalValidation']['animationFrames']['missing']
    assert report['finalValidation']['animationFrames']['clips'] == 2
    assert {p.stem for p in destination.glob('*.anim')} == {'Loop', 'Back'}
    frames = read_json(assets / 'UIAtlas/Panel/Frames.plist.meta')['subMetas']
    first, last = (frames[f'Panel_Frames_{i}.png']['uuid'] for i in (0, 2))
    for node, times, refs, wrap in [('Loop', [0, .1, .35], [first, last, first], 2),
                                    ('Back', [0, .1, .35, .45], [first, last, first, first], 1)]:
        data = read_json(destination / (node + '.anim'))
        keys = data['curveData']['comps']['cc.Sprite']['spriteFrame']
        assert [k['frame'] for k in keys] == times
        assert [k['value']['__uuid__'] for k in keys] == refs
        assert (data['_duration'], data['wrapMode']) == (times[-1], wrap)
    assert sha256(old_meta) == old_hash
    before = {p: (sha256(p), p.stat().st_mtime_ns) for p in destination.iterdir()}
    again = convert()
    assert again['visualBindings']['Loop']['animationSource'] == 'existing'
    assert again['visualBindings']['Back']['animationClip'] == bindings['Back']['animationClip']
    assert {p: (sha256(p), p.stat().st_mtime_ns) for p in destination.iterdir()} == before


def test_single_cache_cfg_changes_and_rollback(installed, tmp_path, monkeypatch):
    source = make_tga(installed)
    existing = tmp_path / 'live/Panel/Background'
    cache = tmp_path / 'state/single.json'
    def convert(label, fail=False):
        work = tmp_path / label
        pub = Publication(work, tmp_path / 'journals', [existing.parent, cache])
        identities = IdentityStore(tmp_path / 'identity', tmp_path / 'project')
        record = single_image.prepare(source, work / 'Background', installed, work,
            existing=existing, cache=cache, identities=identities, publication=pub)
        for suffix in single_image.SUFFIXES:
            pub.add(asset_file(work / 'Background', suffix), asset_file(existing, suffix))
        identities.stage(work, pub)
        def check():
            single_image.validate(existing)
            if fail: raise RuntimeError('injected failure')
        pub.commit(check)
        return record
    assert convert('first')['packingStatus'] == 'rebuilt'
    identity = read_json(asset_file(existing, '.png.meta'))
    assert convert('repeat')['packingStatus'] == 'reused'
    cfg = source.with_suffix('.cfg')
    cfg.write_text('[PreSize]\nWidth=9\nHeight=5')
    assert convert('cfg-added')['width'] == 9
    cfg.write_text('[PreSize]\nWidth=6\nHeight=4')
    before = {p: p.read_bytes() for p in [cache, *existing.parent.iterdir()] if p.is_file()}
    with pytest.raises(RuntimeError, match='injected'):
        convert('rollback', True)
    assert {p: p.read_bytes() for p in before} == before
    assert convert('cfg-edited')['width'] == 6
    cfg.unlink()
    assert convert('cfg-deleted')['width'] == 12
    after = read_json(asset_file(existing, '.png.meta'))
    assert after['uuid'] == identity['uuid']
    assert after['subMetas']['Background']['uuid'] == identity['subMetas']['Background']['uuid']


def test_visual_single_has_no_atlas_index_and_references_shared_slices(installed, tmp_path, monkeypatch):
    source = make_tga(installed)
    monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
    sections = {'Root': {'._WndType': 'WndFrame', 'Width': '200', 'Height': '100'},
        'Image': {'._WndType': 'Image', '._Parent': 'Root', 'Image': 'ui/Image/Panel/Background.tga',
                  'ImageType': '10', 'Width': '100', 'Height': '50'},
        'Button': {'._WndType': 'WndButton', '._Parent': 'Root', 'Image': 'ui/Image/Panel/Background.tga',
                   'ImageType': '11', 'Width': '100', 'Height': '30'}}
    facts = {'nodes': {}}
    manifest = visual.prepare_visual_assets([{'sections': sections, 'visual': facts}], installed,
        tmp_path / 'old', tmp_path / 'assets', work_root=tmp_path / 'work')
    assert not manifest['unknowns'] and 'gameIndex' not in manifest
    assert not manifest['sourceFrames']
    options = ConversionOptions(source, tmp_path / 'assets/Prefab', installed, Path(manifest['atlasAssetRoot']), visual_assets=manifest)
    report = {'warnings': [], 'errors': []}
    b = PrefabBuilder('Root', sections, report, AtlasResolver(options, report), visual_assets=manifest, visual_facts=facts)
    objects = b.build()
    meta = single_image.validate(Path(manifest['textureAssetRoot']) / 'Panel/Background')
    frame = meta['subMetas']['Background']
    assert [frame[k] for k in ('borderLeft', 'borderRight', 'borderTop', 'borderBottom')] == [4, 4, 2, 2]
    assert all(o['_spriteFrame'] == {'__uuid__': frame['uuid']} for o in objects if o.get('__type__') == 'cc.Sprite')
    assert all(o['_atlas'] is None for o in objects if o.get('__type__') == 'cc.Sprite')
    button = next(o for o in objects if o.get('__type__') == 'cc.Button')
    assert button['_N$normalSprite'] == {'__uuid__': frame['uuid']}
    from ini_to_prefab.planning import symbolic_plan
    plan = symbolic_plan(objects, 'test/single')
    target = tmp_path / 'assets/Prefab/Single.prefab'
    target.parent.mkdir(parents=True)
    toolkit.call_json('prefab_tool', 'create', target, '--plan', '-', '--force', '--allow-unknown', request=plan)
    assert not toolkit.call_json('prefab_tool', 'validate', target).get('errors')
    before = {p: p.read_bytes() for p in (tmp_path / 'assets').rglob('*') if p.is_file()}
    from ini_to_prefab.validation import render_prefab
    rendered = render_prefab(target, tmp_path / 'preview.png', (200, 100))
    assert rendered.get('nativeSpriteFramePreview', {}).get('frames', 0) == 0
    assert rendered.get('missingSpriteFrames', 0) == 0
    with Image.open(tmp_path / 'preview.png') as preview:
        assert preview.getchannel('A').getextrema()[1] > 0
    assert {p: p.read_bytes() for p in before} == before


@pytest.mark.parametrize('artifact', ['.json', '.plist'])
def test_converter_zero_exit_with_incomplete_outputs_is_rejected(installed, tmp_path, monkeypatch, artifact):
    source = make_uitex(installed)
    original = official.run_converter
    def damaged(*args, **kwargs):
        base, log = original(*args, **kwargs)
        asset_file(base, artifact).write_bytes(b'incomplete')
        return base, log
    monkeypatch.setattr(official, 'run_converter', damaged)
    with pytest.raises((ValueError, OSError)):
        official.convert_atlas(source, installed, tmp_path / 'work')


def test_single_input_changed_during_conversion_blocks_publication(installed, tmp_path, monkeypatch):
    source = make_tga(installed)
    cfg = source.with_suffix('.cfg')
    original = single_image.run_converter
    def race(*args, **kwargs):
        result = original(*args, **kwargs)
        cfg.write_text('[PreSize]\nWidth=4\nHeight=4')
        return result
    monkeypatch.setattr(single_image, 'run_converter', race)
    existing = tmp_path / 'live/Background'
    work = tmp_path / 'work'
    pub = Publication(work, tmp_path / 'journal', [existing.parent])
    with pytest.raises(RuntimeError, match='changed'):
        single_image.prepare(source, work / 'Background', installed, work, existing=existing, publication=pub)
    assert not asset_file(existing, '.png').exists()


def test_real_game_index_accepts_multiple_animates_records(installed, tmp_path):
    from ini_to_prefab.atlas_publication import validate_game_index
    mui = tmp_path / 'client/mui'
    atlases = {}
    for name in ('First', 'Second'):
        base = mui / 'UIAtlas2/dx' / name
        payload = asset_file(base, '.json')
        write_json(payload, [{'name': name + '_0.png', 'rect': {'x': 0, 'y': 0, 'w': 4, 'h': 4}},
                             {'name': 'animates', 'animates': {'0': [{'frame': 0, 'interval': 100}]}}])
        atlases[base] = payload
    cwd = tmp_path / 'index-work'
    cwd.mkdir()
    output = mui / 'Lua/Tab'
    output.mkdir(parents=True)
    (cwd / 'SpriteNameToFile.ini').write_text(output.as_posix() + '\n' + (mui / 'UIAtlas2').as_posix() + '\n', encoding='utf-8')
    executable = OFFICIAL.parents[1] / 'SpriteNameToFile/SpriteNameToFile.exe'
    subprocess.run([str(executable)], cwd=cwd, check=True, capture_output=True)
    validate_game_index(output / 'UISpriteNameToFileTab.lua', atlases, mui)


def test_many_frames_in_long_ascii_work_path_use_short_converter_output(installed, tmp_path):
    source = make_uitex(installed, sizes=((4, 4),) * 300)
    work = tmp_path / ('long_task_output_' * 4)
    converted = official.convert_atlas(source, installed, work)
    assert len(converted['cuts']) == 300
    assert len(subprocess.list2cmdline([str(p) for p in converted['cuts']])) > 32767
    assert all(p.is_file() and p.is_relative_to(work) for p in converted['cuts'])
    assert set(converted['packed']['frames']) == {f'Panel_Frames_{i}.png' for i in range(300)}
    # The real files outlive the mapping; no ephemeral drive may escape to callers.
    assert converted['base'].is_relative_to(work)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows path length limit')
def test_visual_copies_and_cleans_long_official_cut_paths(installed, tmp_path, monkeypatch):
    atlas_name = 'LongSourceFrameName' * 2
    source = make_uitex(installed, f'Panel/{atlas_name}')
    # Keep the packed atlas path short and push the nested source cuts past MAX_PATH.
    work = tmp_path / ('x' * max(1, 145 - len(str(tmp_path)) - 1))
    monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
    audit = {
        'sections': {'Image': {'._WndType': 'Image', 'Image': source.relative_to(installed).as_posix(), 'Frame': '0'}},
        'visual': {'nodes': {}},
    }

    assets = work / 'staged_project_directory' / 'assets'
    manifest = visual.prepare_visual_assets([audit], installed, tmp_path / 'existing', assets,
                                            work_root=work, state_root=tmp_path / 'state/atlases')
    assert not manifest['unknowns']
    io_work = filesystem_path(work, descendants=True)
    originals = {cut.name: cut for cut in io_work.glob('official_*/Panel/*_slices/*/*.png')}
    assert len(originals) == len(manifest['sourceFrames']) == 2
    check_snapshot(manifest['outputs'])
    for entry in manifest['sourceFrames']:
        staged = Path(entry['path'])
        original = originals[staged.name]
        assert len(str(work / original.relative_to(io_work))) > 260
        assert len(str(staged)) > 260
        assert filesystem_path(staged).read_bytes() == original.read_bytes()

    safe_remove_task(work, tmp_path)
    assert not work.exists()
