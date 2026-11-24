"""Publish a standalone HD texture through the automatic conversion pipeline."""
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from ini_to_prefab import pipeline
from ini_to_prefab.atlas import asset_file
from ini_to_prefab.creator_atlas import folder_meta, write_meta
from ini_to_prefab.single_image import validate
from ini_to_prefab.toolkit import call_json, read_json


@pytest.fixture
def hd_picture(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    client = tmp_path / 'source/client'
    ini = client / 'ui/Config/Default/Panel.ini'
    ini.parent.mkdir(parents=True)
    ini.write_text(
        '[Panel]\n._WndType=WndFrame\nWidth=24\nHeight=18\n'
        '[Background]\n._WndType=Image\n._Parent=Panel\n'
        'Width=24\nHeight=18\nImage=ui/Image/Screen/Nested/Background.png\nFrame=0\n',
        encoding='ascii',
    )
    schemes = client / 'ui/Scheme/Elem'
    schemes.mkdir(parents=True)
    (schemes / 'Font.ini').write_text('[0]\nFontID=0\n', encoding='ascii')
    (schemes / 'fontlist.ini').write_text('[0]\n', encoding='ascii')
    source = client / 'ui/Image/Screen/Nested/Background.png'
    source.parent.mkdir(parents=True)
    Image.new('RGBA', (24, 18), (12, 90, 180, 255)).save(source)

    project = tmp_path / 'checkout/Tools/CocosCreator/project_hd'
    assets = project / 'assets'
    assets.mkdir(parents=True)
    game_root = tmp_path / 'checkout/JX3Native/ui'
    atlas, texture = game_root / 'UIAtlas', game_root / 'Texture'
    links = []
    for destination in (atlas, texture):
        destination.mkdir(parents=True)
        alias = assets / destination.name
        if os.name == 'nt':
            subprocess.run(['cmd', '/c', 'mklink', '/J', str(alias), str(destination)],
                           capture_output=True, check=True)
        else:
            alias.symlink_to(destination, target_is_directory=True)
        links.append(alias)
        write_meta(asset_file(alias, '.meta'), folder_meta({}))
    index = game_root / 'Lua/Tab/UISpriteNameToFileTab.lua'
    index.parent.mkdir(parents=True)
    index.write_bytes(b'-- existing index')
    prefab = assets / 'Prefab/Panel.prefab'
    native_roots = (assets / 'UIAtlas.meta', assets / 'Texture.meta', index)
    snapshot = {path: path.read_bytes() for path in native_roots}
    try:
        yield SimpleNamespace(ini=ini, source=source, prefab=prefab, assets=assets,
                              atlas=atlas, texture=texture, snapshot=snapshot)
    finally:
        for alias in links:
            alias.rmdir() if os.name == 'nt' else alias.unlink()


def publish(data, atlas_relative=Path()):
    return pipeline.automatic_convert(data.ini, prefab_root=data.prefab.parent,
                                      atlas_output_root=data.atlas / atlas_relative)


def verify_root_assets(data):
    assert {path: path.read_bytes() for path in data.snapshot} == data.snapshot
    assert not asset_file(data.atlas, '.meta').exists()
    assert not asset_file(data.texture, '.meta').exists()
    assert not list(data.atlas.rglob('*'))


def test_image_path_aliases_share_one_resource(hd_picture):
    data = hd_picture
    with data.ini.open('a', encoding='ascii') as ini:
        ini.write('[Button]\n._WndType=WndButton\n._Parent=Panel\nWidth=24\nHeight=18\n'
                  'Image=ui\\Image\\Screen\\Nested\\Background.png\nFrame=0\n')
    result = publish(data)
    assert result.ok, result.report
    assert result.report['resourceCache']['rebuilt'] == 1
    assert len(list(data.texture.rglob('*.png'))) == 1


@pytest.mark.parametrize('atlas_relative', [Path(), Path('Login')])
def test_automatic_hd_image_publishes_to_texture_and_keeps_nested_identity(hd_picture, atlas_relative):
    data = hd_picture
    output_root = data.texture / atlas_relative
    screen_folder = output_root / 'Screen'
    screen_folder.mkdir(parents=True)
    screen_meta = asset_file(screen_folder, '.meta')
    existing = folder_meta({})
    write_meta(screen_meta, existing)
    base = screen_folder / 'Nested/Background'
    folder_metas = [asset_file(folder, '.meta') for folder in base.parents
                    if data.texture in folder.parents]

    result = publish(data, atlas_relative)

    assert result.ok, result.report
    assert result.report['textureOutput'] == result.report['artifacts']['texture'] == str(output_root)
    assert 'gameIndex' not in result.report
    assert data.prefab.is_file()
    assert asset_file(base, '.png').read_bytes() == data.source.read_bytes()
    assert {p.name for p in base.parent.iterdir()} == {'Background.png', 'Background.png.meta'}
    assert read_json(screen_meta)['uuid'] == existing['uuid']
    assert all(read_json(meta)['importer'] == 'folder' for meta in folder_metas)
    frame_uuid = validate(base)['subMetas']['Background']['uuid']
    references = call_json('prefab_tool', 'uuid', data.prefab, '--resolve')['refs']
    frame = next(ref for ref in references if ref['uuid'] == frame_uuid)
    assert 'Texture' in frame['asset'] and 'Background.png' in frame['asset']
    verify_root_assets(data)

    published = [*folder_metas, asset_file(base, '.png'), asset_file(base, '.png.meta')]
    snapshot = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in published}
    repeat = publish(data, atlas_relative)
    assert repeat.ok and repeat.report['resourceCache']['packedReused'] == 1, repeat.report
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in published} == snapshot
    verify_root_assets(data)


def test_automatic_hd_image_rolls_back_texture_with_prefab(hd_picture, monkeypatch):
    data = hd_picture
    base = data.texture / 'Screen/Nested/Background'
    native_validate = pipeline.call_json

    def fail_final_validation(tool, command, *args, **kwargs):
        if tool == 'prefab_tool' and command == 'validate' and Path(args[0]) == data.prefab:
            assert asset_file(base, '.png').is_file()
            assert asset_file(base, '.png.meta').is_file()
            assert asset_file(base.parent, '.meta').is_file()
            raise RuntimeError('injected final Texture failure')
        return native_validate(tool, command, *args, **kwargs)

    monkeypatch.setattr(pipeline, 'call_json', fail_final_validation)
    result = publish(data)

    assert not result.ok and 'injected final Texture failure' in result.report['error'], result.report
    assert not data.prefab.exists()
    assert all(not p.exists() for p in (asset_file(base, '.png'), asset_file(base, '.png.meta'),
                                       asset_file(base.parent, '.meta'), asset_file(base.parent.parent, '.meta')))
    journal = Path(result.report['workDirectory']) / 'publication.json'
    assert read_json(journal)['status'] == 'rolled_back'
    verify_root_assets(data)


def test_automatic_single_image_stays_in_a_selected_legacy_uiatlas2_directory(hd_picture):
    data = hd_picture
    legacy_output = data.assets / 'UIAtlas2/custom'
    result = pipeline.automatic_convert(data.ini, prefab_root=data.prefab.parent,
                                        atlas_output_root=legacy_output)
    assert result.ok, result.report
    assert 'textureOutput' not in result.report and 'gameIndex' not in result.report
    expected = legacy_output / 'Screen/Nested/Background.png'
    assert expected.read_bytes() == data.source.read_bytes()
    assert not list(data.texture.rglob('*'))
    verify_root_assets(data)
