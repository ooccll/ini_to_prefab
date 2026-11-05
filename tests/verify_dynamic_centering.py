"""Opt-in Creator lifecycle check; all editor scripts/assets stay under temp/."""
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
from ini_to_prefab.toolkit import call_json, read_json, write_json
from ini_to_prefab.planning import symbolic_plan
from test_dynamic_centering import fixture, build
from verify_atlas_parity import CREATOR, REFERENCE, RENDER_MAIN


SCENE = r"""'use strict';
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const check = (v, message) => { if (!v) throw Error(message); };
const close = (a, b) => Math.abs(a - b) < .01;
async function run(request) {
  const scene = cc.director.getScene();
  check(scene, 'Scene not ready');
  const prefab = await new Promise((resolve, reject) => cc.AssetLibrary.loadAsset(request.prefab,
    (error, asset) => error ? reject(error) : resolve(asset)));
  const root = cc.instantiate(prefab);
  let updates = 0;
  const tick = () => ++updates;
  cc.director.on(cc.Director.EVENT_AFTER_UPDATE, tick);
  // The editor sleeps between repaints; request ordinary editor frames like
  // a running view. Never invoke a Label or Layout refresh method directly.
  check(cc.engine && typeof cc.engine.repaintInEditMode === 'function', 'Editor repaint API unavailable');
  const repaint = setInterval(() => cc.engine.repaintInEditMode(), 16);
  scene.addChild(root);
  try {
    const column = root.getChildByName('Column'), row = column.getChildByName('Row');
    const title = row.getChildByName('Title'), value = row.getChildByName('Value');
    const others = column.children.filter(n => n !== row);
    const originalIds = [root, column, row, title, value, ...others].map(n => n.uuid);
    check(column.getComponent(cc.Layout).type === cc.Layout.Type.VERTICAL, 'Not a vertical parent');
    check(row.getComponent(cc.Layout).type === cc.Layout.Type.HORIZONTAL, 'Not a horizontal row');
    await delay(500);
    const baseline = others.map(n => ({x:n.x,y:n.y}));
    const cases = [['Pets:', '1'], ['Pets:', '123456789012345678901234567890'],
      ['Pets:', ''], ['Longer title:', '123'], ['', ''], ['Pets:', '123']];
    const results = [];
    for (const [a,b] of cases) {
      const start = updates;
      const previousWidth = value.width;
      title.getComponent(cc.Label).string = a;
      value.getComponent(cc.Label).string = b;
      let emptyRetainedWidth = null;
      if (!b && value.active) {
        await delay(150);
        emptyRetainedWidth = value.width;
        check(close(value.width,previousWidth), 'Update the documented native empty-string behavior');
      }
      // Native Label retains the old width on empty strings. This is the
      // documented business update contract, not an emitted adapter script.
      title.active = a.length > 0;
      value.active = b.length > 0;
      // No updateLayout(), width writes, or replacement instances: the engine
      // must deliver Label size events and ordinary Layout lifecycle updates.
      await delay(500);
      check(updates >= start + 4, 'Insufficient engine update frames');
      const visible = [title,value].filter(n => n.active);
      const left = visible.length ? visible[0].x-visible[0].width/2 : 0;
      const last = visible[visible.length-1];
      const right = last ? last.x+last.width/2 : 0;
      const describe = n => ({name:n.name,x:n.x,y:n.y,width:n.width,height:n.height,
        anchorX:n.anchorX,active:n.activeInHierarchy,layout:n.getComponent(cc.Layout) && {
          enabled:n.getComponent(cc.Layout).enabled,dirty:n.getComponent(cc.Layout)._layoutDirty,
          type:n.getComponent(cc.Layout).type,resize:n.getComponent(cc.Layout).resizeMode}});
      check(close(left+right,0), 'Text row drifted from center: '+JSON.stringify({a,b,updates,
        row:describe(row),title:describe(title),value:describe(value)}));
      if (visible.length === 2) check(close(title.x+title.width/2,value.x-value.width/2), 'Labels overlap or have a gap');
      if (visible.length) check(close(row.width,visible.reduce((w,n)=>w+n.width,0)), 'Row width did not follow visible labels');
      check(close(row.x,-1) && close(row.y,75) && close(row.height,21), 'Row center or height changed');
      check(others.every((n,i) => close(n.x,baseline[i].x) && close(n.y,baseline[i].y)), 'Sibling moved');
      check(JSON.stringify(originalIds) === JSON.stringify([root,column,row,title,value,...others].map(n=>n.uuid)), 'Nodes replaced');
      check(title.parent === row && value.parent === row && row.parent === column, 'Hierarchy changed');
      results.push({title:a,value:b,width:row.width,height:row.height,centerX:row.x,
        left,right,automaticFrames:updates-start,visibleLabels:visible.length,emptyRetainedWidth});
    }
    return {engine:cc.ENGINE_VERSION,cases:results,nodeIdentityPreserved:true,manualLayoutUpdates:false,
      editorRepaintRequested:true,emptyTextRequiresHide:true};
  } finally {
    clearInterval(repaint);
    cc.director.off(cc.Director.EVENT_AFTER_UPDATE,tick);
    root.destroy();
  }
}
module.exports = {'render-atlases'(event, requests) {
  run(requests[0]).then(result => event.reply(null,result)).catch(error=>event.reply(String(error.stack||error)));
}};
"""


def main():
    out = ROOT / 'temp/dynamic-centering' / uuid.uuid4().hex[:12]
    spec = importlib.util.spec_from_file_location('creator_oracle', REFERENCE / 'tests/cocos_meta_parity.py')
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    project = out / 'creator'
    oracle.create_project(project)
    sections, facts = fixture()
    _, objects, _ = build(sections, facts)
    # Copy the production font into the isolated editor project only.
    font = Path('G:/HD/sword3-products/tools/CocosCreator/project/assets/Fonts/Base/fzht_GBK.TTF')
    target = project / 'assets/Fonts' / font.name
    target.parent.mkdir(parents=True)
    shutil.copy2(font, target)
    shutil.copy2(Path(str(font)+'.meta'), Path(str(target)+'.meta'))
    font_uuid = read_json(Path(str(target)+'.meta'))['uuid']
    for obj in objects:
        if obj.get('__type__') == 'cc.Label':
            obj['_N$file'] = {'__uuid__':font_uuid}
            obj['_isSystemFontUsed'] = False
    prefab = project / 'assets/Centered.prefab'
    call_json('prefab_tool','create',prefab,'--force','--plan','-',request=symbolic_plan(objects,'dynamic-center-oracle'))
    write_json(project / 'render-requests.json', [{'prefab':read_json(Path(str(prefab)+'.meta'))['uuid']}])
    package = project / 'packages/meta-parity'
    config = read_json(package / 'package.json')
    config['scene-script'] = 'scene-script.js'
    write_json(package / 'package.json', config)
    (package / 'main.js').write_text(RENDER_MAIN, encoding='utf-8')
    (package / 'scene-script.js').write_text(SCENE, encoding='utf-8')
    env = dict(os.environ)
    env.pop('ELECTRON_RUN_AS_NODE', None)
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    print(f'Creator lifecycle verification: {out}', flush=True)
    with (out / 'creator.log').open('wb') as log:
        process = subprocess.Popen([str(CREATOR),'--path',str(project),'--force'], env=env,
            stdout=log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW,startupinfo=startup)
        try:
            code = process.wait(timeout=90)
        except subprocess.TimeoutExpired:
            subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],capture_output=True)
            raise
    result = read_json(project / 'render-report.json')
    assert code == 0 and not result.get('error'), result
    assert len(result['result']['cases']) == 6
    print(json.dumps({'ok':True,'report':str(project / 'render-report.json'),'result':result['result']},ensure_ascii=False))


if __name__ == '__main__':
    main()
