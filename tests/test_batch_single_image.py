import shutil

from PIL import Image
import pytest

from ini_to_prefab.atlas import asset_file
from ini_to_prefab.batch_single_image import build_image
from ini_to_prefab.creator_atlas import write_meta
from ini_to_prefab.single_image import validate


def test_tga_pre_size_and_stable_texture_metadata(tmp_path):
    source = tmp_path / '源' / 'Logo.v2.Tga'
    source.parent.mkdir()
    image = Image.new('RGBA', (4, 4))
    image.putdata([(index * 11, 128, index * 13, index * 17) for index in range(16)])
    image.save(source)
    cfg = source.with_suffix('.cfg')
    cfg.write_text('[PreSize]\nWidth=3\nHeight=2\n', encoding='utf-8-sig')
    dest = tmp_path / 'Texture/Logo.v2'
    candidate = build_image(source, tmp_path / 'work', dest)
    assert not dest.parent.exists()
    png = asset_file(candidate, '.png')
    with Image.open(png) as actual:
        assert actual.tobytes() == image.resize((3, 2), Image.Resampling.LANCZOS).tobytes()
    assert {file.name for file in candidate.parent.iterdir()} == {'Logo.v2.png', 'Logo.v2.png.meta'}

    dest.parent.mkdir()
    shutil.copyfile(png, asset_file(dest, '.png'))
    previous = validate(candidate)
    previous['filterMode'] = 'nearest'
    frame = previous['subMetas']['Logo.v2']
    frame['borderLeft'] = 1
    previous['subMetas'] = {'logo.v2': frame}
    write_meta(asset_file(dest, '.png.meta'), previous)
    original_files = {p: p.read_bytes() for p in dest.parent.iterdir()}
    cfg.unlink()
    refreshed = validate(build_image(source, tmp_path / 'work', dest))
    new_frame = refreshed['subMetas']['Logo.v2']
    assert (refreshed['width'], refreshed['height']) == image.size
    assert new_frame['uuid'] == frame['uuid']
    assert new_frame['rawTextureUuid'] == refreshed['uuid'] == previous['uuid']
    assert (refreshed['filterMode'], new_frame['borderLeft']) == ('nearest', 1)
    assert {p: p.read_bytes() for p in dest.parent.iterdir()} == original_files


@pytest.mark.parametrize('extension', ['.png', '.jpg', '.JPEG', '.bmp'])
def test_direct_formats_match_decoded_image(tmp_path, extension):
    source = tmp_path / ('独立图片' + extension)
    Image.new('RGB', (5, 6), (177, 22, 66)).save(source)
    candidate = build_image(source, tmp_path / 'work', tmp_path / 'Texture' / source.stem)
    png = asset_file(candidate, '.png')
    if extension == '.png':
        assert png.read_bytes() == source.read_bytes()
    with Image.open(source) as original, Image.open(png) as output:
        assert output.convert('RGBA').tobytes() == original.convert('RGBA').tobytes()
    assert validate(candidate)['type'] == 'sprite'


def test_invalid_cfg_fallback_and_unusable_size(tmp_path):
    source = tmp_path / 'Icon.tga'
    Image.new('RGBA', (4, 5)).save(source)
    cfg = source.with_suffix('.cfg')
    cfg.write_text('[PreSize]\nWidth=oops\nHeight=4\n', encoding='utf-8')
    warnings = []
    dest = tmp_path / 'Texture/Icon'
    result = validate(build_image(source, tmp_path / 'work', dest, warn=warnings.append))
    assert (result['width'], result['height']) == (4, 5) and len(warnings) == 1
    assert str(cfg) in warnings[0]
    cfg.write_text('[PreSize]\nWidth=0\nHeight=4\n', encoding='utf-8')
    with pytest.raises(ValueError, match='PreSize 尺寸必须为正数'):
        build_image(source, tmp_path / 'work', dest)
    assert not dest.parent.exists()
