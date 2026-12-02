"""Opt-in official converters + real Creator import/restart and WebGL oracle.

All generated assets, source copies and editor state live under temp/. No game
assets or installed converter sources are modified. Run from the project root:
    python tests/verify_official_resources.py
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from PIL import Image
from ini_to_prefab import official_resources as official, toolkit, visual
from ini_to_prefab.animations import clip_dependencies, find_existing_clips
from ini_to_prefab.asset_identity import include_embedded_textures
from ini_to_prefab.atlas import asset_file
from ini_to_prefab.core import AtlasResolver, ConversionOptions, PrefabBuilder
from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT, DEFAULT_FONT_ROOT
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import read_json, write_json, sha256
from test_official_resources import OFFICIAL, make_tga, make_uitex, write_authored_animation
from verify_atlas_parity import CREATOR, REFERENCE, RENDER_MAIN, RENDER_SCENE


EXPORT_SCENE = r"""
async function verifyExport(request) {
  const path = require('path');
  const parse = require(path.join(request.exporter, 'parser/ConvertFireToJson.js'));
  const loader = path.join(request.exporter, 'ExportAssets.js');
  const uuidmap = await new Promise((resolve, reject) => {
    if (fs.existsSync(loader)) {
      require(loader)(Editor.remote.assetdb, false, (error, assets) => error ? reject(error) : resolve(assets));
    } else {
      require(path.join(request.exporter, 'Utils.js')).getAssetsInfo(resolve);
    }
  });
  const errors = [], originalError = Editor.error;
  Editor.error = (...args) => { errors.push(args.map(String).join(' ')); originalError(...args); };
  try {
    parse([request.source], 'creator', request.output, uuidmap, false);
  } catch (error) {
    errors.push(String(error.stack || error));
    return {errors};
  } finally {
    Editor.error = originalError;
  }
  const output = path.join(request.output, 'Prefab/Official.prefab.json');
  const data = JSON.parse(fs.readFileSync(output, 'utf8'));
  const nodes = {};
  function visit(node) {
    const properties = node.object.node || node.object;
    nodes[properties.name] = node.object;
    (node.children || []).forEach(visit);
  }
  visit(data.root);
  const texture = nodes.Plain.spriteFrameName;
  const font = nodes.HoverText__text;
  const assets = path.join(Editor.remote.Project.path, 'assets');
  return {
    output, errors, texture, frame: nodes.Atlas.spriteFrameName,
    singleItem: nodes.SingleItem.spriteFrameName, atlasItem: nodes.AtlasItem.spriteFrameName,
    font: {name: font.fontName, type: font.fontType, text: font.labelText},
    spriteFrames: data.spriteFrames || [],
    spriteAtlas: data.spriteAtlas || [],
    hasStandaloneFrame: (data.spriteFrames || []).some(frame => frame.texturePath === texture),
    missingAtlasJson: (data.spriteAtlas || []).filter(file => !fs.existsSync(path.join(assets, file))),
  };
}
"""


def configure_hd_project(project, hd_project):
    settings = read_json(project / 'project.json')
    settings['ui_solution'] = 'hd'
    write_json(project / 'project.json', settings)
    shutil.copy2(hd_project / 'settings/project.json', project / 'settings/project.json')
    write_json(project / 'local/settings.json', {'use-global-engine-setting': False, 'use-default-js-engine': False,
               'js-engine-path': str(hd_project.parent / 'engine'), 'use-default-cpp-engine': True})
    # The HD engine imports Project.js through this package URL on startup. Register
    # the real module without launching the production plugin's resource link installer.
    name = 'creator-luacpp-support'
    package = project / 'packages' / name
    write_json(package / 'package.json', {'name': name, 'version': '1.0.0', 'main': 'main.js'})
    (package / 'main.js').write_text('module.exports = {};', encoding='utf-8')
    (package / 'core').mkdir()
    shutil.copy2(hd_project / 'packages' / name / 'core/Project.js', package / 'core/Project.js')


def main():
    out = ROOT / 'temp/official-resources' / uuid.uuid4().hex[:12]
    out.mkdir(parents=True)
    spec = importlib.util.spec_from_file_location('creator_oracle', REFERENCE / 'tests/cocos_meta_parity.py')
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    project = out / 'creator'
    oracle.create_project(project)
    hd_project = DEFAULT_ASSETS_ROOT.parent
    configure_hd_project(project, hd_project)
    client = out / 'client'
    (client / 'ui/Image/Panel').mkdir(parents=True)
    source = make_tga(client)
    source.with_suffix('.cfg').write_text('[PreSize]\nWidth=9\nHeight=6', encoding='utf-8')
    synthetic_atlas = make_uitex(client)
    synthetic_atlas.with_suffix('.txt').write_text(
        'Farme\tLeft\tTop\tWidth\tHigh\tFile\n0\t0\t0\t4\t4\t背景条.tga\n'
        '2\t0\t0\t6\t3\t按钮_99.tga\n', encoding='gbk')
    # Copy representative production sources, preserving the source-relative path.
    game = Path('G:/HD/sword3-products/client')
    production = [game / 'ui/Image/EYaSha/EYSLogo.tga', game / 'ui/Image/EYaSha/EYSLogo.cfg',
                  game / 'ui/Image/UItimate/UICommon/RevivePanel.UITex',
                  game / 'ui/Image/UItimate/UICommon/RevivePanel.Tga',
                  *[game / ('ui/Image/UItimate/UICommon/Button_Paper' + suffix) for suffix in ('.UITex', '.Tga', '.txt')],
                  *[game / f'ui/Image/item_pic/{name}{suffix}' for name in ('100668', '234820')
                    for suffix in ('.UITex', '.Tga', '.txt')]]
    protected = {p: sha256(p) for p in production}
    protected.update({p: sha256(p) for p in [*OFFICIAL.glob('*.py'), *(OFFICIAL / 'lib').glob('*.py')]})
    protected.update({p: sha256(p) for p in DEFAULT_FONT_ROOT.glob('*') if p.is_file()})
    for p in production:
        target = client / p.relative_to(game)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
    official.script_path = lambda _, name: OFFICIAL / (name + '.py')
    toolkit.read_ini = lambda _: {}  # This oracle isolates resources; it reads no source INI.
    sections = {
        'Root': {'._WndType': 'WndFrame', 'Width': '200', 'Height': '100'},
        'Plain': {'._WndType': 'Image', 'Image': 'ui/Image/Panel/Background.tga', 'ImageType': '0', 'Width': '9', 'Height': '6'},
        'Nine': {'._WndType': 'Image', 'Image': 'ui/Image/Panel/Background.tga', 'ImageType': '10', 'Width': '18', 'Height': '12'},
        'Button': {'._WndType': 'WndButton', 'Image': 'ui/Image/Panel/Background.tga', 'ImageType': '11', 'Width': '18', 'Height': '6'},
        'Atlas': {'._WndType': 'Image', 'Image': 'ui/Image/Panel/Frames.UITex', 'Frame': '2', 'ImageType': '10', 'Width': '18', 'Height': '12'},
        'Animated': {'._WndType': 'Animate', 'Image': 'ui/Image/Panel/Frames.UITex', 'Group': '0', 'ImageType': '11', 'Width': '12', 'Height': '8'},
        'ProductionSingle': {'._WndType': 'Image', 'Image': 'ui/Image/EYaSha/EYSLogo.tga', 'Width': '349', 'Height': '162'},
        'ProductionAtlas': {'._WndType': 'Image', 'Image': 'ui/Image/UItimate/UICommon/RevivePanel.UITex', 'Frame': '0'},
        'NamedProductionAtlas': {'._WndType': 'Image', 'Image': 'ui/Image/UItimate/UICommon/Button_Paper.UITex', 'Frame': '58', 'ImageType': '11'},
        'SingleItem': {'._WndType': 'Image', 'Image': 'ui/Image/item_pic/100668.UITex', 'Frame': '0'},
        'AtlasItem': {'._WndType': 'Image', 'Image': 'ui/Image/item_pic/234820.UITex', 'Frame': '0'},
        'MouseHandle': {'._WndType': 'Handle', 'EventID': '273', 'Width': '207', 'Height': '29'},
        'HoverText': {'._WndType': 'Text', 'EventID': '256', '$Text': 'Hover label', 'OrgText': '1', 'Width': '100', 'Height': '24'},
    }
    for name, cfg in sections.items():
        if name != 'Root': cfg['._Parent'] = 'Root'
    facts = {'nodes': {}}
    manifest = visual.prepare_visual_assets([{'sections': sections, 'visual': facts}], client,
        out / 'old', project / 'assets', work_root=out / 'work',
        imported_font_root=DEFAULT_FONT_ROOT)
    assert not manifest['unknowns'], manifest['unknowns']
    write_json(out / 'visual-assets.json', manifest)
    from ini_to_prefab.frame_mapping import read_frame_mapping
    for record in manifest['images'].values():
        if record['directImage']: continue
        import plistlib
        base = Path(record['target'])
        packed = plistlib.loads(asset_file(base, '.plist').read_bytes())
        mapping = read_frame_mapping(base, packed['frames'])
        assert len(mapping) == len(packed['frames'])
    atlas_root = Path(manifest['atlasAssetRoot'])
    assert (project / 'assets/Texture/item_pic/100668.png').is_file()
    assert (atlas_root / 'item_pic/234820.plist').is_file()
    assert not (project / 'assets/Resource').exists()
    named_entries = read_json(atlas_root / 'Panel/Frames.json')
    assert {e['frame']: e['name'] for e in named_entries if e['name'] != 'animates'} == {
        0: 'Panel_Frames_beijingtiao.png', 2: 'Panel_Frames_anniu_99.png'}
    # PNG bytes from the integrated path must equal a direct invocation.
    for relative in ('Panel/Background.tga', 'EYaSha/EYSLogo.tga'):
        subprocess.run([sys.executable, '-B', str(OFFICIAL / 'TGAToPNG.py'), '-i', str(client / 'ui/Image' / relative),
            '--src-root', str(client / 'ui/Image'), '--dst-root', str(out / 'reference'), '--overwrite'],
            check=True, capture_output=True)
        png = Path(relative).with_suffix('.png')
        target = Path(manifest['images'][visual.path_key(client / 'ui/Image' / relative)]['target'])
        assert asset_file(target, '.png') == project / 'assets/Texture' / png
        assert (out / 'reference' / png).read_bytes() == asset_file(target, '.png').read_bytes()
    options = ConversionOptions(source, project / 'assets/Prefab', client,
        Path(manifest['atlasAssetRoot']), visual_assets=manifest)
    report = {'warnings': [], 'errors': []}
    resolver = AtlasResolver(options, report)
    prefab = project / 'assets/Prefab/Official.prefab'
    frame_ids = [resolver.resolve(sections['Animated']['Image'], i, image_type=11)['uuid'] for i in (0, 2, 0)]
    clip, clip_uuid = write_authored_animation(prefab, 'Animated', frame_ids)
    clip_before = sha256(clip)
    manifest['existingAnimationClips'], warnings = find_existing_clips(prefab, sections)
    assert not warnings
    b = PrefabBuilder('Root', sections, report, resolver, visual_assets=manifest, visual_facts=facts)
    objects = b.build()
    graph = symbolic_plan(objects, 'official-resource-oracle')
    prefab.parent.mkdir(parents=True)
    # Run the same graph writer as production, including embedded native assets.
    toolkit.call_json('prefab_tool', 'create', prefab, '--plan', '-', '--force', '--allow-unknown', request=graph)
    assert not toolkit.call_json('prefab_tool', 'validate', prefab).get('errors')
    refs = include_embedded_textures(prefab, toolkit.call_json('prefab_tool', 'uuid', prefab, '--resolve'))
    assert not [r for r in refs['refs'] if r.get('literal') and r.get('asset') == '(未找到)']
    assert clip_dependencies(prefab, refs['refs'])['ok']
    assert any(r['uuid'] == clip_uuid for r in refs['refs'])
    assert sha256(clip) == clip_before
    assert not any('__slice' in ref.get('asset', '') for ref in refs['refs'])
    for record in manifest['images'].values():
        if not record['directImage']:
            for suffix in ('.json', '.plist', '.plist.meta'):
                assert '__slice' not in asset_file(Path(record['target']), suffix).read_text(encoding='utf-8')
    write_json(out / 'references.json', refs)
    # Compare our standalone META to a fresh native import, normalized for identity/name.
    generated = Path(manifest['images'][visual.path_key(source)]['target'])
    native = project / 'assets/Native.png'
    shutil.copy2(asset_file(generated, '.png'), native)
    before = {p: p.read_bytes() for root in (atlas_root, project / 'assets/Texture') for p in root.rglob('*.meta')}
    write_json(project / 'oracle-actions.json', [])
    oracle.run_creator(project, 'official-import')
    changed = [str(p) for p, data in before.items() if p.read_bytes() != data]
    assert not changed, {'creatorRewroteMeta': changed}
    native_meta = read_json(Path(str(native) + '.meta'))
    ours = read_json(asset_file(generated, '.png.meta'))
    native_meta['uuid'] = ours['uuid']
    sub = native_meta['subMetas'].pop('Native')
    sub.update(uuid=ours['subMetas']['Background']['uuid'], rawTextureUuid=ours['uuid'])
    for key in ('borderLeft', 'borderRight', 'borderTop', 'borderBottom'):
        sub[key] = ours['subMetas']['Background'][key]
    native_meta['subMetas']['Background'] = sub
    assert native_meta == ours, {'native': native_meta, 'generated': ours}
    oracle.run_creator(project, 'official-restart')
    assert all(p.read_bytes() == data for p, data in before.items())
    # Reuse the existing WebGL harness, loading the frame through the actual Prefab.
    loader = r"""const prefab = await loadAsset(request.prefab);
  const instance = cc.instantiate(prefab);
  scene.addChild(instance);
  for (const name of ['MouseHandle', 'HoverText']) {
    const node = instance.getChildByName(name), button = node.getComponent(cc.Button);
    if (!button || button.transition !== cc.Button.Transition.NONE) throw Error('Missing event button: ' + name);
    let clicks = 0, downs = 0;
    node.on('click', () => ++clicks);
    node.on('touchstart', () => ++downs);
    button._registerNodeEvent();
    node.emit('touchstart', {stopPropagation() {}});
    node.emit('touchend', {stopPropagation() {}});
    button._unregisterNodeEvent();
    if (clicks !== 1 || downs !== 1) throw Error('Native button press/click failed: ' + name);
  }
  const text = instance.getChildByName('HoverText').getChildByName('HoverText__text');
  if (!text || text.getComponent(cc.Label).string !== 'Hover label') throw Error('Interactive label lost');
  const selected = instance.getChildByName(request.node);
  const button = selected.getComponent(cc.Button);
  const actualSprite = (button ? button.target : selected).getComponent(cc.Sprite);
  let frame = actualSprite.spriteFrame;
  if (!['Atlas', 'Animated'].includes(request.node) && actualSprite.spriteAtlas) throw Error('Standalone image has an atlas');
  if (frame.name.includes('__slice')) throw Error('Converter renamed an official frame');
  if (request.node === 'Animated') {
    const animation = selected.getComponent(cc.Animation);
    const frames = animation.defaultClip.curveData.comps['cc.Sprite'].spriteFrame;
    for (const key of frames) {
      if (!(key.value instanceof cc.SpriteFrame) || key.value.name.includes('__slice') || !key.value._uuid)
        throw Error('Animated SpriteFrame did not retain its resource identity');
    }
    frame = frames[0].value;
  }
  if (button && (!(button.normalSprite instanceof cc.SpriteFrame) || button.normalSprite.insetLeft !== 3))
    throw Error('Button native SpriteFrame binding failed');
  if (request.reference) {
    frame = new cc.SpriteFrame(frame.getTexture(), frame.getRect(), false, frame.getOffset(), frame.getOriginalSize());
    [frame.insetLeft, frame.insetRight, frame.insetTop, frame.insetBottom] = request.insets;
  }
  instance.active = false;"""
    scene = RENDER_SCENE.replace('const frame = await loadAsset(request.uuid);', loader)
    scene = scene.replace('.some(value => value !== 3)', '.some((value, i) => value !== request.insets[i])')
    scene = scene.replace('results.push(await render(request))',
                          'results.push(await (request.exporter ? verifyExport(request) : render(request)))')
    package = project / 'packages/meta-parity'
    config = read_json(package / 'package.json'); config['scene-script'] = 'scene-script.js'
    write_json(package / 'package.json', config)
    (package / 'main.js').write_text(RENDER_MAIN, encoding='utf-8')
    (package / 'scene-script.js').write_text(scene + EXPORT_SCENE, encoding='utf-8')
    requests = []
    prefab_uuid = read_json(Path(str(prefab) + '.meta'))['uuid']
    for name, size, insets in [('Plain', (9, 6), [0, 0, 0, 0]), ('Nine', (18, 12), [3, 3, 2, 2]),
                              ('Button', (18, 6), [3, 3, 2, 2]), ('Atlas', (18, 12), [2, 2, 1, 1]),
                              ('Animated', (12, 8), [1, 1, 0, 0])]:
        for reference in (False, True):
            requests.append({'prefab': prefab_uuid, 'node': name, 'reference': reference,
                'mode': 'copy' if name == 'Plain' else 'sliced', 'insets': insets,
                'width': size[0], 'height': size[1], 'output': str(out / f'{name}-{reference}.rgba')})
    export_request = {'exporter': str(hd_project / 'packages/creator-luacpp-support/core'),
                      'source': str(prefab), 'output': str(out / 'export')}
    write_json(project / 'render-requests.json', [*requests, export_request])
    env = dict(os.environ); env.pop('ELECTRON_RUN_AS_NODE', None)
    startup = subprocess.STARTUPINFO(); startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW; startup.wShowWindow = 0
    with (out / 'render.log').open('wb') as log:
        process = subprocess.Popen([str(CREATOR), '--path', str(project), '--force'], env=env,
            stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW, startupinfo=startup)
        try:
            code = process.wait(timeout=90)
        except subprocess.TimeoutExpired:
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True)
            raise
    rendered = read_json(project / 'render-report.json')
    assert not code and not rendered.get('error'), rendered
    exported = rendered['result'][-1]
    write_json(out / 'export-verification.json', exported)
    print('Export evidence:', out / 'export-verification.json', flush=True)
    checks = []
    for request in requests[::2]:
        name, w, h = request['node'], request['width'], request['height']
        pixels = np.frombuffer((out / f'{name}-False.rgba').read_bytes(), dtype=np.uint8).reshape(h, w, 4)
        expected = np.frombuffer((out / f'{name}-True.rgba').read_bytes(), dtype=np.uint8).reshape(h, w, 4)
        delta = int(np.abs(pixels.astype(int) - expected.astype(int)).max())
        assert delta == 0 and np.any(pixels[:, :, 3]), (name, delta)
        Image.fromarray(pixels).save(out / f'{name}.png')
        checks.append({'node': name, 'maximumChannelDifference': delta})
    plain = np.frombuffer((out / 'Plain-False.rgba').read_bytes(), dtype=np.uint8).reshape(6, 9, 4)
    source_pixels = np.array(Image.open(asset_file(generated, '.png')).convert('RGBA'))
    assert np.abs(plain.astype(int) - source_pixels.astype(int)).max() <= 1
    assert all(sha256(p) == digest for p, digest in protected.items())
    assert not exported['errors'], exported
    assert exported['font'] == {'name': 'Fonts/fzht_GBK.TTF', 'type': 'TTF', 'text': 'Hover label'}, exported
    assert exported['frame'] == 'Panel_Frames_anniu_99.png', exported
    assert 'UIAtlas/Panel/Frames.json' in exported['spriteAtlas'], exported
    assert exported['texture'] == 'Texture/Panel/Background.png', exported
    assert exported['singleItem'] == 'Texture/item_pic/100668.png', exported
    assert any(frame['texturePath'] == exported['singleItem'] for frame in exported['spriteFrames']), exported
    assert 'UIAtlas/item_pic/234820.json' in exported['spriteAtlas'], exported
    item_atlas = read_json(atlas_root / 'item_pic/234820.json')
    assert exported['atlasItem'] in {frame['name'] for frame in item_atlas if frame.get('frame') == 0}, exported
    assert exported['hasStandaloneFrame'] and not exported['missingAtlasJson'], exported
    result = {'ok': True, 'metaCount': len(before), 'nativeSingleMetaEquivalent': True,
              'coldImportAndRestartStable': True, 'productionSourcesUnchanged': True,
              'renderChecks': checks, 'export': exported, 'project': str(project)}
    write_json(out / 'verification.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print('Evidence:', out / 'verification.json')


if __name__ == '__main__':
    main()
