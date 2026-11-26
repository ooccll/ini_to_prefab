import shutil
import struct
from pathlib import Path

from PIL import Image
import pytest

from ini_to_prefab import atlas_batch as batch, single_image, toolkit, visual
from ini_to_prefab.atlas import SUFFIXES, asset_file
from ini_to_prefab.batch_atlas_asset import build_atlas
from ini_to_prefab.core import ConversionOptions, AtlasResolver, prepare_atlases
from ini_to_prefab.creator_atlas import write_meta
from ini_to_prefab.publication import Publication, digest
from ini_to_prefab.toolkit import read_json, write_json
from test_atlas_batch import _make_atlas


def make_icon(tmp_path, widths=(2,), directory='icon'):
    folder = tmp_path / f'client/ui/Image/{directory}/skill'
    folder.mkdir(parents=True)
    source = _make_atlas(folder, widths)
    pixels = Image.new('RGBA', (4, 4))
    pixels.putdata([(x * 13, x * 7, x * 3, x * 17) for x in range(16)])
    pixels.save(source.with_suffix('.Tga'))
    if len(widths) == 1:
        data = bytearray(source.read_bytes())
        struct.pack_into('<2i', data, 92, 1, 1)
        source.write_bytes(data)
    return source, pixels


def legacy_icon(source, target, tmp_path):
    target.parent.mkdir(parents=True)
    staged, _ = build_atlas(source, source.parents[2], tmp_path / 'legacy-work', target)
    for suffix in SUFFIXES:
        shutil.copyfile(asset_file(staged, suffix), asset_file(target, suffix))
    old = read_json(asset_file(target, '.plist.meta'))
    frame = next(iter(old['subMetas'].values()))
    frame['borderLeft'] = 1
    write_meta(asset_file(target, '.plist.meta'), old)
    for suffix in ('.ktx', '.ktx.meta'):
        asset_file(target, suffix).write_bytes(b'obsolete')
    return read_json(asset_file(target, '.png.meta')), frame


@pytest.mark.parametrize('destination', ['JX3Native/ui/UIAtlas', 'UIAtlas2/dx', 'out'])
@pytest.mark.parametrize('directory', ['icon', 'item_pic'])
def test_icon_outputs_exact_frame_pixels_and_only_png_and_meta(tmp_path, directory, destination):
    source, pixels = make_icon(tmp_path, directory=directory)
    output = tmp_path / destination
    assert batch.convert_directory(source.parent, output) == batch.BatchResult(1, 0, 0)
    base = (output.parent / f'Resource/{directory}/skill/Frames' if output.name == 'UIAtlas' else output / 'Frames')
    assert {p.name for p in base.parent.iterdir()} == {'Frames.png', 'Frames.png.meta'}
    with Image.open(asset_file(base, '.png')) as actual:
        assert actual.size == (2, 2)
        assert actual.tobytes() == pixels.crop((1, 1, 3, 3)).tobytes()
    assert single_image.validate(base)['type'] == 'sprite'


@pytest.mark.parametrize('directory', ['icon', 'item_pic'])
def test_existing_icon_migrates_uuid_borders_and_removes_atlas_companions(tmp_path, directory):
    source, _ = make_icon(tmp_path, directory=directory)
    target = tmp_path / f'JX3Native/ui/Resource/{directory}/skill/Frames'
    texture, frame = legacy_icon(source, target, tmp_path)
    for _ in range(2):
        assert batch.convert_directory(source.parent, target.parents[3] / 'UIAtlas') == batch.BatchResult(1, 0, 0)
        meta = single_image.validate(target)
        assert meta['uuid'] == texture['uuid']
        assert meta['subMetas']['Frames']['uuid'] == frame['uuid']
        assert meta['subMetas']['Frames']['borderLeft'] == 1
        assert {p.name for p in target.parent.iterdir()} == {'Frames.png', 'Frames.png.meta'}


@pytest.mark.parametrize('directory', ['icon', 'item_pic'])
def test_failed_icon_migration_restores_all_prior_files(tmp_path, directory, monkeypatch):
    source, _ = make_icon(tmp_path, directory=directory)
    target = tmp_path / f'JX3Native/ui/Resource/{directory}/skill/Frames'
    legacy_icon(source, target, tmp_path)
    before = {p: p.read_bytes() for p in target.parent.iterdir()}
    validate = single_image.validate
    def reject(base):
        if base == target:
            raise ValueError('injected validation failure')
        return validate(base)
    monkeypatch.setattr(single_image, 'validate', reject)
    assert batch.convert_directory(source.parent, target.parents[3] / 'UIAtlas') == batch.BatchResult(0, 0, 1)
    assert {p: p.read_bytes() for p in target.parent.iterdir()} == before


@pytest.mark.parametrize('widths,expected', [((0,), batch.BatchResult(0, 1, 0))])
@pytest.mark.parametrize('directory', ['icon', 'item_pic'])
def test_invalid_or_empty_icons_preserve_existing_outputs(tmp_path, directory, widths, expected):
    source, _ = make_icon(tmp_path, widths, directory=directory)
    output = tmp_path / 'out'
    output.mkdir()
    asset_file(output / 'Frames', '.png').write_bytes(b'keep existing')
    assert batch.convert_directory(source.parent, output) == expected
    assert asset_file(output / 'Frames', '.png').read_bytes() == b'keep existing'


@pytest.mark.parametrize('destination', ['JX3Native/ui/UIAtlas', 'UIAtlas2/dx', 'out'])
@pytest.mark.parametrize('directory', ['icon', 'item_pic'])
def test_multiframe_icons_remain_atlases(tmp_path, directory, destination):
    source, _ = make_icon(tmp_path, (2, 3), directory=directory)
    output = tmp_path / destination
    assert batch.convert_directory(source.parent, output) == batch.BatchResult(1, 0, 0)
    base = output.parent / f'Resource/{directory}/skill/Frames' if output.name == 'UIAtlas' else output / 'Frames'
    assert all(asset_file(base, suffix).is_file() for suffix in SUFFIXES)
    assert len(batch.check_texture_links(base)['subMetas']) == 2
    assert read_json(asset_file(base, '.png.meta'))['type'] == 'raw'


@pytest.mark.parametrize('directory', ['icon', 'item_pic'])
def test_icon_switches_between_single_and_atlas_preserving_frame_zero_uuid(tmp_path, directory):
    source, _ = make_icon(tmp_path, directory=directory)
    output = tmp_path / 'JX3Native/ui/UIAtlas'
    base = output.parent / f'Resource/{directory}/skill/Frames'
    assert batch.convert_directory(source.parent, output) == batch.BatchResult(1, 0, 0)
    previous = single_image.validate(base)
    frame_uuid = previous['subMetas']['Frames']['uuid']
    _make_atlas(source.parent, (2, 3))
    assert batch.convert_directory(source.parent, output) == batch.BatchResult(1, 0, 0)
    atlas = batch.check_texture_links(base)
    assert atlas['subMetas'][f'{directory}_skill_Frames_0.png']['uuid'] == frame_uuid
    assert not read_json(asset_file(base, '.png.meta'))['subMetas']
    _make_atlas(source.parent, (2,))
    assert batch.convert_directory(source.parent, output) == batch.BatchResult(1, 0, 0)
    assert single_image.validate(base)['subMetas']['Frames']['uuid'] == frame_uuid
    assert {p.name for p in base.parent.iterdir()} == {'Frames.png', 'Frames.png.meta'}


def test_recovery_restores_deleted_atlas_companions(tmp_path):
    work = tmp_path / 'work'
    backup = work / 'backups/0'
    backup.parent.mkdir(parents=True)
    backup.write_bytes(b'old atlas')
    removed = tmp_path / 'Frames.plist'
    write_json(work / 'publication.json', {'status': 'publishing', 'files': [
        {'target': str(removed), 'source': None, 'operation': 'delete', 'before': digest(backup),
         'after': None, 'backup': str(backup), 'written': False}]})
    batch._recover(work, [removed])
    assert removed.read_bytes() == b'old atlas'


@pytest.mark.parametrize('directory', ['icon', 'item_pic'])
def test_low_level_icon_preparation_and_resolver_use_single_png(tmp_path, directory):
    source, _ = make_icon(tmp_path, directory=directory)
    client = tmp_path / 'client'
    options = ConversionOptions(source, tmp_path / 'assets/Prefab', client,
        tmp_path / 'JX3Native/ui/UIAtlas', work_root=tmp_path / 'work').resolve()
    raw = source.relative_to(client).as_posix()
    report = {'warnings': [], 'errors': [], 'resources': []}
    prepare_atlases(options, {'Icon': {'Image': raw}}, report)
    assert not report['warnings'], report
    result = AtlasResolver(options, report).resolve(raw, 0)
    assert result['atlas_uuid'] is None
    assert Path(result['path']) == tmp_path / f'JX3Native/ui/Resource/{directory}/skill/Frames.png'


@pytest.mark.parametrize('directory', ['icon', 'item_pic'])
def test_visual_icon_preparation_migrates_existing_atlas_without_game_index(tmp_path, directory, monkeypatch):
    monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
    source, _ = make_icon(tmp_path, directory=directory)
    client = tmp_path / 'client'
    existing = tmp_path / f'live/Resource/{directory}/skill/Frames'
    _, original = legacy_icon(source, existing, tmp_path)
    raw = source.relative_to(client).as_posix()
    audit = {'sections': {'Icon': {'._WndType': 'Image', 'Image': raw, 'Frame': '0'}}, 'visual': {'nodes': {}}}
    work = tmp_path / 'work'
    publication = Publication(work, tmp_path / 'journals', [tmp_path / 'live'])
    manifest = visual.prepare_visual_assets([audit], client, tmp_path / 'live/UIAtlas', tmp_path / 'candidate/assets',
        atlas_destination=tmp_path / 'live/UIAtlas', work_root=work, state_root=tmp_path / 'state', publication=publication)
    record = manifest['images'][visual.path_key(source)]
    assert record['directImage'] and 'gameIndex' not in manifest
    staged = Path(record['target'])
    for suffix in single_image.SUFFIXES:
        publication.add(asset_file(staged, suffix), asset_file(existing, suffix))
    from ini_to_prefab.asset_identity import verify_project_identities
    with pytest.raises(ValueError):
        verify_project_identities(publication.files, tmp_path / 'live')
    verify_project_identities(publication.files, tmp_path / 'live', removed=publication.removals)
    publication.commit(lambda: single_image.validate(existing))
    assert single_image.validate(existing)['subMetas']['Frames']['uuid'] == original['uuid']
    assert {p.name for p in existing.parent.iterdir()} == {'Frames.png', 'Frames.png.meta'}
