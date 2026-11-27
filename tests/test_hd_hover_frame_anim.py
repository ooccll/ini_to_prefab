"""Exercise INI hover groups through Prefab serialization and the DX exporter."""

import json
from pathlib import Path
import plistlib
import shutil
import subprocess

from PIL import Image
import pytest

from ini_to_prefab import pipeline
from ini_to_prefab.atlas import asset_file
from ini_to_prefab.core import AtlasResolver, ConversionOptions, PrefabBuilder, _write_atlas_meta
from ini_to_prefab.toolkit import read_json, tool, write_json
from test_dx_integration import CLIENT, DX, native_nodes
from test_official_resources import OFFICIAL, installed


SRC = 'ui/Image/UITga/LoginCommon3.UITex'
ATLAS_NAMES = {9: 'button_glow_002.png', 4: 'button_normal_0.png', 7: 'button_glow_001.png'}
ALL_CAPS = {'buttonHoverFrameAnim': True, 'toggleHoverFrameAnim': True, 'toggleImages': True}


def controls(image, hover_group='1', checked_hover_group='1'):
    common = {'._Parent': 'Panel', 'Width': '20', 'Height': '16', 'Image': image}
    return {
        'Panel': {'._WndType': 'WndFrame', 'Width': '80', 'Height': '60'},
        'Button': {**common, '._WndType': 'WndButton', 'NormalGroup': '4',
                   'MouseOverGroup': hover_group, 'MouseDownGroup': '4', 'DisableGroup': '4'},
        'Toggle': {**common, '._WndType': 'WndCheckBox', 'Left': '30',
                   'UnCheckAndEnable': '4', 'CheckAndEnable': '4', 'Checking': '4', 'UnChecking': '4',
                   'UnCheckAndDisable': '4', 'CheckAndDisable': '4',
                   'UnCheckedAndDisableWhenMouseOver': '4', 'CheckedAndDisableWhenMouseOver': '4',
                   'UnCheckedAndEnableWhenMouseOver': hover_group,
                   'CheckedAndEnableWhenMouseOver': checked_hover_group},
    }


def build(tmp_path, *, frames=(7, 9), intervals=(50, 50), names=ATLAS_NAMES, caps=ALL_CAPS,
          checked_hover_group='1', hover_group='1', animated_pressed=False):
    base = tmp_path / 'assets/UIAtlas/Test'
    base.parent.mkdir(parents=True)
    packed = {
        'metadata': {'size': '{4,4}', 'textureFileName': 'Test.png', 'realTextureFileName': 'Test.png'},
        'frames': {name: {'frame': '{{0,0},{4,4}}', 'offset': '{0,0}', 'sourceSize': '{4,4}', 'rotated': False}
                   for name in names.values()},
    }
    Image.new('RGBA', (4, 4), 'white').save(asset_file(base, '.png'))
    asset_file(base, '.plist').write_bytes(plistlib.dumps(packed, sort_keys=False))
    _write_atlas_meta(base, packed, 'fixture')
    write_json(asset_file(base, '.json'), [{'name': name, 'frame': i} for i, name in names.items()])
    group = [{'frame_index': index, 'interval_ms': interval} for index, interval in zip(frames, intervals)]
    image = 'ui/Image/Test.UITex'
    assets = {'hdCapabilities': caps, 'images': {'test': {
        'rawPath': image, 'target': str(base), 'availableFrames': list(names), 'emptyFrames': [],
        'groups': {'0': group, '1': group, '2': [dict(frame) for frame in group],
                   '4': [{'frame_index': 4, 'interval_ms': 50}]},
    }}}
    report = {'warnings': [], 'errors': []}
    options = ConversionOptions(tmp_path / 'Panel.ini', tmp_path / 'assets/Prefab', tmp_path,
                                atlas_root=base.parent, visual_assets=assets).resolve()
    sections = controls(image, hover_group, checked_hover_group)
    for cfg in sections.values():
        for key in [key for key, value in cfg.items() if value is None]:
            del cfg[key]
    if animated_pressed:
        sections['Button']['MouseDownGroup'] = sections['Toggle']['Checking'] = '1'
    builder = PrefabBuilder('Panel', sections, report, AtlasResolver(options, report),
                            visual_facts={'nodes': {}}, visual_assets=assets)
    objects = builder.build()
    components = {o['__type__']: o for o in objects if o['__type__'] in {'cc.Button', 'cc.Toggle'}}
    return builder, components, read_json(asset_file(base, '.plist.meta'))


@pytest.mark.parametrize('checked_hover_group', ['1', '2'])
def test_button_and_toggle_bind_the_full_ordered_dx_group(tmp_path, checked_hover_group):
    builder, components, meta = build(tmp_path, checked_hover_group=checked_hover_group)
    first = {'__uuid__': meta['subMetas']['button_glow_001.png']['uuid']}
    for node, kind in [('Button', 'cc.Button'), ('Toggle', 'cc.Toggle')]:
        control = components[kind]
        assert control['hoverFrameAnimEnabled'] is True
        assert control['hoverFrameAnimAtlas'] == {'__uuid__': meta['uuid']}
        assert control['hoverFrameAnimGroup'] == 'button_glow'
        assert control['hoverFrameAnimPlayCount'] == -1
        assert control['hoverFrameAnimSpeed'] == pytest.approx(2 / 3)
        assert control['_N$hoverSprite'] == first
        binding = builder.visual_bindings[node]['hoverFrameAnim']
        assert binding['mapped'] and binding['group'] == 'button_glow'
    assert components['cc.Toggle']['_N$checkedHoverSprite'] == first
    assert not any(w['code'] in {'hd_hover_frame_anim_static', 'hd_toggle_image_animation_partial',
                                 'button_state_animation_required'} for w in builder.report['warnings'])


@pytest.mark.parametrize('overrides', [
    {'frames': (9, 7)},
    {'intervals': (50, 70)},
    {'frames': (7, 12)},
    {'names': {**ATLAS_NAMES, 10: 'button_glow_003.png'}},
    {'names': {**ATLAS_NAMES, 10: 'button_glow_01.png'}},
], ids=['different-order', 'variable-timing', 'unavailable-frame', 'extra-atlas-frame', 'duplicate-suffix'])
def test_unrepresentable_hover_sequence_retains_its_first_frame(tmp_path, overrides):
    builder, components, meta = build(tmp_path, **overrides)
    first_index = overrides.get('frames', (7,))[0]
    first = {'__uuid__': meta['subMetas'][ATLAS_NAMES[first_index]]['uuid']}
    for node, kind in [('Button', 'cc.Button'), ('Toggle', 'cc.Toggle')]:
        assert not components[kind].get('hoverFrameAnimEnabled')
        assert components[kind]['_N$hoverSprite'] == first
        assert builder.visual_bindings[node]['hoverFrameAnim']['mapped'] is False
        assert any(w['node'] == node and w['code'] == 'hd_hover_frame_anim_static'
                   for w in builder.report['warnings'])


def test_toggle_with_different_checked_hover_keeps_the_eight_static_states(tmp_path):
    builder, components, meta = build(tmp_path, checked_hover_group='4')
    button, toggle = components['cc.Button'], components['cc.Toggle']
    assert button['hoverFrameAnimEnabled'] and not toggle.get('hoverFrameAnimEnabled')
    assert toggle['_N$enableCheckedSprites']
    assert toggle['_N$hoverSprite'] == {'__uuid__': meta['subMetas']['button_glow_001.png']['uuid']}
    assert toggle['_N$checkedHoverSprite'] == {'__uuid__': meta['subMetas']['button_normal_0.png']['uuid']}
    assert builder.visual_bindings['Toggle']['hoverFrameAnim']['mapped'] is False
    assert any(w['node'] == 'Toggle' and w['code'] == 'hd_hover_frame_anim_static'
               for w in builder.report['warnings'])


def test_target_without_hover_animation_keeps_static_sprites(tmp_path):
    _, components, _ = build(tmp_path, caps={'toggleImages': True})
    for component in components.values():
        assert not component.get('hoverFrameAnimEnabled')
        assert component['_N$hoverSprite'] is not None


@pytest.mark.parametrize('source_group', [None, ''], ids=['omitted', 'empty'])
def test_legacy_hover_groups_default_to_group_zero(tmp_path, source_group):
    builder, components, _ = build(tmp_path, hover_group=source_group, checked_hover_group=source_group)
    for node, kind in [('Button', 'cc.Button'), ('Toggle', 'cc.Toggle')]:
        assert components[kind]['hoverFrameAnimGroup'] == 'button_glow'
        binding = builder.visual_bindings[node]['hoverFrameAnim']
        assert all(state['group'] == 0 for state in binding['sourceStates'].values())


def test_other_animated_states_keep_their_warnings(tmp_path):
    builder, components, _ = build(tmp_path, animated_pressed=True)
    assert all(control['hoverFrameAnimEnabled'] for control in components.values())
    warnings = builder.report['warnings']
    assert [w['state'] for w in warnings if w['code'] == 'button_state_animation_required'] == ['pressed']
    assert [w['keys'] for w in warnings if w['code'] == 'hd_toggle_image_animation_partial'] == [['Checking']]


@pytest.mark.skipif(
    not (DX / 'packages/creator-luacpp-support/bin/flatc.exe').is_file()
    or not (DX / 'packages/creator-luacpp-support/core/parser/HoverFrameAnim.js').is_file()
    or not (CLIENT / SRC).is_file()
    or not (OFFICIAL / 'UITexToAtlas.py').is_file()
    or not shutil.which('node'),
    reason='requires the installed DX exporter and the original LoginCommon3 atlas',
)
def test_automatic_package_exports_legacy_hover_frames_to_dx(tmp_path, installed, monkeypatch):
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    source = CLIENT / SRC
    inputs = [source.with_suffix(suffix).relative_to(CLIENT) for suffix in ('.UITex', '.Tga', '.txt')]
    inputs.extend(Path('ui/Scheme/Elem') / name for name in ('Font.ini', 'fontlist.ini', 'Color.txt'))
    for relative in inputs:
        target = installed / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CLIENT / relative, target)
    ini = installed / 'ui/Config/Default/Panel.ini'
    ini.parent.mkdir(parents=True)
    sections = controls(SRC)
    # LoginCommon3 group 1 is the fifteen-frame exit sequence shown in DX.
    for key in ('MouseDownGroup', 'DisableGroup'):
        sections['Button'][key] = '5'
    batch = '\n'.join(f'set {node} {key} {value}' for node, cfg in sections.items() for key, value in cfg.items())
    subprocess.run([tool('ini_tool'), 'batch', ini, '-', '--input-encoding', 'utf8'],
                   input=batch.encode('utf8'), capture_output=True, check=True)
    package = tmp_path / 'package'
    result = pipeline.automatic_convert(ini, client_root=installed, out_root=package)
    assert result.ok, result.report.get('error')
    graph = subprocess.run(['node', Path(__file__).with_name('verify_hd_export.js'), result.prefab_path,
                            DX, package / 'project/assets'], capture_output=True, encoding='utf8', timeout=60)
    assert graph.returncode == 0, graph.stderr
    exported = {n['object']['node']['name']: n for n in native_nodes(json.loads(graph.stdout)['root'])
                if n['object_type'] in {'Button', 'Toggle'}}
    for node in ('Button', 'Toggle'):
        binding = result.report['visualBindings'][node]['hoverFrameAnim']
        assert binding['mapped'] is True
        animation = exported[node]['object']['hoverFrameAnim']
        assert animation['frames'] == [f'UITga_LoginCommon3_exit_{i:04d}.png' for i in range(1, 16)]
        assert animation['playCount'] == -1
        assert animation['speed'] == pytest.approx(1000 / (30 * 33))
