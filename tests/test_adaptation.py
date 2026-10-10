from collections import OrderedDict
from copy import deepcopy
import json
from pathlib import Path
import subprocess

import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.planning import symbolic_plan, simplify, execute_plan
from ini_to_prefab.runtime_assets import toggle_asset, materialize_runtime_assets, preserve_runtime_asset
from ini_to_prefab.toolkit import call_json, verify_tools, read_json
from ini_to_prefab.validation import inspect_layout_refresh


class Resolver:
    def resolve(self, image, frame, image_type=0):
        return {'uuid': f'frame-{frame}', 'atlas_uuid': 'atlas', 'width': 20, 'height': 20}


def build(children, **kwargs):
    sections = OrderedDict({'Root': {'._WndType': 'WndFrame', 'Width': '100', 'Height': '80'}, **children})
    report = {'warnings': [], 'errors': []}
    builder = PrefabBuilder('Root', sections, report, Resolver(), **kwargs)
    return builder, builder.build(), report


def component(objects, kind):
    return next(o for o in objects if o.get('__type__') == kind)


@pytest.mark.parametrize('typ,key,kind', [('WndButton', 'ButtonDisable', 'cc.Button'),
                                       ('WndCheckBox', 'DisableCheck', 'cc.Toggle')])
@pytest.mark.parametrize('value', ['0', '1'])
def test_disabled_controls_and_initial_check_without_visual_probe(typ, key, kind, value):
    _, objects, _ = build({'Control': {'._WndType': typ, '._Parent': 'Root', key: value, 'CheckedWhenCreate': '1'}})
    c = component(objects, kind)
    assert c['_N$interactable'] == (value == '0')
    if kind == 'cc.Toggle': assert c['_N$isChecked']


def test_effective_disabled_state_and_window_disable_are_respected():
    for cfg, facts in [({'Disable': '1'}, {}), ({}, {'state': {'disabled': True}})]:
        _, objects, _ = build({'B': {'._WndType': 'WndButton', '._Parent': 'Root', **cfg}},
                              visual_facts={'nodes': {'B': facts}})
        assert not component(objects, 'cc.Button')['_N$interactable']


def test_explicit_scroll_layout_replaces_automatic_layout_and_keeps_children():
    builder, objects, report = build({
        'Scroll': {'._WndType': 'WndScroll', '._Parent': 'Root', 'ScrollHandle': 'Content'},
        'Content': {'._WndType': 'Handle', '._Parent': 'Scroll', 'HandleType': '3', 'Width': '70'},
        'Item': {'._WndType': 'Handle', '._Parent': 'Content', 'Width': '20', 'Height': '20'},
    }, scroll_specs={'Scroll': {'content': 'Content', 'layout': 'vertical'}})
    layouts = [o for o in objects if o.get('__type__') == 'cc.Layout']
    assert len(layouts) == 1 and layouts[0]['_N$layoutType'] == 2
    assert any(w['code'] == 'layout_explicit_override' for w in report['warnings'])
    audit = {'sections': builder.sections, 'lua': {'evidence': []}}
    with pytest.raises(ValueError, match='parent Layout'):
        simplify(objects, audit, {'collapseHandles': [{'section': 'Item', 'reason': 'test', 'luaReviewed': True}]})


def test_animate_uses_group_frame_and_preserves_playback_evidence():
    assets = {'fonts': {}, 'images': {'a': {'rawPath': 'ui/Image/A.UITex',
        'groups': {'7': [{'frame_index': 13, 'interval_ms': 80}, {'frame_index': 18, 'interval_ms': 90}]}}}}
    builder, objects, report = build({'A': {'._WndType': 'Animate', '._Parent': 'Root',
        'Image': 'ui/Image/A.UITex', 'Group': '7'}}, visual_facts={'nodes': {}}, visual_assets=assets)
    assert component(objects, 'cc.Sprite')['_spriteFrame'] == {'__uuid__': 'frame-13'}
    assert builder.visual_bindings['A']['defaultFrames'][1]['interval_ms'] == 90
    assert builder.visual_bindings['A']['playbackImplemented'] is True
    assert not any(w['code'] == 'animate_static_frame_only' for w in report['warnings'])


def anchor_fixture(anchor='TOPLEFT', dx=4, dy=6, stretch=False):
    from ini_to_prefab.responsive import ANCHORS
    ax, ay = ANCHORS[anchor]
    w, h = (90, 68) if stretch else (20, 10)
    r = {'x': ax * (100 - w) + dx, 'y': ay * (80 - h) + dy, 'w': w, 'h': h}
    parent = {'x': 0, 'y': 0, 'w': 100, 'h': 80}
    facts = {'clipOwners': [], 'snapshots': [{'nodes': []}], 'nodes': {
        'Root': {'status': 'final', 'rect': parent, 'parentRect': None},
        'Child': {'status': 'final', 'rect': r, 'parentRect': parent}}}
    cfg = {'._WndType': 'WndWindow', '._Parent': 'Root', 'AnchorDst': '../',
           'AnchorArgs': f'{anchor},{anchor},{dx},{dy}'}
    if stretch: cfg.update(StretchAnchorDst='Root', StretchAnchorArgs='true,-10,true,-12')
    return cfg, facts


@pytest.mark.parametrize('anchor', ['TOPLEFT', 'TOPCENTER', 'TOPRIGHT', 'LEFTCENTER', 'CENTER',
                                   'RIGHTCENTER', 'BOTTOMLEFT', 'BOTTOMCENTER', 'BOTTOMRIGHT'])
@pytest.mark.parametrize('stretch', [False, True])
def test_parent_widget_matches_source_and_responds_to_resize(tmp_path, anchor, stretch):
    cfg, facts = anchor_fixture(anchor, stretch=stretch)
    _, objects, report = build({'Child': cfg}, layout_facts=facts)
    widget = component(objects, 'cc.Widget')
    assert widget['alignMode'] == 2 and not report['warnings']
    graph = symbolic_plan(objects, 'anchors')
    path = tmp_path / 'anchor.prefab'
    call_json('prefab_tool', 'create', path, '--force', '--plan', '-', request=graph)
    assert inspect_layout_refresh(path, graph)['status'] == 'matched'
    # Native renderer reevaluates Widget after changing only the parent's size.
    root = next(o for o in objects if o.get('__type__') == 'cc.Node' and o['_name'] == 'Root')
    root['_contentSize'].update(width=140, height=110)
    second = tmp_path / 'resized.prefab'
    call_json('prefab_tool', 'create', second, '--force', '--plan', '-', request=symbolic_plan(objects, 'anchors'))
    child = next(n for n in call_json('prefab_render', 'state', second)['nodes'] if n['name'] == 'Child')
    from ini_to_prefab.responsive import ANCHORS
    ax, ay = ANCHORS[anchor]
    w, h = (130, 98) if stretch else (20, 10)
    assert child['contentSize'] == {'width': w, 'height': h}
    assert child['position']['x'] == pytest.approx((ax - .5) * (140 - w) + 4)
    assert child['position']['y'] == pytest.approx((.5 - ay) * (110 - h) - 6)


@pytest.mark.parametrize('change', [{'AnchorDst': 'Sibling'}, {'AnchorArgs': 'LEFT,RIGHT,0,0'},
                                  {'AnchorArgs': 'TOPLEFT,TOPLEFT,99,0'},
                                  {'StretchAnchorDst': 'Root'}])
def test_unsupported_anchors_preserve_static_positions_and_report(change):
    cfg, facts = anchor_fixture()
    cfg.update(change)
    _, objects, report = build({'Child': cfg}, layout_facts=facts)
    assert not any(o.get('__type__') == 'cc.Widget' for o in objects)
    assert any(w['code'] == 'anchor_mapping_partial' for w in report['warnings'])


def test_refresh_report_catches_reflow_and_skips_hidden_nodes(tmp_path):
    _, objects, _ = build({'Flow': {'._WndType': 'WndContainer', '._Parent': 'Root',
        'ContainerType': '1', 'Width': '50', 'Height': '50'},
        'A': {'._WndType': 'WndWindow', '._Parent': 'Flow', 'Width': '30', 'Height': '20', 'Left': '8'},
        'B': {'._WndType': 'WndWindow', '._Parent': 'Flow', 'Width': '30', 'Height': '20'},
        'Hidden': {'._WndType': 'WndWindow', '._Parent': 'Flow', 'LockShowAndHide': '1'}})
    graph = symbolic_plan(objects, 'refresh')
    plan = {'kind': 'ini-migration-plan', 'inputs': [], 'resources': [], 'graphPlan': graph,
        'toolHashes': {r['path']: r['actual'] for r in verify_tools()['files']},
        'simplifications': [], 'bindings': {}, 'warnings': [], 'adapterContract': {'required': False}}
    result = execute_plan(plan, tmp_path / 'refresh.prefab', tmp_path / 'result.json')
    refresh = result['layoutRefresh']
    assert refresh['status'] == 'needs_review' and refresh['checked'] == 4
    assert {d['node'] for d in refresh['differences']} == {'A', 'B'}
    assert refresh['skipped'][0]['node'] == 'Hidden'
    assert result['status'] == 'needs_review'
    assert result['warnings'][0]['code'] == 'layout_refresh_changes_geometry'
    assert plan['warnings'] == []


def test_toggle_adapter_is_packaged_without_changing_page_bindings(tmp_path):
    cfg = {'._WndType': 'WndCheckBox', '._Parent': 'Root', 'Image': 'ui/Image/T.UITex',
        'UnCheckAndEnable': '1', 'CheckAndEnable': '2', 'UnCheckAndDisable': '3',
        'CheckAndDisable': '4', 'UnCheckedAndEnableWhenMouseOver': '5', 'CheckedAndEnableWhenMouseOver': '6'}
    assets = {'fonts': {}, 'images': {'t': {'rawPath': cfg['Image'],
        'groups': {str(i): [{'frame_index': i, 'interval_ms': 0}] for i in range(1, 7)}}}}
    facts = {'nodes': {'T': {'state': {'checked': True, 'disabled': True}}}}
    before = deepcopy(facts)
    builder, objects, _ = build({'T': cfg}, visual_assets=assets, visual_facts=facts)
    adapter = component(objects, toggle_asset()['classId'])
    assert adapter['uncheckedFrames'] == [{'__uuid__': f'frame-{i}'} for i in (1, 5, 1, 3)]
    assert adapter['checkedFrames'] == [{'__uuid__': f'frame-{i}'} for i in (2, 6, 2, 4)]
    assert facts == before
    out = tmp_path / 'assets/Prefab/Test.prefab'
    files = materialize_runtime_assets(builder.runtime_assets, out, dry_run=True)
    assert not out.parent.parent.exists()
    materialize_runtime_assets(builder.runtime_assets, out)
    assert all(Path(p).is_file() for p in files)
    assert read_json(Path(files[1]))['uuid'] == toggle_asset()['meta']['uuid']
    Path(files[0]).write_text('local edit', encoding='utf-8')
    with pytest.raises(ValueError, match='content conflict'):
        materialize_runtime_assets(builder.runtime_assets, out)


def test_runtime_metadata_preserves_creator_rewrites(tmp_path):
    src, dest = tmp_path / 'staged.meta', tmp_path / 'final.meta'
    src.write_text(json.dumps(toggle_asset()['meta']))
    dest.write_text(json.dumps(dict(toggle_asset()['meta'], imported=True)))
    preserve_runtime_asset(src, dest)
    assert src.read_bytes() == dest.read_bytes()


@pytest.mark.parametrize('class_id', [toggle_asset()['classId'], toggle_asset()['meta']['uuid'],
                                    'fcmR3XADNLgJ1ByKhqcC5Z'])
def test_native_tool_accepts_creator_script_ids_and_preserves_component_references(tmp_path, class_id):
    graph = {'kind': 'prefab-create-plan', 'root': 'root',
             'nodes': [{'key': 'root', 'name': 'Root', 'parent': None}],
             'components': [{'key': 'script', 'type': class_id, 'node': 'root', 'attrs': {}}]}
    out = tmp_path / 'script.prefab'
    call_json('prefab_tool', 'create', out, '--force', '--allow-unknown', '--plan', '-', request=graph)
    assert call_json('prefab_tool', 'validate', out)['errors'] == 0
    assert call_json('prefab_tool', 'tree', out)['root']['components'][0]['type'] == class_id


def test_native_tool_rejects_invalid_script_type(tmp_path):
    graph = {'kind': 'prefab-create-plan', 'root': 'root',
             'nodes': [{'key': 'root', 'name': 'Root', 'parent': None}],
             'components': [{'key': 'bad', 'type': 'NotAComponent', 'node': 'root', 'attrs': {}}]}
    out = tmp_path / 'bad.prefab'
    with pytest.raises(RuntimeError):
        call_json('prefab_tool', 'create', out, '--force', '--allow-unknown', '--plan', '-', request=graph)
    assert not out.exists()


def test_execute_plan_packages_runtime_script_and_native_prefab_together(tmp_path):
    asset = toggle_asset()
    _, objects, _ = build({'T': {'._WndType': 'WndCheckBox', '._Parent': 'Root'}})
    graph = symbolic_plan(objects, 'script-package')
    toggle = next(c for c in graph['components'] if c['type'] == 'cc.Toggle')
    graph['components'].append({'key': 'adapter', 'type': asset['classId'], 'node': toggle['node'],
        'attrs': {'toggle': {'$ref': toggle['key']}, 'uncheckedFrames': [], 'checkedFrames': []}})
    plan = {'kind': 'ini-migration-plan', 'inputs': [], 'resources': [], 'graphPlan': graph,
        'runtimeAssets': [asset], 'toolHashes': {r['path']: r['actual'] for r in verify_tools()['files']},
        'simplifications': [], 'bindings': {}, 'warnings': [], 'adapterContract': {'required': False}}
    out, report = tmp_path / 'assets/Prefab/T.prefab', tmp_path / 'result.json'
    execute_plan(plan, out, report, dry_run=True)
    assert not (tmp_path / 'assets').exists() and not report.exists()
    result = execute_plan(plan, out, report)
    assert result['ok'] and result['validation']['errors'] == 0
    assert (tmp_path / 'assets' / asset['path']).is_file()
    generated = read_json(out)
    script = component(generated, asset['classId'])
    assert generated[script['toggle']['__id__']]['__type__'] == 'cc.Toggle'


def test_toggle_script_handles_initialization_events_and_silent_group_uncheck():
    script = Path(__file__).resolve().parents[1] / 'ini_to_prefab/runtime/LegacyToggleVisual.js'
    harness = r'''
const fs = require('fs'), vm = require('vm'), assert = require('assert');
let definition;
const cc = {Component: function(){}, Toggle: function(){}, SpriteFrame: function(){},
    Button: {Transition: {SPRITE: 2}}, Class: d => definition = d};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), {cc});
let listener, removed = 0;
const toggle = {isChecked: true, interactable: false};
const inst = Object.assign({}, definition, {toggle,
    uncheckedFrames: ['u', 'uh', 'up', 'ud'], checkedFrames: ['c', 'ch', 'cp', 'cd'],
    node: {on: (event, fn, owner) => {listener = () => fn.call(owner)},
           off: () => {removed++;}}});
inst.onEnable(); inst.start();
assert.equal(toggle.normalSprite, 'c'); assert.equal(toggle.disabledSprite, 'cd');
assert.equal(toggle.interactable, false); // Adapter never re-enables a disabled control.
toggle.isChecked = false; listener();
assert.equal(toggle.hoverSprite, 'uh'); assert.equal(toggle.pressedSprite, 'up');
toggle.isChecked = true; inst.lateUpdate();
assert.equal(toggle.normalSprite, 'c');
toggle.isChecked = false; inst.lateUpdate();
assert.equal(toggle.normalSprite, 'u');
inst.onDisable(); assert.equal(removed, 1);
'''
    result = subprocess.run(['node', '-e', harness, str(script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
