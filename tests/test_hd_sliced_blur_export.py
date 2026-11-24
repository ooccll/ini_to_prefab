"""Check sliced background blur through resource conversion and the installed HD exporter."""

import json
from pathlib import Path
import shutil
import subprocess

import pytest

from ini_to_prefab import pipeline
from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT
from ini_to_prefab.toolkit import call_json, read_json
from test_official_resources import installed, make_uitex


PROJECT = DEFAULT_ASSETS_ROOT.parent
EXPORTER = PROJECT / 'packages/creator-luacpp-support'

SLICES = (
    (17, 'NineSlice', (12, 8), (4, 4, 2, 2)),
    (18, 'HorizontalSlice', (9, 5), (3, 3, 0, 0)),
    (19, 'VerticalSlice', (7, 6), (0, 0, 2, 2)),
)


@pytest.mark.skipif(not (EXPORTER / 'bin/flatc.exe').is_file() or not shutil.which('node'),
                    reason='requires the installed HD Creator exporter and Node.js')
def test_sliced_blur_uitex_keeps_texture_and_borders_through_hd_export(installed, tmp_path, monkeypatch):
    client = installed
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    make_uitex(client, 'Panel/Glass', tuple(size for _, _, size, _ in SLICES))
    ini = client / 'Config/Default/SlicedGlass.ini'
    ini.parent.mkdir(parents=True)
    sections = ['[SlicedGlass]\n._WndType=WndFrame\nWidth=200\nHeight=100\n'
                '[Content]\n._WndType=Handle\n._Parent=SlicedGlass\nWidth=200\nHeight=100\n']
    for frame, (mode, name, _, _) in enumerate(SLICES):
        sections.append(f'[{name}]\n._WndType=Image\n._Parent=Content\nPosType=0\n'
                        f'Left={frame * 65}\nTop=10\nWidth=60\nHeight=70\n'
                        f'Image=ui/Image/Panel/Glass.UITex\nFrame={frame}\nImageType={mode}\n')
    ini.write_text(''.join(sections), encoding='ascii')
    schemes = client / 'ui/Scheme/Elem'
    schemes.mkdir(parents=True)
    for name in ('Font.ini', 'fontlist.ini'):
        (schemes / name).write_text('[0]\n', encoding='ascii')

    package = tmp_path / 'package'
    result = pipeline.automatic_convert(ini, out_root=package, client_root=client,
                                        imported_font_root=DEFAULT_ASSETS_ROOT / 'Fonts', canvas=(200, 100))
    assert result.ok, result.report
    image_names = {entry[1] for entry in SLICES}
    assert not [warning for warning in result.report['warnings'] if warning.get('node') in image_names]
    assert call_json('prefab_tool', 'validate', result.prefab_path, '--force')['errors'] == 0
    assets = package / 'project/assets'
    atlas = assets / 'UIAtlas/Panel/Glass'
    assert atlas.with_suffix('.png').is_file()
    frames = {row['frame']: row for row in read_json(atlas.with_suffix('.json')) if 'frame' in row}
    assert set(frames) == {0, 1, 2}

    script = Path(__file__).with_name('verify_hd_export.js')
    process = subprocess.run(['node', str(script), str(result.prefab_path), str(PROJECT), str(assets)],
                             capture_output=True, encoding='utf-8', timeout=60)
    assert process.returncode == 0, process.stderr
    decoded = json.loads(process.stdout)
    assert [path.replace('\\', '/') for path in decoded['spriteAtlas']] == ['UIAtlas/Panel/Glass.json']

    def sprite_nodes(node):
        if node['object_type'] == 'Sprite':
            yield node['object']['node']['name'], node['object']
        for child in node.get('children', []):
            yield from sprite_nodes(child)

    sprites = dict(sprite_nodes(decoded['root']))
    assert set(sprites) == image_names
    for frame, (_, name, (width, height), (left, right, top, bottom)) in enumerate(SLICES):
        sprite = sprites[name]
        assert sprite['bBackgroundBlur'] is True
        assert sprite['spriteType'] == 'Sliced'
        assert sprite['spriteFrameName'] == frames[frame]['name']
        assert sprite['node']['contentSize'] == {'w': 60, 'h': 70}
        meta = sprite['meta']
        assert (meta['rawWidth'], meta['rawHeight']) == (width, height)
        borders = tuple(meta.get('border' + edge, 0) for edge in ('Left', 'Right', 'Top', 'Bottom'))
        assert borders == (left, right, top, bottom)
        assert frames[frame]['centerRect'] == {
            'x': left, 'y': top, 'w': width - left - right, 'h': height - top - bottom,
        }
