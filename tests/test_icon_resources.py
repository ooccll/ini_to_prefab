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


@pytest.mark.parametrize('selected', ['ui/Image', 'ui/Image/icon', 'ui/Image/icon/skill', 'loose/icon/skill'])
def test_icon_bundles_route_to_resource_preserving_names_and_uuids(tmp_path, selected):
    tree = 'loose' if selected.startswith('loose') else 'ui/Image'
    source = tmp_path / tree / 'icon/skill'
    source.mkdir(parents=True)
    _make_atlas(source, (2, 3))
    Image.new('RGB', (3, 4), 'red').save(source / 'Standalone.jpg')
    target = tmp_path / 'JX3Client/JX3Native/ui/UIAtlas'
    base = target.parent / 'Resource/icon/skill/Frames'
    for _ in range(2):
        assert batch.convert_directory(tmp_path / selected, target) == batch.BatchResult(2, 0, 0)
        assert all(asset_file(base, suffix).is_file() for suffix in SUFFIXES)
        meta = check_texture_links(base)
        if _ == 0:
            original = meta
        else:
            assert meta == original
        frames = plistlib.loads(asset_file(base, '.plist').read_bytes())['frames']
        assert set(frames) == {'icon_skill_Frames_0.png', 'icon_skill_Frames_1.png'}
        cuts = batch.slice_destination_for(target) / 'icon/skill/Frames'
        assert {p.name for p in cuts.iterdir()} == set(frames)
        assert batch.single_image.validate(base.with_name('Standalone'))['width'] == 3
    assert not (target / 'icon').exists()
    assert not (target.parent / 'Texture/icon').exists()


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
def test_icon_routing_keeps_legacy_and_plain_output_rules(root):
    assert image_root_for_atlas(Path(root), Path('icon/skill/A')) == Path(root)


def test_prefab_resolver_uses_moved_icon_image(tmp_path):
    client = tmp_path / 'client'
    raw = 'ui/Image/icon/item/Item.png'
    source = client / raw
    source.parent.mkdir(parents=True)
    Image.new('RGBA', (4, 5), 'red').save(source)
    options = ConversionOptions(tmp_path / 'Panel.ini', tmp_path / 'assets/Prefab', client,
                                tmp_path / 'assets/UIAtlas').resolve()
    report = {'warnings': [], 'errors': [], 'resources': []}
    prepare_atlases(options, {'Item': {'Image': raw}}, report)
    expected = tmp_path / 'assets/Resource/icon/item/Item.png'
    assert Path(AtlasResolver(options, report).resolve(raw, 0)['path']) == expected
    assert expected.is_file() and not report['warnings']


def test_visual_preparation_stages_icon_in_resource_and_keeps_existing_uuid(tmp_path, monkeypatch):
    from ini_to_prefab.single_image import prepare, validate
    monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
    client = tmp_path / 'client'
    raw = 'ui/Image/icon/item/Item.png'
    source = client / raw
    source.parent.mkdir(parents=True)
    Image.new('RGBA', (4, 5), 'red').save(source)
    atlas = tmp_path / 'live/UIAtlas'
    existing = tmp_path / 'live/Resource/icon/item/Item'
    prepare(source, existing, client, tmp_path / 'initial')
    original = validate(existing)
    assets = tmp_path / 'candidate/assets'
    audit = {'sections': {'Item': {'._WndType': 'Image', 'Image': raw, 'Frame': '0'}},
             'visual': {'nodes': {}}}
    manifest = visual.prepare_visual_assets([audit], client, atlas, assets,
        atlas_destination=atlas, work_root=tmp_path / 'work', state_root=tmp_path / 'state')
    staged = assets / 'Resource/icon/item/Item'
    assert validate(staged)['uuid'] == original['uuid']
    assert Path(manifest['images'][visual.path_key(source)]['finalTarget']) == existing
    assert not (assets / 'Texture/icon').exists()


def test_hd_icon_atlas_can_publish_to_existing_game_index_scan(tmp_path, monkeypatch):
    pub, job, _ = fixture(tmp_path, hd=True)
    base = job.game_root / 'Resource/icon/skill/Test'
    staged = write(job.work / 'icon.json', '[{"name":"icon_skill_Test_0.png"}]')
    pub.add(staged, asset_file(base, '.json'))
    job.register_atlas(base, staged)
    job.stage_index()
    fake_generator(monkeypatch, job)
    pub.commit(lambda: None)
    assert 'Resource/icon/skill/Test.json' in job.index_output.read_text(encoding='utf-8')
    with pytest.raises(ValueError, match='Atlas output must be inside'):
        job.register_atlas(job.game_root / 'Resource/other/Test', staged)
