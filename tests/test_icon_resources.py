from pathlib import Path
import plistlib

from PIL import Image
import pytest

from ini_to_prefab import atlas_batch as batch, toolkit, visual
from ini_to_prefab.atlas import SUFFIXES, asset_file, check_texture_links
from ini_to_prefab.core import AtlasResolver, ConversionOptions, prepare_atlases
from ini_to_prefab.default_paths import image_root_for_atlas
from test_atlas_batch import _make_atlas
from test_atlas_publication import fixture, fake_generator, write


@pytest.mark.parametrize('directory', ['icon', 'Active', 'Adventure', 'ChaptersTga', 'item_pic'])
@pytest.mark.parametrize('selection', ['image_root', 'directory', 'subdirectory', 'loose_subdirectory'])
def test_isolated_bundles_route_to_resource_preserving_names_and_uuids(tmp_path, selection, directory):
    tree = 'loose' if selection == 'loose_subdirectory' else 'ui/Image'
    source = tmp_path / tree / directory / 'skill'
    source.mkdir(parents=True)
    selected = tmp_path / tree if selection == 'image_root' else source.parent if selection == 'directory' else source
    _make_atlas(source, (2,) if directory in {'icon', 'item_pic'} else (2, 3))
    Image.new('RGB', (3, 4), 'red').save(source / 'Standalone.jpg')
    target = tmp_path / 'JX3Client/JX3Native/ui/UIAtlas'
    base = target.parent / 'Resource' / directory / 'skill/Frames'
    for _ in range(2):
        assert batch.convert_directory(selected, target) == batch.BatchResult(2, 0, 0)
        icon = directory in {'icon', 'item_pic'}
        suffixes = ('.png', '.png.meta') if icon else SUFFIXES
        assert all(asset_file(base, suffix).is_file() for suffix in suffixes)
        meta = batch.single_image.validate(base) if icon else check_texture_links(base)
        if _ == 0:
            original = meta
        else:
            assert meta == original
        cuts = batch.slice_destination_for(target) / directory / 'skill/Frames'
        if icon:
            assert not asset_file(base, '.plist').exists() and not cuts.exists()
        else:
            frames = plistlib.loads(asset_file(base, '.plist').read_bytes())['frames']
            assert set(frames) == {f'{directory}_skill_Frames_0.png', f'{directory}_skill_Frames_1.png'}
            assert {p.name for p in cuts.iterdir()} == set(frames)
        assert batch.single_image.validate(base.with_name('Standalone'))['width'] == 3
    assert not (target / directory).exists()
    assert not (target.parent / 'Texture' / directory).exists()


def test_icon_and_regular_resources_route_in_same_batch_and_detect_collisions(tmp_path):
    source = tmp_path / 'input'
    for relative in ['icon/item/A.png', 'icon/item/A.bmp', 'icon/item/Valid.png', 'Panel/Image.png']:
        file = source / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (2, 3), 'blue').save(file)
    target = tmp_path / 'UIAtlas/Event'
    assert batch.convert_directory(source, target) == batch.BatchResult(2, 0, 2)
    assert (tmp_path / 'Resource/icon/item/Valid.png').is_file()
    assert (tmp_path / 'Texture/Event/Panel/Image.png').is_file()
    assert not (tmp_path / 'Resource/icon/item/A.png').exists()


@pytest.mark.parametrize('root', ['UIAtlas2/dx', 'UIAtlas2/UIAtlas/Event', 'output'])
@pytest.mark.parametrize('directory', ['icon', 'Active', 'Adventure', 'ChaptersTga', 'item_pic'])
def test_isolated_routing_keeps_legacy_and_plain_output_rules(root, directory):
    assert image_root_for_atlas(Path(root), Path(directory) / 'skill/A') == Path(root)


@pytest.mark.parametrize('directory', ['icon', 'Active', 'Adventure', 'ChaptersTga', 'item_pic'])
def test_prefab_resolver_uses_moved_isolated_image(tmp_path, directory):
    client = tmp_path / 'client'
    raw = f'ui/Image/{directory}/item/Item.png'
    source = client / raw
    source.parent.mkdir(parents=True)
    Image.new('RGBA', (4, 5), 'red').save(source)
    options = ConversionOptions(tmp_path / 'Panel.ini', tmp_path / 'assets/Prefab', client,
                                tmp_path / 'assets/UIAtlas').resolve()
    report = {'warnings': [], 'errors': [], 'resources': []}
    prepare_atlases(options, {'Item': {'Image': raw}}, report)
    expected = tmp_path / 'assets/Resource' / directory / 'item/Item.png'
    assert Path(AtlasResolver(options, report).resolve(raw, 0)['path']) == expected
    assert expected.is_file() and not report['warnings']


@pytest.mark.parametrize('directory', ['icon', 'Active', 'Adventure', 'ChaptersTga', 'item_pic'])
def test_visual_preparation_stages_isolated_image_in_resource_and_keeps_existing_uuid(tmp_path, monkeypatch, directory):
    from ini_to_prefab.single_image import prepare, validate
    monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
    client = tmp_path / 'client'
    raw = f'ui/Image/{directory}/item/Item.png'
    source = client / raw
    source.parent.mkdir(parents=True)
    Image.new('RGBA', (4, 5), 'red').save(source)
    atlas = tmp_path / 'live/UIAtlas'
    existing = tmp_path / 'live/Resource' / directory / 'item/Item'
    prepare(source, existing, client, tmp_path / 'initial')
    original = validate(existing)
    assets = tmp_path / 'candidate/assets'
    audit = {'sections': {'Item': {'._WndType': 'Image', 'Image': raw, 'Frame': '0'}},
             'visual': {'nodes': {}}}
    manifest = visual.prepare_visual_assets([audit], client, atlas, assets,
        atlas_destination=atlas, work_root=tmp_path / 'work', state_root=tmp_path / 'state')
    staged = assets / 'Resource' / directory / 'item/Item'
    assert validate(staged)['uuid'] == original['uuid']
    assert Path(manifest['images'][visual.path_key(source)]['finalTarget']) == existing
    assert not (assets / 'Texture' / directory).exists()


@pytest.mark.parametrize('directory', ['icon', 'Active', 'Adventure', 'ChaptersTga', 'item_pic'])
def test_hd_isolated_atlas_can_publish_to_existing_game_index_scan(tmp_path, monkeypatch, directory):
    pub, job, _ = fixture(tmp_path, hd=True)
    base = job.game_root / 'Resource' / directory / 'skill/Test'
    staged = write(job.work / 'icon.json', '[{"name":"icon_skill_Test_0.png"}]')
    pub.add(staged, asset_file(base, '.json'))
    job.register_atlas(base, staged)
    job.stage_index()
    fake_generator(monkeypatch, job)
    pub.commit(lambda: None)
    assert f'Resource/{directory}/skill/Test.json' in job.index_output.read_text(encoding='utf-8')
    with pytest.raises(ValueError, match='Atlas output must be inside'):
        job.register_atlas(job.game_root / 'Resource/other/Test', staged)


@pytest.mark.parametrize('directory', ['Active2', 'AdventureOther', 'Chapters', 'Panel/Active'])
def test_other_directories_stay_in_texture(directory):
    assert image_root_for_atlas(Path('UIAtlas'), Path(directory) / 'Test.png', single=True) == Path('Texture')
