"""Exercise the complete preview/apply workflow and stale source previews."""
import json

import pytest
from PIL import Image

from ini_to_prefab import slice_tool
from ini_to_prefab.single_image import image_meta


@pytest.fixture
def scene(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'local'))
    ini = tmp_path / '旧界面'
    nested = ini / 'nested'
    nested.mkdir(parents=True)
    cocos = tmp_path / 'assets'
    base = cocos / 'Texture/Common/Panel'
    base.parent.mkdir(parents=True)
    png = base.with_suffix('.png')
    Image.new('RGBA', (30, 18), (10, 20, 30, 255)).save(png)
    meta = base.with_suffix('.png.meta')
    meta.write_text(json.dumps(image_meta(base, 30, 18, {})), encoding='utf-8')
    image = 'Image=ui/Image/Common/Panel.tga\n'
    (ini / 'horizontal.ini').write_bytes(('[页签]\n._WndType=Image\nImageType=11\n' + image).encode('gbk'))
    (nested / 'vertical.INI').write_bytes(('[背景]\n._WndType=Image\nImageType=12\n' + image).encode('gbk'))
    return ini, cocos, png, meta


def test_cross_ini_preview_apply_and_rescan(scene):
    ini, cocos, png, meta = scene
    original_png = png.read_bytes()
    original_meta = meta.read_bytes()
    plan = slice_tool.scan(ini, cocos)
    preview = slice_tool.report(plan)
    assert (preview['iniCount'], preview['referenceCount'], preview['appliedFrames']) == (2, 2, 0)
    assert not preview['warnings']
    change, = preview['changes']
    assert change['after'] == [10, 10, 6, 6]
    assert {row['section'] for row in change['sources']} == {'页签', '背景'}
    assert json.loads(json.dumps(preview)) == preview
    assert meta.read_bytes() == original_meta
    assert slice_tool.apply(plan) == 1
    assert slice_tool.report(plan)['appliedFrames'] == 1
    assert slice_tool.apply(plan) == 0
    assert png.read_bytes() == original_png
    assert json.loads(meta.read_bytes())['subMetas']['Panel']['uuid'] == json.loads(original_meta)['subMetas']['Panel']['uuid']
    again = slice_tool.report(slice_tool.scan(ini, cocos))
    assert again['changes'] == [] and again['unchanged'] == 1
    match, = again['matching']
    assert match['sources'] == change['sources']


@pytest.mark.parametrize('action', ['edit', 'add', 'remove'])
def test_changed_ini_invalidates_preview(scene, action):
    ini, cocos, _, meta = scene
    original = meta.read_bytes()
    plan = slice_tool.scan(ini, cocos)
    existing = ini / 'horizontal.ini'
    if action == 'edit':
        existing.write_bytes(existing.read_bytes().replace(b'ImageType=11', b'ImageType=0'))
    elif action == 'add':
        (ini / 'new.ini').write_bytes(b'[Other]\n._WndType=Image\n')
    else:
        existing.unlink()
    with pytest.raises(ValueError, match='重新扫描'):
        slice_tool.apply(plan)
    assert meta.read_bytes() == original
