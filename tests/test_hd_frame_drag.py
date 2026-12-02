import json
from pathlib import Path
import shutil
import subprocess

import pytest

from ini_to_prefab import pipeline
from ini_to_prefab.core import ConversionOptions, convert_ini
from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT
from ini_to_prefab.target_creator import load_hd_project
from ini_to_prefab.toolkit import read_json
from test_existing_components_only import build


RECT = {"DragAreaLeft": "17", "DragAreaTop": "11", "DragAreaWidth": "70", "DragAreaHeight": "19"}
TOUCH_FIELDS = ("freedrag", "swallowTouches", "touchDownHideTips", "clickSound")


def source_ini(tmp_path, drag, *, width=200, height=100, collision=False, nested=False):
    client = tmp_path / "client"
    scheme = client / "ui/Scheme/Elem"
    scheme.mkdir(parents=True)
    for filename in ("Font.ini", "fontlist.ini"):
        (scheme / filename).write_text("[0]\n", encoding="ascii")

    sections = {
        "Screen": {"._WndType": "WndFrame", "Width": width, "Height": height, **drag},
        "Action": {"._WndType": "WndButton", "._Parent": "Screen",
                   "Left": 21, "Top": 13, "Width": 20, "Height": 16},
    }
    if collision:
        sections["Screen_DragArea"] = {"._WndType": "WndWindow", "._Parent": "Screen",
                                      "Left": 80, "Top": 35, "Width": 10, "Height": 20}
    if nested:
        sections["Dialog"] = {"._WndType": "WndFrame", "._Parent": "Screen", "Width": 90, "Height": 40, **drag}
    ini = client / "Config/Default/Screen.ini"
    ini.parent.mkdir(parents=True)
    ini.write_text("".join(f"[{name}]\n" + "".join(f"{key}={value}\n" for key, value in cfg.items())
                           for name, cfg in sections.items()), encoding="ascii")
    return client, ini


def hd_assets(tmp_path):
    creator = tmp_path / "target/Tools/CocosCreator"
    project = creator / "project_hd"
    components = creator / "engine/cocos2d/core/components"
    parser = project / "packages/creator-luacpp-support/core/parser"
    components.mkdir(parents=True)
    parser.mkdir(parents=True)
    (project / "project.json").write_text(json.dumps({"version": "2.4.9", "ui_solution": "hd"}))
    (creator / "engine/package.json").write_text(json.dumps({"version": "2.4.9"}))
    (components / "CCButtonExt.js").write_text(
        "cc.Class({properties: {" + ", ".join(f"{field}: {{}}" for field in TOUCH_FIELDS) + "}});")
    (parser / "Button.js").write_text("\n".join(
        f"this._properties.{field} = buttonExt.{field};" for field in TOUCH_FIELDS))
    return project / "assets"


def components(objects, node):
    return {objects[ref["__id__"]]["__type__"]: objects[ref["__id__"]] for ref in node["_components"]}


def test_drag_area_does_not_inherit_disabled_state_from_a_namesake_button():
    name = 'Frame_dragArea'
    builder, objects, _ = build({
        'Frame': {'._WndType': 'WndFrame', '._Parent': 'Root', 'IsCustomDragable': '1', **RECT},
        name: {'._WndType': 'WndButton', '._Parent': 'Root'},
    }, visual_facts={'nodes': {name: {'state': {'disabled': True}}}})
    frame = objects[builder.node_ids['Frame']]
    area = objects[frame['_children'][0]['__id__']]
    source = objects[builder.node_ids[name]]
    assert area['_name'] == source['_name'] == name
    assert components(objects, area)['cc.Button']['_N$interactable'] is True
    assert components(objects, source)['cc.Button']['_N$interactable'] is False


@pytest.mark.parametrize(("width", "height"), [(200, 100), (300, 140)])
def test_automatic_conversion_keeps_drag_area_below_existing_button(tmp_path, monkeypatch, width, height):
    monkeypatch.setattr(pipeline, "PROJECT_ROOT", tmp_path / "tool")
    source = {"IsCustomDragable": "1", **RECT}
    client, ini = source_ini(tmp_path, source, width=width, height=height, collision=True)
    assets = hd_assets(tmp_path)
    result = pipeline.automatic_convert(ini, client_root=client, prefab_root=assets / "Candidate",
                                        atlas_output_root=assets / "UIAtlas2/Converted")
    assert result.ok, result.report.get("error")
    objects = read_json(result.prefab_path)
    parent = objects[objects[0]["data"]["__id__"]]
    area, action, existing = (objects[ref["__id__"]] for ref in parent["_children"])
    assert [node["_name"] for node in (area, action, existing)] == [
        "Screen_dragArea_", "Action", "Screen_DragArea"]
    assert (area["_contentSize"]["width"], area["_contentSize"]["height"]) == (70, 19)
    assert area["_trs"]["array"][:2] == [17 + 35 - width / 2, height / 2 - 11 - 9.5]

    controls = components(objects, area)
    assert set(controls) == {"cc.Button", "cc.Widget", "cc.ButtonExt"}
    assert controls["cc.Button"]["transition"] == 0
    assert controls["cc.Button"]["clickEvents"] == []
    ext = controls["cc.ButtonExt"]
    assert ext["freedrag"] is False and ext["swallowTouches"] is True
    assert ext["touchDownHideTips"] is False and ext["clickSound"] == ""
    widget = controls["cc.Widget"]
    assert widget["_target"] == area["_parent"]
    assert widget["alignMode"] == 1 and widget["_alignFlags"] == 9
    assert widget["_isAbsLeft"] is widget["_isAbsTop"] is True
    assert (widget["_left"], widget["_top"]) == (17, 11)
    assert "cc.Button" in components(objects, action)
    action_extension = components(objects, action)["cc.ButtonExt"]
    assert action_extension["touchDownHideTips"] is True
    assert action_extension["clickSound"] == ""
    warning = next(w for w in result.report["warnings"] if w["code"] == "frame_drag_target_unavailable")
    assert warning["sourceFields"] == source
    assert warning["rect"] == {"left": 17, "top": 11, "width": 70, "height": 19}
    assert warning["buttonExtMapped"] and not warning["windowDragMapped"]


@pytest.mark.parametrize(("drag", "invalid"), [
    ({}, False),
    ({"IsCustomDragable": "0", **RECT}, False),
    ({"IsCustomDragable": "garbage", **RECT}, False),
    ({"IsCustomDragable": "1"}, True),
    ({"IsCustomDragable": "1", **RECT, "DragAreaWidth": "-2"}, True),
    ({"IsCustomDragable": "1", **RECT, "DragAreaHeight": "NaN"}, True),
])
def test_no_drag_area_for_disabled_or_invalid_rectangle(tmp_path, drag, invalid):
    client, ini = source_ini(tmp_path, drag)
    result = convert_ini(ConversionOptions(ini, tmp_path / "target/assets/Candidate", client))
    assert result.ok, result.report.get("error")
    objects = read_json(result.prefab_path)
    screen = objects[objects[0]["data"]["__id__"]]
    assert [objects[ref["__id__"]]["_name"] for ref in screen["_children"]] == ["Action"]
    drag_warnings = [w for w in result.report["warnings"] if w["code"].startswith("frame_drag_")]
    assert [w["code"] for w in drag_warnings] == (["frame_drag_area_invalid"] if invalid else [])
    if invalid:
        assert drag_warnings[0]["sourceFields"] == drag
        assert drag_warnings[0]["areaNode"] is None


@pytest.mark.parametrize('saved_assets', [None, {'fonts': {}, 'unknowns': [], 'hdCapabilities': {'targetDrag': True}}])
def test_target_without_known_button_extension_preserves_rectangle_and_warns(tmp_path, saved_assets):
    drag = {"IsCustomDragable": "1", **RECT, "DragAreaLeft": "-4"}
    client, ini = source_ini(tmp_path, drag)
    result = convert_ini(ConversionOptions(ini, tmp_path / "target/assets/Candidate", client, visual_assets=saved_assets))
    assert result.ok, result.report.get("error")
    objects = read_json(result.prefab_path)
    area = next(obj for obj in objects if obj.get("_name") == "Screen_dragArea")
    controls = components(objects, area)
    assert set(controls) == {"cc.Button", "cc.Widget"}
    assert controls["cc.Widget"]["_left"] == -4
    binding = result.report["visualBindings"]["Screen"]["frameDrag"]
    assert binding["sourceFields"] == drag
    assert binding["rect"] == {"left": -4, "top": 11, "width": 70, "height": 19}
    assert binding["areaNode"] == area["_name"]
    assert not binding["buttonExtMapped"] and not binding["windowDragMapped"]


def test_all_drag_handles_explicitly_target_the_prefab_root_without_buttonext(tmp_path):
    client, ini = source_ini(tmp_path, {"IsCustomDragable": "1", **RECT}, nested=True)
    result = convert_ini(ConversionOptions(ini, tmp_path / "target/assets/Candidate", client,
                                           visual_assets={"fonts": {}, "unknowns": [], "hdCapabilities": {"buttonTargetDrag": True}}))
    assert result.ok, result.report.get("error")
    objects = read_json(result.prefab_path)
    root_ref = objects[0]['data']
    assert sum(o['__type__'] == 'cc.ButtonTargetDrag' for o in objects) == 2
    for owner_name in ('Screen', 'Dialog'):
        owner = next(o for o in objects if o.get('_name') == owner_name and o['__type__'] == 'cc.Node')
        area_ref = owner['_children'][0]
        controls = components(objects, objects[area_ref['__id__']])
        assert set(controls) == {'cc.Button', 'cc.Widget', 'cc.ButtonTargetDrag'}
        drag = controls['cc.ButtonTargetDrag']
        assert drag['_enabled'] and drag['node'] == area_ref and drag['dragTarget'] == root_ref
        binding = result.report['visualBindings'][owner_name]['frameDrag']
        assert binding['windowDragMapped'] and not binding['buttonExtMapped'] and binding['targetNode'] == 'Screen'


@pytest.mark.skipif(not DEFAULT_ASSETS_ROOT.is_dir() or not shutil.which("node"),
                    reason="requires the installed HD Creator project and Node.js")
def test_installed_hd_exporter_keeps_drag_area_geometry_and_priority(tmp_path):
    project = DEFAULT_ASSETS_ROOT.parent
    assets = {"inputs": [], "fonts": {}, "unknowns": []}
    assert load_hd_project(project, assets)
    assert assets["hdCapabilities"]["buttonTouch"]
    assert assets["hdCapabilities"]["targetDrag"]
    client, ini = source_ini(tmp_path, {"IsCustomDragable": "1", **RECT}, collision=True, nested=True)
    options = ConversionOptions(ini, tmp_path / "target/assets/Candidate", client, visual_assets=assets)
    result = convert_ini(options)
    assert result.ok, result.report.get("error")

    script = Path(__file__).with_name("verify_hd_export.js")
    objects = read_json(result.prefab_path)
    assert not any(o['__type__'] == 'cc.LuaBind' for o in objects)
    root_id = objects[0]['data']['__id__']
    dialog_id = next(i for i, o in enumerate(objects) if o.get('_name') == 'Dialog' and o['__type__'] == 'cc.Node')
    for owner_id in (root_id, dialog_id):
        area_ref = objects[owner_id]['_children'][0]
        controls = components(objects, objects[area_ref['__id__']])
        drag = controls['cc.ButtonTargetDrag']
        assert drag['_enabled'] and drag['node'] == area_ref and drag['dragTarget'] == {'__id__': root_id}
        assert '_targetDragMode' not in controls['cc.ButtonExt'] and '_N$dragTarget' not in controls['cc.ButtonExt']

    requires_bind = assets['hdCapabilities']['targetDragExportRequiresLuaBind']
    warnings = [w for w in result.report['warnings'] if w['code'].startswith('frame_drag_')]
    if requires_bind:
        assert [w['code'] for w in warnings] == ['frame_drag_export_requires_lua_bind']
        assert warnings[0]['frames'] == ['Screen', 'Dialog']
        unbound = subprocess.run(['node', str(script), str(result.prefab_path), str(project)],
                                 capture_output=True, encoding='utf8', timeout=45)
        assert unbound.returncode != 0 and '预制根需要一个已配置脚本路径的 LuaBind' in unbound.stderr
        # Exercise the installed game exporter with an independently authored root
        # binding in memory. The converted prefab on disk is the unbound case above.
        objects[root_id]['_components'].append({'__id__': len(objects)})
        objects.append({'__type__': 'cc.LuaBind', 'node': {'__id__': root_id}, '_enabled': True,
                        'scriptPath': 'Lua/UI/Screen.lua', 'variables': [], 'constVariables': [], 'variablesTable': []})
    else:
        assert not warnings
    decoded = subprocess.run(["node", str(script), "-", str(project)], input=json.dumps(objects),
                             capture_output=True, check=True, encoding="utf-8", timeout=45)
    root = json.loads(decoded.stdout)["root"]
    area, action, existing, dialog = root["children"]
    assert [child["object_type"] for child in root["children"]] == ["Button", "Button", "Node", "Node"]
    assert dialog['children'][0]['object']['node']['name'] == 'Dialog_dragArea'
    if requires_bind:
        bind = root['object']['luaBind']
        assert bind['constVariables'] == [{'name': '_dragCount', 'value': '2'}]
        expected = {
            '_dragHandle_1': 'Screen_dragArea_', '_dragTarget_1': '_r_o_o_t_',
            '_dragHandle_2': 'Dialog/Dialog_dragArea', '_dragTarget_2': '_r_o_o_t_',
        }
        assert {v['nodeName']: v['nodePath'] for v in bind['variables']} == expected
    drag_button = area["object"]
    assert drag_button.get("freedrag", False) is False
    assert drag_button.get("swallowTouches", True) is True
    assert drag_button["touchDownHideTips"] is False and drag_button["clickSound"] == ""
    node = drag_button["node"]
    assert node["name"] == "Screen_dragArea_"
    assert node["contentSize"] == {"w": 70, "h": 19}
    assert node["position"] == {"x": -48, "y": 29.5}
    widget = node["widget"]
    assert (widget["alignFlags"], widget["left"], widget["top"]) == (9, 17, 11)
    assert widget["targetNodeId"] == root["object"]["widgetNodeId"]
    assert action["object"]["node"]["name"] == "Action"
    assert action["object"]["clickSound"] == ""
    assert action["object"].get("touchDownHideTips", True) is True
    assert existing["object"]["name"] == "Screen_DragArea"
