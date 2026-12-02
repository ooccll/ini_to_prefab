"""Opt-in pointer and sprite-state check in the installed Creator 2.4.9."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ini_to_prefab.button_hit_geometry import bind_handle_hit_areas
from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.single_image import image_meta, resolve
from ini_to_prefab.toolkit import call_json, read_json, write_json
from verify_atlas_parity import CREATOR, REFERENCE, RENDER_MAIN
from verify_official_resources import configure_hd_project


SCENE = r"""'use strict';
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const check = (value, message) => { if (!value) throw Error(message); };
const equal = (actual, expected, message) => {
  check(JSON.stringify(actual) === JSON.stringify(expected), message + ': ' + JSON.stringify(actual));
};

async function run(request) {
  const scene = cc.director.getScene();
  check(scene, 'Scene not ready');
  const prefab = await new Promise((resolve, reject) => cc.AssetLibrary.loadAsset(request.prefab,
    (error, asset) => error ? reject(error) : resolve(asset)));
  const root = cc.instantiate(prefab);
  root.setPosition(300, 200);
  scene.addChild(root);
  const repaint = setInterval(() => cc.engine.repaintInEditMode(), 16);
  const owner = root.getChildByName('Button');
  const image = owner.getChildByName('Image_Btn');
  const handle = owner.getChildByName('Handle');
  const title = handle.getChildByName('Title');
  const button = owner.getComponent(cc.Button);
  const sprite = image.getComponent(cc.Sprite);
  const events = cc.internal.eventManager;
  check(button.target === image && !owner.getComponent(cc.Sprite) && !handle.getComponent(cc.Button),
    'Unexpected click or Sprite owner');

  const sizeAt = node => {
    const world = node.convertToWorldSpaceAR(cc.v2(0, 0));
    const point = root.convertToNodeSpaceAR(world);
    return [node.width, node.height, point.x, point.y].map(value => Math.round(value * 1000) / 1000);
  };
  const logicalPoint = (x, y) => {
    const world = root.convertToWorldSpaceAR(cc.v2(x, y));
    const camera = cc.Camera.findCamera(owner);
    return camera ? camera.getWorldToScreenPoint(world) : world;
  };
  const mouse = (x, y) => {
    const point = logicalPoint(x, y);
    const event = new cc.Event.EventMouse(cc.Event.EventMouse.MOVE);
    event.setLocation(point.x, point.y);
    events.dispatchEvent(event);
  };
  const touch = (point, code) => {
    const event = new cc.Event.EventTouch([point]);
    event._eventCode = code;
    events.dispatchEvent(event);
  };
  const tap = (x, y, pressedFrame) => {
    const point = logicalPoint(x, y);
    const id = new cc.Touch(point.x, point.y, 0);
    touch(id, cc.Event.EventTouch.BEGAN);
    measure(pressedFrame);
    touch(id, cc.Event.EventTouch.ENDED);
  };
  const cases = [];
  let titleBaseline;
  const measure = frame => {
    const value = {frame: sprite.spriteFrame.name, image: sizeAt(image), title: sizeAt(title)};
    equal(value.frame, frame, 'Sprite state');
    equal(value.image, [20, 20, -30, 30], 'Image rectangle in prefab root');
    equal(value.title, titleBaseline, 'Handle child rectangle in prefab root');
    cases.push(value);
  };
  const dispatcherEnabled = events.isEnabled();
  let clicks = 0;
  // In the editor scene, CCButton skips event registration. Register the same
  // engine handlers as play mode, then send pointer events through dispatch.
  button._registerNodeEvent();
  events.setEnabled(true);
  owner.on('click', () => ++clicks);
  try {
    await delay(300);
    equal(sizeAt(owner), [110, 24, -30, 30], 'Button size and node origin');
    equal(sizeAt(handle), [110, 24, -20, 30], 'Handle rectangle');
    titleBaseline = sizeAt(title);
    equal(titleBaseline.slice(2), [-45, 30], 'Handle child position');
    measure('Normal');
    mouse(20, 30);
    measure('Hover');
    tap(20, 30, 'Pressed');
    measure('Hover');
    equal(clicks, 1, 'Click outside the image but inside Handle');
    mouse(36, 30);
    tap(36, 30, 'Normal');
    tap(20, 43, 'Normal');
    equal(clicks, 1, 'Clicks outside Handle');
    button.interactable = false;
    tap(20, 30, 'Disabled');
    equal(clicks, 1, 'Click while disabled');
    return {engine:cc.ENGINE_VERSION, hitSize:[owner.width, owner.height], clicks, cases};
  } finally {
    events.setEnabled(dispatcherEnabled);
    button._unregisterNodeEvent();
    clearInterval(repaint);
    root.destroy();
  }
}

module.exports = {'render-atlases'(event, requests) {
  run(requests[0]).then(result => event.reply(null, result)).catch(error => event.reply(String(error.stack || error)));
}};
"""


def create_prefab(project):
    frames = []
    for name, rgb in [('Normal', 'red'), ('Hover', 'green'), ('Pressed', 'blue'), ('Disabled', 'yellow')]:
        base = project / 'assets' / name
        Image.new('RGBA', (20, 20), rgb).save(base.with_suffix('.png'))
        write_json(base.with_suffix('.png.meta'), image_meta(base, 20, 20, {}))
        frames.append(resolve(base, 0))

    class Resolver:
        def resolve(self, image, frame, image_type=0):
            return frames[frame]

    image = 'ui/Image/Button.UITex'
    sections = {
        'Root': {'._WndType': 'WndFrame', 'Width': '300', 'Height': '160'},
        'Button': {'._WndType': 'WndButton', '._Parent': 'Root', 'DummyWnd': '1', 'Image': image,
                   'Left': '110', 'Top': '40', 'Width': '20', 'Height': '20',
                   'NormalGroup': '0', 'MouseOverGroup': '1', 'MouseDownGroup': '2', 'DisableGroup': '3'},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Button', 'EventID': '512',
                   'Left': '-35', 'Top': '-2', 'Width': '110', 'Height': '24'},
        'Title': {'._WndType': 'Text', '._Parent': 'Handle', 'OrgText': '1', '$Text': 'Title',
                  'Left': '10', 'Top': '6', 'Width': '40', 'Height': '12'},
    }
    groups = {str(index): [{'frame_index': index, 'interval_ms': 100}] for index in range(len(frames))}
    builder = PrefabBuilder('Root', sections, {'warnings': []}, Resolver(), visual_facts={'nodes': {}},
                            visual_assets={'images': {image: {'rawPath': image, 'groups': groups}}})
    objects = builder.build()
    bind_handle_hit_areas(objects, builder)
    prefab = project / 'assets/Button.prefab'
    call_json('prefab_tool', 'create', prefab, '--force', '--plan', '-', request=symbolic_plan(objects, 'button-hit-area'))
    return read_json(prefab.with_suffix('.prefab.meta'))['uuid']


def main():
    out = ROOT / 'temp/button-hit-area' / uuid.uuid4().hex[:12]
    spec = importlib.util.spec_from_file_location('creator_oracle', REFERENCE / 'tests/cocos_meta_parity.py')
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    project = out / 'creator'
    oracle.create_project(project)
    configure_hd_project(project, DEFAULT_ASSETS_ROOT.parent)
    write_json(project / 'render-requests.json', [{'prefab': create_prefab(project)}])
    package = project / 'packages/meta-parity'
    config = read_json(package / 'package.json')
    config['scene-script'] = 'scene-script.js'
    write_json(package / 'package.json', config)
    (package / 'main.js').write_text(RENDER_MAIN, encoding='utf-8')
    (package / 'scene-script.js').write_text(SCENE, encoding='utf-8')
    env = os.environ.copy()
    env.pop('ELECTRON_RUN_AS_NODE', None)
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    print(f'Creator button verification: {out}', flush=True)
    with (out / 'creator.log').open('wb') as log:
        process = subprocess.Popen([str(CREATOR), '--path', str(project), '--force'], env=env,
                                   stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
                                   startupinfo=startup)
        try:
            code = process.wait(timeout=90)
        except subprocess.TimeoutExpired:
            subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True)
            raise
    result = read_json(project / 'render-report.json')
    assert code == 0 and not result.get('error'), result
    print(json.dumps(result['result'], ensure_ascii=False))


if __name__ == '__main__':
    main()
