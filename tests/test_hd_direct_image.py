from pathlib import Path

import pytest
from PIL import Image

from ini_to_prefab import single_image
from ini_to_prefab.atlas import asset_file
from ini_to_prefab.core import AtlasResolver, ConversionOptions, prepare_atlases
from ini_to_prefab.default_paths import DEFAULT_ATLAS_ROOT, DEFAULT_TEXTURE_ROOT, texture_root_for_atlas


@pytest.mark.parametrize('atlas,texture', [
    ('UIAtlas', 'Texture'), ('UIAtlas/UIAtlas/Event', 'Texture/UIAtlas/Event'),
    ('UIAtlas2/dx', 'UIAtlas2/dx'), ('custom/UIAtlas', 'custom/UIAtlas'),
])
def test_texture_directory_preserves_relative_layout(atlas, texture):
    result = texture_root_for_atlas(Path(atlas))
    assert result == Path(texture) and not result.is_absolute()
    assert texture_root_for_atlas(DEFAULT_ATLAS_ROOT) == DEFAULT_TEXTURE_ROOT


@pytest.mark.parametrize('atlas,texture', [
    ('JX3Native/ui/UIAtlas/Event', 'JX3Native/ui/Texture/Event'),
    ('assets/UIAtlas/Event', 'assets/Texture/Event'),
    ('assets/UIAtlas2/dx', 'assets/UIAtlas2/dx'),
    ('assets/UIAtlas2/UIAtlas/Event', 'assets/UIAtlas2/UIAtlas/Event'),
    ('custom/UIAtlas/Event', 'custom/UIAtlas/Event'),
])
def test_low_level_direct_image_written_and_resolved_under_selected_layout(tmp_path, atlas, texture):
    source = tmp_path / 'client/ui/Image/Panel/Background.png'
    source.parent.mkdir(parents=True)
    Image.new('RGBA', (12, 10), 'red').save(source)
    options = ConversionOptions(tmp_path/'Panel.ini', tmp_path/'assets/Prefab', tmp_path/'client',
                                tmp_path/atlas, work_root=tmp_path/'work').resolve()
    image = 'ui/Image/Panel/Background.png'
    report = {'warnings': [], 'errors': [], 'resources': []}
    prepare_atlases(options, {'Background': {'Image': image}}, report)
    expected = tmp_path/texture/'Panel/Background'
    assert report['resources'][0]['target'] == str(expected)
    assert {p.name for p in expected.parent.iterdir()} == {'Background.png', 'Background.png.meta'}
    if atlas != texture:
        assert not asset_file(tmp_path/atlas/'Panel/Background', '.png').exists()
    resolved = AtlasResolver(options, report).resolve(image, 0)
    assert Path(resolved['path']) == asset_file(expected, '.png')
    assert resolved['atlas_uuid'] is None and not report['warnings']


def test_plan_respects_old_manifest_location_when_hd_single_image_is_in_atlas(tmp_path):
    client = tmp_path/'client'
    source = client/'ui/Image/Panel/Background.png'
    source.parent.mkdir(parents=True)
    Image.new('RGB', (5, 6)).save(source)
    atlas_root = tmp_path/'assets/UIAtlas'
    staged = atlas_root/'Panel/Background'
    record = single_image.prepare(source, staged, client, tmp_path/'work')
    record['rawPath'] = r'ui\Image\Panel\Background.png'
    options = ConversionOptions(tmp_path/'Test.ini', tmp_path/'assets/Prefab', client,
                                atlas_root, visual_assets={'images': {str(source): record}}).resolve()
    report = {'warnings': []}
    resolved = AtlasResolver(options, report).resolve('ui/Image/Panel/Background.png', 0)
    assert Path(resolved['path']) == asset_file(staged, '.png')
    assert not report['warnings'] and not (tmp_path/'assets/Texture').exists()


def test_low_level_single_image_cannot_escape_texture_root(tmp_path):
    options = ConversionOptions(tmp_path/'Input.ini', tmp_path/'assets/Prefab', tmp_path/'client').resolve()
    with pytest.raises(ValueError, match='escapes its output directory'):
        prepare_atlases(options, {'Image': {'Image': 'ui/Image/../outside.png'}}, {'warnings': []})
    assert not (tmp_path/'assets/outside.png').exists()
