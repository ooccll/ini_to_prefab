"""Opt-in: import a published NewPet copy and run the real project exporter.

The Creator project and exported JSON live under temp/. Production assets and
the installed exporter are read-only. Run: python tests/verify_event_slices.py
"""
from pathlib import Path
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ini_to_prefab.default_paths import DEFAULT_FONT_ROOT
from ini_to_prefab.toolkit import read_json, write_json, call_json, sha256
from verify_atlas_parity import CREATOR, REFERENCE, RENDER_MAIN, RENDER_SCENE
from font_fallback_oracle import prepare_probe, SCENE as FONT_SCENE

GAME = Path('G:/HD/sword3-products')
ASSETS = GAME / 'tools/CocosCreator/project/assets'
PREFAB = ASSETS / 'Prefab/dx/NewPet.prefab'
EXPORTER = GAME / 'tools/CocosCreator/project/packages/creator-luacpp-support/core'

EXPORT_SCENE = r"""
const path = require('path');
async function verifyExport(request) {
  const core = request.exporter;
  const utils = require(path.join(core, 'Utils.js'));
  const uuidmap = await new Promise(resolve => utils.getAssetsInfo(resolve));
  const parse = require(path.join(core, 'parser/ConvertFireToJson.js'));
  const errors = [], originalError = Editor.error;
  Editor.error = (...args) => { errors.push(args.map(String).join(' ')); originalError(...args); };
  try { parse([request.source], 'creator', request.exportOutput, uuidmap, false); }
  finally { Editor.error = originalError; }
  if (errors.length) throw Error(errors.join('\n'));
  const output = path.join(request.exportOutput, 'Prefab/dx/NewPet.prefab.json');
  const data = JSON.parse(fs.readFileSync(output, 'utf8'));
  const nodes = {};
  function visit(node) {
    const props = node.object.node || node.object;
    nodes[props.name] = node;
    (node.children || []).forEach(visit);
  }
  visit(data.root);
  for (const name of ['Handle_ClassBtnMod', 'Handle_SonClassMod', 'Image_qustion', 'Text_Score'])
    if (!nodes[name] || nodes[name].object_type !== 'Button') throw Error('Exporter lost event button: ' + name);
  if (!nodes.Text_Score__text || nodes.Text_Score__text.object_type !== 'Label' ||
      !nodes.Text_Score__text.object.labelText) throw Error('Exporter lost event label');
  const sprite = nodes.Image_ClassNormal;
  if (sprite.object_type !== 'Sprite' || sprite.object.spriteType !== 'Sliced') throw Error('Not a sliced Sprite');
  if (sprite.object.spriteFrameName !== request.frameName) throw Error('Exported frame name mismatch');
  const sub = sprite.object.meta;
  if (!sub || sub.borderLeft !== 64 || sub.borderRight !== 64 || sub.borderTop || sub.borderBottom)
    throw Error('Exporter did not read resource borders');
  const effect = nodes.SFX_MedalCollect_Bg;
  const effectProps = effect && (effect.object.node || effect.object);
  if (!effectProps || effectProps.scaleX !== 5.3 || effectProps.scaleY !== 5.3 || !effectProps.sfx)
    throw Error('Exporter lost SFX model scale');
  const fontFallback = await verifyFontFallback(request, parse, uuidmap);
  return {output, nodes: Object.keys(nodes).length, eventButtons: true, eventLabel: true,
    spriteFrame: sprite.object.spriteFrameName, borders: [64,64,0,0], sfxScale: [5.3,5.3], fontFallback};
}
"""


def main():
    out = ROOT / 'temp/newpet-creator' / uuid.uuid4().hex[:12]
    out.mkdir(parents=True)
    spec = importlib.util.spec_from_file_location('creator_oracle', REFERENCE / 'tests/cocos_meta_parity.py')
    oracle = importlib.util.module_from_spec(spec); spec.loader.exec_module(oracle)
    project = out / 'creator'; oracle.create_project(project)
    # The real exporter expects the project's collision matrix profile.
    shutil.copy2(ASSETS.parent / 'settings/project.json', project / 'settings/project.json')
    write_json(project / 'local/settings.json', {'use-global-engine-setting': False, 'use-default-js-engine': False,
               'js-engine-path': str(ASSETS.parent.parent / 'engine'), 'use-default-cpp-engine': True})
    refs = call_json('prefab_tool', 'uuid', PREFAB, '--resolve')
    protected = {}
    def copy(source, relative):
        if not source.is_file(): return
        target = project / 'assets' / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target); protected[source] = sha256(source)
    copy(PREFAB, Path('Prefab/dx/NewPet.prefab'))
    copy(Path(str(PREFAB) + '.meta'), Path('Prefab/dx/NewPet.prefab.meta'))
    for ref in refs['refs']:
        raw = ref.get('asset', '').split('@')[0]
        if raw.startswith('('): continue
        source = (ASSETS / raw).resolve()
        if source.suffix == '.plist':
            # Existing project links may resolve into client/mui; retain the
            # canonical assets/UIAtlas2 path in the isolated import project.
            parts = source.parts; index = next(i for i, p in enumerate(parts) if p.lower() == 'uiatlas2')
            relative = Path(*parts[index:]).with_suffix('')
            for suffix in ('.plist', '.png', '.json', '.ktx'):
                for ext in (suffix, suffix + '.meta'):
                    copy(Path(str(source.with_suffix('')) + ext), Path(str(relative) + ext))
        elif source.suffix.lower() in {'.ttf', '.otf', '.anim', '.png'}:
            relative = source.relative_to(ASSETS.resolve()) if source.is_relative_to(ASSETS.resolve()) else source.relative_to(GAME / 'client/mui')
            copy(source, relative); copy(Path(str(source) + '.meta'), Path(str(relative) + '.meta'))
    target = project / 'assets/Prefab/dx/NewPet.prefab'
    frame_meta = read_json(project / 'assets/UIAtlas2/dx/UItimate/UICommon/Button_Paper.plist.meta')
    frame_name = 'UItimate_UICommon_Button_Paper_zhizhiyeqianxia1_0.png'
    frame_uuid = frame_meta['subMetas'][frame_name]['uuid']
    font_probe = prepare_probe(out, project, DEFAULT_FONT_ROOT)
    before = {p: sha256(p) for p in (project / 'assets').rglob('*.meta') if p.name != 'Main.fire.meta'}
    before_values = {p: read_json(p) for p in before}
    write_json(project / 'oracle-actions.json', [])
    oracle.run_creator(project, 'newpet-import')
    assert all(read_json(p) == data for p, data in before_values.items()), 'Creator changed resource metadata values'
    formatting_changes = [str(p.relative_to(project)) for p, digest in before.items() if sha256(p) != digest]
    assert all(p.endswith(('.ttf.meta', '.otf.meta')) for p in formatting_changes), formatting_changes
    package = project / 'packages/meta-parity'
    config = read_json(package / 'package.json'); config['scene-script'] = 'scene-script.js'
    write_json(package / 'package.json', config)
    (package / 'main.js').write_text(RENDER_MAIN, encoding='utf-8')
    scene = RENDER_SCENE.replace('.some(value => value !== 3)', '.some((value,i) => value !== [64,64,0,0][i])')
    scene = scene.replace('async function render(request) {', EXPORT_SCENE + FONT_SCENE + '\nasync function render(request) {\n  const exported = await verifyExport(request);')
    scene = scene.replace('return {mode: request.mode,', 'return {exported, mode: request.mode,')
    (package / 'scene-script.js').write_text(scene, encoding='utf-8')
    write_json(project / 'render-requests.json', [{'uuid': frame_uuid, 'mode': 'sliced', 'width': 200,
        'height': 29, 'output': str(out / 'ClassNormal.rgba'), 'source': str(target),
        'exporter': str(EXPORTER), 'frameName': frame_name, 'exportOutput': str(out / 'export'), 'fontProbe':font_probe}])
    env = dict(os.environ); env.pop('ELECTRON_RUN_AS_NODE', None)
    startup = subprocess.STARTUPINFO(); startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW; startup.wShowWindow = 0
    with (out / 'export-render.log').open('wb') as log:
        process = subprocess.Popen([str(CREATOR), '--path', str(project), '--force'], env=env,
            stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW, startupinfo=startup)
        try: code = process.wait(timeout=90)
        except subprocess.TimeoutExpired:
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True)
            raise
    report = read_json(project / 'render-report.json')
    assert not code and not report.get('error'), report
    assert all(sha256(p) == digest for p, digest in protected.items()), 'Production inputs changed'
    from PIL import Image
    pixels = (out / 'ClassNormal.rgba').read_bytes()
    image = Image.frombytes('RGBA', (200, 29), pixels)
    assert image.getchannel('A').getextrema()[1] > 0
    image.save(out / 'ClassNormal.png')
    result = {'ok': True, 'metaCount': len(before), 'productionUnchanged': True,
              'fontFormattingChanges': formatting_changes, 'result': report['result']}
    write_json(out / 'verification.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2)); print('Evidence:', out / 'verification.json')


if __name__ == '__main__': main()
