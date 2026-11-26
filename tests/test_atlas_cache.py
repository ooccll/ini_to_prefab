import copy
import plistlib
from pathlib import Path

import pytest
from PIL import Image

from ini_to_prefab import atlas, resource_identity, toolkit, visual
from ini_to_prefab.atlas import SUFFIXES, asset_file, check_texture_links, publish_atlas
from ini_to_prefab.core import _write_atlas_meta
from ini_to_prefab.publication import Publication
from ini_to_prefab.resource_identity import (PACKED_SUFFIXES, METADATA_SUFFIXES, atlas_cache_record,
                                            cache_file, reusable, metadata_reusable)
from ini_to_prefab.toolkit import read_json, sha256, write_json


@pytest.fixture
def cached_atlas(tmp_path, monkeypatch):
    client = tmp_path/'client'
    raw = 'ui/Image/Common/Test.UITex'
    source = client/raw
    source.parent.mkdir(parents=True)
    Image.new('RGBA', (12, 12), (50, 100, 150, 255)).save(source, format='PNG')
    packed = {'metadata': {'size': '{12,12}'}, 'frames': {
        'legacy_0000.png': {'frame': '{{0,0},{12,12}}', 'offset': '{-1,1}', 'sourceSize': '{14,14}', 'rotated': False},
        'legacy_0000__slice10.png': {'frame': '{{0,0},{12,12}}', 'offset': '{-1,1}', 'sourceSize': '{14,14}', 'rotated': False}}}
    generated = tmp_path/'generated/atlas'; generated.parent.mkdir()
    _write_atlas_meta(generated, packed, raw.casefold())
    atlas_root = tmp_path/'live'
    base = atlas_root/'Common/Test'
    publish_atlas(source, packed, read_json(asset_file(generated, '.png.meta')),
                  read_json(asset_file(generated, '.plist.meta')), base, client,
                  work_root=tmp_path/'initial-work')
    fingerprint = {'version': 1, 'packing': 'test-packing',
                   'tools': {'merge': 'merge-hash', 'packer': 'packer-hash'},
                   'source': sha256(source)}
    state = tmp_path/'state'
    cache = cache_file(state, base)
    write_json(cache, {'fingerprint': fingerprint, 'files': {s: sha256(asset_file(base,s)) for s in SUFFIXES}})
    from atlas_backend_fixture import fake_backend
    fake_backend(monkeypatch, source, base, packed)
    return client, raw, source, atlas_root, base, state, cache, fingerprint


@pytest.mark.parametrize('legacy', [True, False])
@pytest.mark.parametrize('suffix', METADATA_SUFFIXES)
def test_metadata_rewrite_keeps_packed_cache_valid(cached_atlas, legacy, suffix):
    *_, base, state, cache, fingerprint = cached_atlas
    if not legacy: write_json(cache, atlas_cache_record(base, fingerprint))
    assert metadata_reusable(base,cache)
    metadata = read_json(asset_file(base,suffix))
    metadata['uuid'] = 'new-imported-identity'
    write_json(asset_file(base,suffix), metadata)
    assert reusable(base,cache,fingerprint)
    assert not metadata_reusable(base,cache)


@pytest.mark.parametrize('suffix', PACKED_SUFFIXES)
@pytest.mark.parametrize('failure', ['changed', 'missing'])
def test_modified_or_missing_packed_output_invalidates_cache(cached_atlas, suffix, failure):
    *_, base, state, cache, fingerprint = cached_atlas
    write_json(cache, atlas_cache_record(base, fingerprint))
    path = asset_file(base, suffix)
    if failure == 'missing': path.unlink()
    else: path.write_bytes(path.read_bytes()+b'changed')
    assert not reusable(base,cache,fingerprint)


@pytest.mark.parametrize('field', ['source','packing','tools'])
def test_source_tools_and_options_still_invalidate_cache(cached_atlas, field):
    *_, base, state, cache, fingerprint = cached_atlas
    changed = copy.deepcopy(fingerprint)
    changed[field] = 'changed'
    assert not reusable(base,cache,changed)


def test_unknown_or_malformed_cache_is_not_reused(cached_atlas):
    *_, base, state, cache, fingerprint = cached_atlas
    for data in ([], None, {'version':3}, {'version':2, 'fingerprint':fingerprint, 'packedFiles':{}}):
        write_json(cache,data)
        assert not reusable(base,cache,fingerprint)


def prepare(cached_atlas, tmp_path, monkeypatch, image_type=0, publication=None, atlas_asset_subdir=None):
    client, raw, source, atlas_root, base, state, cache, fingerprint = cached_atlas
    monkeypatch.setattr(resource_identity,'packing_fingerprint',lambda client: {k:v for k,v in fingerprint.items() if k!='source'})
    monkeypatch.setattr(toolkit,'read_ini',lambda path: {})
    def forbidden(*args, **kwargs):
        raise AssertionError('A packed cache hit must not launch packing or compression tools')
    monkeypatch.setattr(visual.subprocess,'run',forbidden)
    audit = {'sections': {'Image': {'._WndType':'Image','Image':raw,'Frame':'0','ImageType':str(image_type)}},
             'visual': {'nodes': {'Image': {'resource': {'imageType':image_type,'selectedFrame':0,'frameKnown':True}}}}}
    return visual.prepare_visual_assets([audit], client, atlas_root, tmp_path/'candidate/project/assets',
        atlas_destination=atlas_root, state_root=state, work_root=tmp_path/'work', publication=publication,
        atlas_asset_subdir=atlas_asset_subdir)


def test_cached_atlas_can_stage_in_custom_uiatlas2_subdir(cached_atlas, tmp_path, monkeypatch):
    manifest = prepare(cached_atlas, tmp_path, monkeypatch, atlas_asset_subdir='UIAtlas2/common')
    dest = tmp_path/'candidate/project/assets/UIAtlas2/common/Common/Test'
    assert manifest['atlasAssetRoot'] == str((tmp_path/'candidate/project/assets/UIAtlas2/common').resolve())
    assert check_texture_links(dest)['uuid']


def test_cache_hit_repairs_geometry_and_links_preserving_live_identities(cached_atlas, tmp_path, monkeypatch):
    client, raw, source, atlas_root, base, state, cache, fingerprint = cached_atlas
    png_meta = read_json(asset_file(base,'.png.meta')); png_meta.update(uuid='live-texture', filterMode='custom', width=999)
    write_json(asset_file(base,'.png.meta'),png_meta)
    meta = read_json(asset_file(base,'.plist.meta')); meta['uuid']='live-atlas';meta.pop('rawTextureUuid')
    normal=meta['subMetas']['legacy_0000.png']
    normal.update(uuid='live-frame',width=999,rawWidth=999,trimX=999,borderLeft=2,borderRight=3)
    normal.pop('rawTextureUuid')
    meta['subMetas']['legacy_0000__slice10.png'].update(uuid='live-unused-slice',borderLeft=0)
    write_json(asset_file(base,'.plist.meta'),meta)
    for suffix,uid in (('.json.meta','live-json'),):
        m=read_json(asset_file(base,suffix));m['uuid']=uid;write_json(asset_file(base,suffix),m)
    before={s:asset_file(base,s).read_bytes() for s in SUFFIXES}
    manifest=prepare(cached_atlas,tmp_path,monkeypatch,image_type=11)
    dest=tmp_path/'candidate/project/assets/UIAtlas/Common/Test'
    fixed=check_texture_links(dest)
    assert manifest['cacheSummary']=={'packedReused':1,'metadataRefreshed':1,'rebuilt':0}
    assert fixed['uuid']=='live-atlas' and fixed['rawTextureUuid']=='live-texture'
    restored=fixed['subMetas']['legacy_0000.png']
    assert restored['uuid']=='live-frame' and restored['width']==12 and restored['rawWidth']==14 and restored['trimX']==0
    assert restored['offsetX']==-1 and restored['borderLeft']==4 and restored['borderRight']==4
    assert set(fixed['subMetas']) == {'legacy_0000.png'}
    assert not any('__slice' in entry['name'] for entry in read_json(asset_file(dest, '.json')))
    assert read_json(asset_file(dest,'.png.meta'))['filterMode']=='custom'
    assert read_json(asset_file(dest,'.json.meta'))['uuid']=='live-json'
    assert asset_file(dest,'.png').read_bytes()==before['.png']
    assert {s:asset_file(base,s).read_bytes() for s in SUFFIXES}==before
    assert cache.read_bytes() and 'version' not in read_json(cache)
    updated=read_json(tmp_path/'candidate/project/cache'/cache.name)
    assert updated['version']==2 and set(updated['packedFiles'])==set(PACKED_SUFFIXES)
    assert set(updated['metadataFiles'])==set(METADATA_SUFFIXES)
    assert updated['fingerprint']==fingerprint
    assert all(str(asset_file(base,s)) in {r['path'] for r in manifest['inputs']} for s in SUFFIXES)


def test_unchanged_metadata_uses_existing_preparation_path(cached_atlas, tmp_path, monkeypatch):
    def forbidden(*args):
        raise AssertionError('Unchanged metadata should not be reconstructed')
    monkeypatch.setattr(resource_identity,'prepare_cached_atlas',forbidden)
    manifest=prepare(cached_atlas,tmp_path,monkeypatch)
    assert manifest['cacheSummary']=={'packedReused':1,'metadataRefreshed':0,'rebuilt':0}


def test_changed_source_rebuilds_pixels_and_compression(cached_atlas, tmp_path, monkeypatch):
    client, raw, source, atlas_root, base, state, cache, fingerprint = cached_atlas
    Image.new('RGBA', (12,12), (0,0,255,255)).save(source, format='PNG')
    monkeypatch.setattr(resource_identity,'packing_fingerprint',lambda client: {k:v for k,v in fingerprint.items() if k!='source'})
    monkeypatch.setattr(toolkit,'read_ini',lambda path: {})
    from atlas_backend_fixture import fake_backend
    calls = fake_backend(monkeypatch, source, base, plistlib.loads(asset_file(base, '.plist').read_bytes()))
    audit={'sections':{'Image':{'._WndType':'Image','Image':raw,'Frame':'0'}},
           'visual':{'nodes':{'Image':{'resource':{'selectedFrame':0,'frameKnown':True}}}}}
    manifest=visual.prepare_visual_assets([audit],client,atlas_root,tmp_path/'candidate/project/assets',
        atlas_destination=atlas_root,state_root=state,work_root=tmp_path/'work')
    assert calls == [source]
    assert manifest['cacheSummary']=={'packedReused':0,'metadataRefreshed':0,'rebuilt':1}
    dest=tmp_path/'candidate/project/assets/UIAtlas/Common/Test'
    with Image.open(asset_file(dest,'.png')) as image:assert image.getpixel((0,0))==(0,0,255,255)
    assert check_texture_links(dest)['subMetas']['legacy_0000.png']['uuid']==read_json(asset_file(base,'.plist.meta'))['subMetas']['legacy_0000.png']['uuid']
    assert read_json(tmp_path/'candidate/project/cache'/cache.name)['fingerprint']['source']==sha256(source)


@pytest.mark.parametrize('fail_validation', [False, True])
def test_split_cache_upgrade_is_committed_or_rolled_back_with_resources(cached_atlas, tmp_path, monkeypatch, fail_validation):
    client, raw, source, atlas_root, base, state, cache, fingerprint = cached_atlas
    metadata=read_json(asset_file(base,'.png.meta'));metadata['filterMode']='custom'
    write_json(asset_file(base,'.png.meta'),metadata)
    before={asset_file(base,s):asset_file(base,s).read_bytes() for s in SUFFIXES}
    before[cache]=cache.read_bytes()
    work=tmp_path/'publication';work.mkdir()
    publication=Publication(work,tmp_path/'journals',[atlas_root])
    manifest=prepare(cached_atlas,tmp_path,monkeypatch,publication=publication)
    assert manifest['cacheSummary']['metadataRefreshed']==1
    assert cache.read_bytes()==before[cache]
    dest=tmp_path/'candidate/project/assets/UIAtlas/Common/Test'
    for suffix in SUFFIXES:publication.add(asset_file(dest,suffix),asset_file(base,suffix))
    def validate():
        check_texture_links(base)
        if fail_validation:raise RuntimeError('injected final validation failure')
    if fail_validation:
        with pytest.raises(RuntimeError,match='injected'):publication.commit(validate)
        assert {p:p.read_bytes() for p in before}==before
    else:
        publication.commit(validate)
        assert read_json(cache)['version']==2
        assert reusable(base,cache,fingerprint) and metadata_reusable(base,cache)
        meta=read_json(asset_file(base,'.json.meta'));meta['creatorImportMarker']=True
        write_json(asset_file(base,'.json.meta'),meta)
        assert reusable(base,cache,fingerprint) and not metadata_reusable(base,cache)


@pytest.mark.parametrize('failure', ['ambiguous_frame','numeric_uuid'])
def test_uncertain_identity_stops_without_repacking(cached_atlas, tmp_path, monkeypatch, failure):
    *_, base, state, cache, fingerprint = cached_atlas
    if failure=='numeric_uuid':write_json(asset_file(base,'.png.meta'),{'uuid':42})
    else:
        meta=read_json(asset_file(base,'.plist.meta'))
        if failure=='missing_frame':del meta['subMetas']['legacy_0000.png']
        else:meta['subMetas']['other_0000.png']=copy.deepcopy(meta['subMetas']['legacy_0000.png'])
        write_json(asset_file(base,'.plist.meta'),meta)
    with pytest.raises(ValueError):prepare(cached_atlas,tmp_path,monkeypatch)
    assert not (tmp_path/'candidate/project/assets/UIAtlas/Common/Test.png').exists()


@pytest.mark.parametrize('failure', ['missing_meta', 'empty_uuid', 'missing_frame'])
def test_missing_importer_identity_recovers_without_repacking(cached_atlas, tmp_path, monkeypatch, failure):
    *_, base, state, cache, fingerprint = cached_atlas
    before = {s: asset_file(base, s).read_bytes() for s in PACKED_SUFFIXES}
    if failure == 'missing_meta':
        asset_file(base, '.json.meta').unlink()
    elif failure == 'empty_uuid':
        write_json(asset_file(base, '.png.meta'), {'uuid': ''})
    else:
        meta = read_json(asset_file(base, '.plist.meta'))
        del meta['subMetas']['legacy_0000.png']
        write_json(asset_file(base, '.plist.meta'), meta)
    manifest = prepare(cached_atlas, tmp_path, monkeypatch)
    dest = Path(manifest['atlasAssetRoot'])/'Common/Test'
    check_texture_links(dest)
    assert manifest['cacheSummary']['packedReused'] == 1
    assert asset_file(dest, '.png').read_bytes() == before['.png']
    assert read_json(asset_file(dest, '.json.meta'))['uuid']


def test_legacy_ktx_files_are_not_required_or_republished(cached_atlas, tmp_path, monkeypatch):
    *_, base, state, cache, fingerprint = cached_atlas
    legacy = read_json(cache)
    for suffix in ('.ktx', '.ktx.meta'):
        legacy['files'][suffix] = 'obsolete-cache-entry'
        asset_file(base, suffix).write_bytes(b'invalid obsolete KTX')
    write_json(cache, legacy)
    assert reusable(base, cache, fingerprint) and metadata_reusable(base, cache)
    manifest = prepare(cached_atlas, tmp_path, monkeypatch)
    dest = Path(manifest['atlasAssetRoot']) / 'Common/Test'
    check_texture_links(dest)
    assert manifest['cacheSummary']['packedReused'] == 1
    assert not asset_file(dest, '.ktx').exists()
    assert not asset_file(dest, '.ktx.meta').exists()


def test_target_first_reuses_atlas_without_cache_or_source(cached_atlas, tmp_path, monkeypatch):
    client, raw, source, atlas_root, base, state, cache, _ = cached_atlas
    source.unlink()
    cache.write_text('malformed cache', encoding='utf-8')
    monkeypatch.setattr(toolkit, 'read_ini', lambda path: {})
    monkeypatch.setattr(resource_identity, 'cache_file', lambda *args: pytest.fail('cache must not be read'))
    from ini_to_prefab import official_resources
    monkeypatch.setattr(official_resources, 'convert_atlas', lambda *args: pytest.fail('existing atlas must not be packed'))
    audit = {'sections': {'Image': {'._WndType': 'Image', 'Image': raw, 'Frame': '0', 'ImageType': '10'}},
             'visual': {'nodes': {}}}
    work = tmp_path / 'publication'
    publication = Publication(work, tmp_path / 'journals', [atlas_root])
    manifest = visual.prepare_visual_assets([audit], client, atlas_root, work / 'project/assets',
        atlas_destination=atlas_root, state_root=state, publication=publication, reuse_target_assets=True)
    assert manifest['cacheSummary'] == {'packedReused': 1, 'metadataRefreshed': 0, 'rebuilt': 0}
    assert len(manifest['reusedFiles']) == len(SUFFIXES)
    assert all(Path(target).read_bytes() == Path(staged).read_bytes() for target, staged in manifest['reusedFiles'].items())
    assert manifest['warnings'] == [{'code': 'target_slice_borders_missing', 'image': raw, 'frame': 0}]
    assert not publication.files and not publication.generated
    assert cache.read_text(encoding='utf-8') == 'malformed cache'


def test_target_first_reports_partial_atlas(cached_atlas, tmp_path, monkeypatch):
    client, raw, source, atlas_root, base, state, _, _ = cached_atlas
    asset_file(base, '.plist.meta').unlink()
    monkeypatch.setattr(toolkit, 'read_ini', lambda path: {})
    audit = {'sections': {'Image': {'._WndType': 'Image', 'Image': raw, 'Frame': '0'}},
             'visual': {'nodes': {}}}
    with pytest.raises(ValueError, match=r'缺少 Test\.plist\.meta'):
        visual.prepare_visual_assets([audit], client, atlas_root, tmp_path / 'stage/assets',
            atlas_destination=atlas_root, state_root=state, reuse_target_assets=True)
    assert not asset_file(base, '.plist.meta').exists()


def test_target_first_packs_only_the_missing_atlas(cached_atlas, tmp_path, monkeypatch):
    client, raw, source, atlas_root, base, state, _, _ = cached_atlas
    new_source = source.with_name('New.UITex')
    new_source.write_bytes(source.read_bytes())
    from atlas_backend_fixture import fake_backend
    calls = fake_backend(monkeypatch, source, base, plistlib.loads(asset_file(base, '.plist').read_bytes()))
    monkeypatch.setattr(toolkit, 'read_ini', lambda path: {})
    monkeypatch.setattr(resource_identity, 'cache_file', lambda *args: pytest.fail('cache must not be read'))
    audit = {'sections': {'Old': {'._WndType': 'Image', 'Image': raw, 'Frame': '0'},
                         'New': {'._WndType': 'Image', 'Image': 'ui/Image/Common/New.UITex', 'Frame': '0'}},
             'visual': {'nodes': {}}}
    manifest = visual.prepare_visual_assets([audit], client, atlas_root, tmp_path / 'stage/assets',
        atlas_destination=atlas_root, state_root=state, work_root=tmp_path / 'work', reuse_target_assets=True)
    assert calls == [new_source]
    assert manifest['cacheSummary'] == {'packedReused': 1, 'metadataRefreshed': 0, 'rebuilt': 1}
    assert check_texture_links(tmp_path / 'stage/assets/UIAtlas/Common/New')['subMetas']


@pytest.mark.parametrize('raw, target', [('ui/Image/Common/Existing.tga', 'Texture/Common/Existing'),
                                         ('ui/Image/item_pic/Existing.UITex', 'Resource/item_pic/Existing')])
def test_target_first_uses_existing_single_image_format(tmp_path, monkeypatch, raw, target):
    from ini_to_prefab.core import AtlasResolver, ConversionOptions
    from ini_to_prefab.single_image import image_meta

    client = tmp_path / 'client'
    base = tmp_path / 'live' / target
    base.parent.mkdir(parents=True)
    Image.new('RGBA', (12, 12), (50, 100, 150, 255)).save(asset_file(base, '.png'))
    meta = image_meta(base, 12, 12, {})
    write_json(asset_file(base, '.png.meta'), meta)
    monkeypatch.setattr(toolkit, 'read_ini', lambda path: {})
    atlas_root = tmp_path / 'live/UIAtlas'
    assets = tmp_path / 'stage/assets'
    audit = {'sections': {'Image': {'._WndType': 'Image', 'Image': raw}}, 'visual': {'nodes': {}}}
    manifest = visual.prepare_visual_assets([audit], client, atlas_root, assets,
        atlas_destination=atlas_root, reuse_target_assets=True)
    assert manifest['cacheSummary']['packedReused'] == 1
    options = ConversionOptions(client / 'Screen.ini', assets / 'Prefab', client, assets / 'UIAtlas',
                                visual_assets=manifest)
    assert AtlasResolver(options, {'warnings': []}).resolve(raw, 0)['uuid'] == meta['subMetas'][base.name]['uuid']
