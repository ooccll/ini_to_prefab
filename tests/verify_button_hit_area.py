"""Verify button and checkbox hit areas in Creator 2.4.9 and the HD exporter."""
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
  const image = owner.getChildByName('Image_Bg');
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
  const tap = (x, y, afterBegin) => {
    const point = logicalPoint(x, y);
    const id = new cc.Touch(point.x, point.y, 0);
    touch(id, cc.Event.EventTouch.BEGAN);
    if (afterBegin) afterBegin();
    touch(id, cc.Event.EventTouch.ENDED);
  };
  const cases = [];
  let titleBaseline;
  const measure = frame => {
    const value = {frame: sprite.spriteFrame.name, image: sizeAt(image), title: sizeAt(title)};
    equal(value.frame, frame, 'Sprite state');
    equal([owner.opacity, image.opacity, title.opacity], [255, 0, 255], 'Button image opacity');
    check(title.activeInHierarchy, 'Button title visibility');
    equal(value.image, [20, 20, -30, 30], 'Image rectangle in prefab root');
    equal(value.title, titleBaseline, 'Handle child rectangle in prefab root');
    cases.push(value);
  };
  const dispatcherEnabled = events.isEnabled();
  let clicks = 0;
  const checkbox = root.getChildByName('Check');
  const toggle = checkbox.getComponent(cc.Toggle);
  const checkImage = toggle.target;
  const checkSprite = checkImage.getComponent(cc.Sprite);
  const checkHandle = checkbox.getChildByName('CheckHandle');
  const checkTitle = checkHandle.getChildByName('CheckTitle');
  const changes = [];
  // In the editor scene, CCButton skips event registration. Register the same
  // engine handlers as play mode, then send pointer events through dispatch.
  button._registerNodeEvent();
  toggle._registerNodeEvent();
  toggle._registerToggleEvent();
  checkbox.on('toggle', () => changes.push(toggle.isChecked));
  events.setEnabled(true);
  owner.on('click', () => ++clicks);
  try {
    await delay(300);
    equal([owner.anchorX, owner.anchorY], [0.5, 0.5], 'Button anchor');
    equal(sizeAt(owner), [110, 24, -20, 30], 'Button size and node origin');
    equal(sizeAt(handle), [110, 24, -20, 30], 'Handle rectangle');
    titleBaseline = sizeAt(title);
    equal(titleBaseline.slice(2), [-45, 30], 'Handle child position');
    measure('Normal');
    mouse(20, 30);
    measure('Hover');
    tap(20, 30, () => measure('Pressed'));
    measure('Hover');
    equal(clicks, 1, 'Click outside the image but inside Handle');
    mouse(36, 30);
    tap(36, 30, () => measure('Normal'));
    tap(20, 43, () => measure('Normal'));
    equal(clicks, 1, 'Clicks outside Handle');
    button.interactable = false;
    tap(20, 30, () => measure('Disabled'));
    equal(clicks, 1, 'Click while disabled');
    equal([checkbox.anchorX, checkbox.anchorY], [0.5, 0.5], 'Toggle anchor');
    equal(sizeAt(checkbox), [100, 20, 10, -30], 'Toggle size and origin');
    equal(sizeAt(checkHandle), [100, 20, 10, -30], 'Checkbox Handle');
    check(!checkHandle.getComponent(cc.Button), 'Unexpected Button on checkbox Handle');
    const checkVisual = frame => {
      equal(checkSprite.spriteFrame.name, frame, 'Toggle sprite state');
      equal([checkbox.opacity, checkImage.opacity, checkTitle.opacity], [255, 128, 255], 'Toggle image opacity');
      check(checkTitle.activeInHierarchy, 'Toggle title visibility');
      equal(sizeAt(checkImage), [20, 20, -35, -30], 'Toggle image rectangle');
      equal(sizeAt(checkTitle).slice(2), [0, -30], 'Toggle title position');
    };
    checkVisual('Normal');
    mouse(50, -30);
    checkVisual('Hover');
    tap(50, -30, () => checkVisual('Pressed'));
    checkVisual('CheckedHover');
    equal(changes, [true], 'One check inside the extended Handle');
    mouse(61, -30);
    tap(61, -30);
    checkVisual('CheckedNormal');
    equal(changes, [true], 'No toggle outside Handle');
    mouse(50, -30);
    tap(50, -30, () => checkVisual('CheckedPressed'));
    equal(changes, [true, false], 'One uncheck inside Handle');
    toggle.interactable = false;
    tap(50, -30);
    checkVisual('Disabled');
    equal(changes, [true, false], 'No toggle while disabled');
    return {engine:cc.ENGINE_VERSION, hitSize:[owner.width, owner.height], clicks, cases,
      toggleHitSize:[checkbox.width, checkbox.height], changes};
  } finally {
    events.setEnabled(dispatcherEnabled);
    button._unregisterNodeEvent();
    toggle._unregisterToggleEvent();
    toggle._unregisterNodeEvent();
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
    textures = project / 'assets/Texture'
    textures.mkdir(exist_ok=True)
    for name, rgb in [('Normal', 'red'), ('Hover', 'green'), ('Pressed', 'blue'), ('Disabled', 'yellow'),
                      ('CheckedNormal', 'cyan'), ('CheckedHover', 'magenta'),
                      ('CheckedPressed', 'orange'), ('CheckedDisabled', 'gray')]:
        base = textures / name
        Image.new('RGBA', (20, 20), rgb).save(base.with_suffix('.png'))
        write_json(base.with_suffix('.png.meta'), image_meta(base, 20, 20, {}))
        frames.append(resolve(base, 0))

    class Resolver:
        def resolve(self, image, frame, image_type=0):
            return frames[frame]

    image = 'ui/Image/Button.UITex'
    sections = {
        'Root': {'._WndType': 'WndFrame', 'Width': '300', 'Height': '160'},
        'Button': {'._WndType': 'WndButton', '._Parent': 'Root', 'DummyWnd': '1', 'Image': image, 'Alpha': '0',
                   'Left': '110', 'Top': '40', 'Width': '20', 'Height': '20',
                   'NormalGroup': '0', 'MouseOverGroup': '1', 'MouseDownGroup': '2', 'DisableGroup': '3'},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Button', 'EventID': '512',
                   'Left': '-35', 'Top': '-2', 'Width': '110', 'Height': '24'},
        'Title': {'._WndType': 'Text', '._Parent': 'Handle', 'OrgText': '1', '$Text': 'Title',
                  'Left': '10', 'Top': '6', 'Width': '40', 'Height': '12'},
        'Check': {'._WndType': 'WndCheckBox', '._Parent': 'Root', 'DummyWnd': '1', 'Image': image, 'Alpha': '128',
                  'Left': '105', 'Top': '100', 'Width': '20', 'Height': '20',
                  'UnCheckAndEnable': '0', 'UnCheckedAndEnableWhenMouseOver': '1', 'Checking': '2',
                  'UnCheckAndDisable': '3', 'CheckAndEnable': '4', 'CheckedAndEnableWhenMouseOver': '5',
                  'UnChecking': '6', 'CheckAndDisable': '7'},
        'CheckHandle': {'._WndType': 'Handle', '._Parent': 'Check', 'Left': '5',
                        'Width': '100', 'Height': '20', 'EventID': '768'},
        'CheckTitle': {'._WndType': 'Text', '._Parent': 'CheckHandle', 'OrgText': '1', '$Text': 'Check',
                       'Left': '20', 'Top': '4', 'Width': '40', 'Height': '12'},
    }
    groups = {str(index): [{'frame_index': index, 'interval_ms': 100}] for index in range(len(frames))}
    builder = PrefabBuilder('Root', sections, {'warnings': []}, Resolver(), visual_facts={'nodes': {}},
                            visual_assets={'hdCapabilities': {'toggleImages': True},
                                           'images': {image: {'rawPath': image, 'groups': groups}}})
    objects = builder.build()
    bind_handle_hit_areas(objects, builder)
    prefab = project / 'assets/Button.prefab'
    call_json('prefab_tool', 'create', prefab, '--force', '--allow-unknown', '--plan', '-',
              request=symbolic_plan(objects, 'button-hit-area'))
    return read_json(prefab.with_suffix('.prefab.meta'))['uuid']


def verify_exported_controls(project):
    result = subprocess.run(['node', Path(__file__).with_name('verify_hd_export.js'), project / 'assets/Button.prefab',
                             DEFAULT_ASSETS_ROOT.parent, project / 'assets'], check=True, stdout=subprocess.PIPE,
                            encoding='utf-8')
    root = json.loads(result.stdout)['root']
    for control_type, alpha in [('Button', 0), ('Toggle', 128)]:
        control, = [child for child in root['children'] if child['object_type'] == control_type]
        assert control['object']['node'].get('opacity', 255) == 255
        assert control['object']['node']['anchorPoint'] == {'x': 0.5, 'y': 0.5}
        assert control['object']['backgroundNodeName'] == 'Image_Bg'
        background, content = control['children']
        assert background['object']['node']['opacity'] == alpha
        title, = content['children']
        assert content['object'].get('opacity', 255) == title['object']['node'].get('opacity', 255) == 255

    toggle, = [child for child in root['children'] if child['object_type'] == 'Toggle']
    props = toggle['object']
    assert props['node']['name'] == 'Check' and props['node']['contentSize'] == {'w': 100, 'h': 20}
    assert props['enableCheckedSprites']
    image, handle = toggle['children']
    assert image['object_type'] == 'Sprite' and image['object']['node']['contentSize'] == {'w': 20, 'h': 20}
    assert handle['object_type'] == 'Node' and handle['object']['name'] == 'CheckHandle'


def main():
    out = ROOT / 'temp/button-hit-area' / uuid.uuid4().hex[:12]
    spec = importlib.util.spec_from_file_location('creator_oracle', REFERENCE / 'tests/cocos_meta_parity.py')
    oracle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(oracle)
    project = out / 'creator'
    oracle.create_project(project)
    configure_hd_project(project, DEFAULT_ASSETS_ROOT.parent)
    write_json(project / 'render-requests.json', [{'prefab': create_prefab(project)}])
    verify_exported_controls(project)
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
