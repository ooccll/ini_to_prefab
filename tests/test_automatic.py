from collections import OrderedDict
from pathlib import Path
import pytest

from ini_to_prefab.automatic import automatic_decisions, automatic_scrolls
from ini_to_prefab.audit import audit_ini, discover_lua_facts, graph_facts
from ini_to_prefab.core import ConversionOptions, PrefabBuilder, create_migration_plan
from ini_to_prefab.planning import execute_plan, simplify
from ini_to_prefab.pipeline import automatic_convert, infer_client
from ini_to_prefab.toolkit import read_json
from ini_to_prefab.report_io import read_report


class Resolver:
    def resolve(self, *args):
        return None


def fixture():
    sections = OrderedDict({
        'Root': {'._WndType': 'WndFrame', 'Width': '100', 'Height': '100'},
        'Btn': {'._WndType': 'WndButton', '._Parent': 'Root', 'Width': '37', 'Height': '23'},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Btn', 'Width': '37', 'Height': '25'},
        'Text': {'._WndType': 'Text', '._Parent': 'Handle', 'Width': '37', 'Height': '21', '$Text': 'Test', 'OrgText': '1'},
    })
    return sections


def build(sections):
    objects = PrefabBuilder('Root', sections, {'warnings': [], 'errors': []}, Resolver()).build()
    return objects, {'sections': sections, 'lua': {'files': [], 'evidence': [], 'dependencies': []}}


def position(objects, name):
    node = next(o for o in objects if o.get('__type__') == 'cc.Node' and o['_name'] == name)
    xy = list(node['_trs']['array'][:2])
    while node.get('_parent'):
        node = objects[node['_parent']['__id__']]
        xy = [xy[i] + node['_trs']['array'][i] for i in range(2)]
    return xy


def test_automatic_fold_preserves_text_position_and_records_label():
    objects, audit = build(fixture())
    decisions, review = automatic_decisions(objects, audit)
    result, changes, bindings = simplify(objects, audit, decisions)
    assert not any(o.get('_name') == 'Handle' for o in result)
    assert position(objects, 'Text') == position(result, 'Text')
    assert bindings['Text']['target'] == 'Btn'
    assert [c['operation'] for c in changes] == ['collapse_handle', 'bind_button_label_property']
    assert review['runtimeVerified'] is False
    assert review['warnings'] == []
    assert 'luaReviewed' not in decisions['collapseHandles'][0]


def test_automatic_simplification_uses_source_identity_between_two_edit_boxes():
    sections = fixture()
    sections['Before'] = {'._WndType': 'WndEdit', '._Parent': 'Root'}
    sections['TEXT_LABEL'] = sections.pop('Btn')
    sections['Image_Bg'] = {'._WndType': 'Text', '._Parent': 'Root'}
    sections['BACKGROUND_SPRITE'] = dict(sections.pop('Handle'), **{'._Parent': 'TEXT_LABEL', 'Height': '23'})
    sections['Text']['._Parent'] = 'BACKGROUND_SPRITE'
    sections['Bg'] = {'._WndType': 'Image', '._Parent': 'BACKGROUND_SPRITE', 'Width': '37', 'Height': '23'}
    sections['After'] = dict(sections['Before'])
    objects, audit = build(sections)
    decisions, review = automatic_decisions(objects, audit)
    assert 'Image_Bg' not in {row['section'] for row in review['candidates']}
    result, changes, _ = simplify(objects, audit, decisions)
    assert [(row['operation'], row['source']) for row in changes] == [
        ('collapse_handle', 'BACKGROUND_SPRITE'), ('merge_button_background', 'Bg'),
        ('bind_button_label_property', 'Text')]
    for edit in (o for o in result if o['__type__'] == 'cc.EditBox'):
        owner = result[edit['node']['__id__']]['_name']
        for field, role in [('_N$textLabel', 'TEXT_LABEL'), ('_N$background', 'BACKGROUND_SPRITE')]:
            component = result[edit[field]['__id__']]
            assert result[component['node']['__id__']]['_migrationOrigin'] == {
                'kind': 'internal', 'owner': owner, 'role': role}


@pytest.mark.parametrize('properties', [{'HandleType': '3'}, {'LockShowAndHide': '1'}, {'EventID': '1'}, {'AnchorDst': 'Btn'}])
@pytest.mark.parametrize('associated_lua', [False, True])
def test_automatic_retains_behavioral_handles(properties, associated_lua):
    sections = fixture()
    sections['Handle'].update(properties)
    objects, audit = build(sections)
    if associated_lua:
        audit['lua']['files'] = [{'path': 'screen.lua'}]
    decisions, review = automatic_decisions(objects, audit)
    assert decisions['collapseHandles'] == []
    assert review['candidates'][0]['status'] == 'retained'
    assert review['candidates'][0]['reason']
    assert review['warnings'] == []


@pytest.mark.parametrize('lua', [
    {'files': [{'path': 'screen.lua'}]},
    {'dependencies': [{'source': 'require(moduleName)'}]},
    {'evidence': [{'sections': ['Btn'], 'apis': ['Lookup']}]},
])
def test_automatic_folds_without_direct_lua_hits_and_records_unknown_access(lua):
    objects, audit = build(fixture())
    audit['lua'].update(lua)
    decisions, review = automatic_decisions(objects, audit)
    result, _, _ = simplify(objects, audit, decisions)
    assert not any(o.get('_name') == 'Handle' for o in result)
    assert position(objects, 'Text') == position(result, 'Text')
    assert review['candidates'][0]['status'] == 'selected'
    assert review['candidates'][0]['warnings'] == review['warnings']
    assert [(w['code'], w['node'], w['operation']) for w in review['warnings']] == [
        ('lua_indirect_access_unverified', 'Handle', 'collapse_handle')]
    assert review['runtimeVerified'] is False
    assert 'luaReviewed' not in decisions['collapseHandles'][0]


def test_direct_lua_reference_still_blocks_automatic_and_explicit_folding():
    objects, audit = build(fixture())
    audit['lua']['files'] = [{'path': 'screen.lua'}]
    audit['lua']['evidence'] = [{'sections': ['Handle'], 'source': 'frame:Lookup("Handle")'}]
    decisions, review = automatic_decisions(objects, audit)
    assert not decisions['collapseHandles']
    assert review['candidates'][0]['reason'] == 'lua_direct_reference'
    assert review['warnings'] == []
    for approval in ({'staticReviewed': True}, {'luaReviewed': True}):
        with pytest.raises(ValueError):
            simplify(objects, audit, {'collapseHandles': [{'section': 'Handle', 'reason': 'test', **approval}]})


@pytest.mark.parametrize('direct_background_reference', [False, True])
def test_button_background_lua_rule_and_warning(direct_background_reference):
    sections = fixture()
    sections['Handle']['Height'] = '23'
    sections['Bg'] = {'._WndType': 'Image', '._Parent': 'Handle', 'Width': '37', 'Height': '23'}
    objects, audit = build(sections)
    audit['lua']['files'] = [{'path': 'screen.lua'}]
    if direct_background_reference:
        audit['lua']['evidence'] = [{'sections': ['Bg'], 'source': 'handle:Lookup("Bg")'}]
    decisions, review = automatic_decisions(objects, audit)
    result, _, _ = simplify(objects, audit, decisions)
    assert position(objects, 'Text') == position(result, 'Text')
    candidate = next(c for c in review['candidates'] if c['section'] == 'Bg')
    warnings = [w for w in review['warnings'] if w['node'] == 'Bg']
    if direct_background_reference:
        assert not decisions['buttonBackgrounds']
        assert candidate['reason'] == 'lua_direct_reference'
        assert any(o.get('_name') == 'Bg' for o in result)
        assert warnings == []
    else:
        assert decisions['buttonBackgrounds']
        assert not any(o.get('_name') == 'Bg' for o in result)
        assert warnings[0]['operation'] == 'merge_button_background'
        assert warnings[0]['code'] == 'lua_indirect_access_unverified'
        button, = [o for o in result if o['__type__'] == 'cc.Button']
        target = result[button['_N$target']['__id__']]
        assert target['_name'] == 'Image_Btn'
        host = result[button['node']['__id__']]
        assert [result[r['__id__']]['__type__'] for r in host['_components']] == ['cc.Button']
        assert [result[r['__id__']]['__type__'] for r in target['_components']] == ['cc.Sprite']


def test_plan_and_generated_report_keep_indirect_lua_warning(tmp_path):
    client = tmp_path / 'client'
    ini = client / 'ui/Config/Default/Screen.ini'
    ini.parent.mkdir(parents=True)
    ini.write_text(''.join(f'[{name}]\n' + ''.join(f'{k}={v}\n' for k, v in cfg.items())
                           for name, cfg in fixture().items()), encoding='ascii')
    ini.with_suffix('.lua').write_text('local handle = this:Lookup("", "")\n', encoding='ascii')
    audit = audit_ini(ini, discover_dependencies=True)
    prefab = tmp_path / 'project/assets/Prefab/Screen.prefab'
    plan = create_migration_plan(ConversionOptions(ini, prefab.parent, client), audit, automatic=True)
    warnings = [w for w in plan['warnings'] if w['code'] == 'lua_indirect_access_unverified']
    assert [(w['node'], w['operation']) for w in warnings] == [('Handle', 'collapse_handle')]
    assert plan['automaticReview']['warnings'] == warnings
    assert not any(n['name'] == 'Handle' for n in plan['graphPlan']['nodes'])
    report_path = tmp_path / 'generation.json'
    report = execute_plan(plan, prefab, report_path)
    assert report['ok']
    assert report['status'] == 'needs_review'
    assert all(w in report['warnings'] for w in warnings)
    assert all(w in read_report(report_path)['warnings'] for w in warnings)
    assert not any(o.get('_name') == 'Handle' for o in read_json(prefab))


def test_preserve_hierarchy_disables_automatic_deletions():
    objects, audit = build(fixture())
    audit['lua']['files'] = [{'path': 'screen.lua'}]
    decisions, review = automatic_decisions(objects, audit, preserve_hierarchy=True)
    assert not decisions['collapseHandles']
    assert review['candidates'][0]['reason'] == 'preserve_hierarchy_requested'
    assert review['warnings'] == []


def test_explicit_scroll_content_is_not_folded():
    sections = fixture()
    sections['Btn']['._WndType'] = 'WndScroll'
    sections['Btn']['ScrollHandle'] = 'Handle'
    objects, audit = build(sections)
    audit['lua']['files'] = [{'path': 'screen.lua'}]
    audit['scrolls'] = [{'section': 'Btn'}]
    scrolls, _ = automatic_scrolls(audit)
    assert scrolls['Btn']['content'] == 'Handle'
    decisions, review = automatic_decisions(objects, audit)
    assert not decisions['collapseHandles']
    assert 'reference' in review['candidates'][0]['reason']


def test_dependency_discovery_follows_literals_and_reports_dynamic_calls(tmp_path):
    root = tmp_path / 'client/ui/Config/Default'
    root.mkdir(parents=True)
    ini = root / 'Screen.ini'
    script = tmp_path / 'client/ui/Script/shared'
    script.mkdir(parents=True)
    (root / 'Screen.lua').write_text('require("shared.buttons")\nrequire(moduleName)\n', encoding='utf-8')
    (script / 'buttons.lua').write_text('dofile("details.lua")\n', encoding='utf-8')
    (script / 'details.lua').write_text('local h = frame:Lookup("Handle")\n', encoding='utf-8')
    result = discover_lua_facts(ini, fixture(), [])
    assert len(result['files']) == 3
    assert any('Handle' in e['sections'] for e in result['evidence'])
    assert result['dependencyResolution']['unresolved'][0]['reason'] == 'dynamic_or_unsupported_module_expression'


@pytest.mark.parametrize('layer', ['Lowest', 'Normal1', 'Topmost', 'Topmost2'])
def test_external_ui_layers_are_valid_frame_parents(layer):
    assert graph_facts({'Root': {'._WndType': 'WndFrame', '._Parent': layer}})['roots'] == ['Root']
    assert graph_facts({'Child': {'._WndType': 'Handle', '._Parent': layer}})['missingParents']


def test_infer_client_uses_path_boundary(tmp_path):
    path = tmp_path / 'client/ui/Config/Default/sub/Screen.ini'
    assert infer_client(path) == tmp_path / 'client'
    with pytest.raises(ValueError):
        infer_client(tmp_path / 'wrong/Screen.ini')


def test_pipeline_reports_failure_and_does_not_continue(monkeypatch, tmp_path):
    import ini_to_prefab.pipeline as pipeline
    root = tmp_path / 'client/ui/Config/Default'
    root.mkdir(parents=True)
    ini = root / 'Screen.ini'
    ini.write_text('[Root]', encoding='utf-8')
    monkeypatch.setattr(pipeline, 'verify_tools', lambda: {'ok': True, 'files': []})
    def fail(*args, **kwargs):
        raise RuntimeError('injected audit failure')
    monkeypatch.setattr(pipeline, 'audit_ini', fail)
    monkeypatch.setattr(pipeline, 'prepare_visual_assets', lambda *a: pytest.fail('resources must not run'))
    out = tmp_path / 'output'
    result = automatic_convert(ini, out_root=out)
    assert not result.ok and not result.prefab_path.exists()
    report = read_json(result.report_path)
    assert report['stages']['audit'] == 'failed'
    assert report['error'] == 'injected audit failure'
    before = result.report_path.read_bytes()
    with pytest.raises(FileExistsError):
        automatic_convert(ini, out_root=out)
    assert result.report_path.read_bytes() == before


def test_unmeasured_handle_is_retained():
    objects, audit = build(fixture())
    audit['lua']['files'] = [{'path': 'screen.lua'}]
    audit['layout'] = {'nodes': {'Handle': {'status': 'hidden-prepass'}}}
    decisions, review = automatic_decisions(objects, audit)
    assert not decisions['collapseHandles']
    assert review['candidates'][0]['reason'] == 'layout_not_final'


def test_scroll_does_not_claim_an_external_node_as_its_content():
    sections = fixture()
    sections['Btn']['._WndType'] = 'WndScroll'
    sections['Btn']['ScrollHandle'] = 'Root'
    _, audit = build(sections)
    audit['scrolls'] = [{'section': 'Btn'}]
    decisions, review = automatic_scrolls(audit)
    assert decisions == {}
    assert review[0]['status'] == 'retained'


def test_script_scroll_survives_audit_planning_and_prefab_generation(tmp_path):
    from test_script_scroll_evidence import SOURCE, sections
    from ini_to_prefab.toolkit import call_json

    client = tmp_path / 'client'
    ini = client / 'ui/Config/Default/Panel.ini'
    ini.parent.mkdir(parents=True)
    source = sections()
    source['StaticItems'] = {'._WndType': 'Handle', '._Parent': 'Body'}
    for cfg in source.values():
        cfg.update(Width='100', Height='100')
    source['Body']['EventID'] = '2048'
    source['Grip'].update(Width='10', Height='20')
    source['Rail'].update(Left='80', Width='10')
    ini.write_text(''.join(f'[{name}]\n' + ''.join(f'{key}={value}\n' for key, value in cfg.items())
                           for name, cfg in source.items()), encoding='ascii')
    ini.with_suffix('.lua').write_text(SOURCE, encoding='ascii')
    audit = audit_ini(ini)
    assert [m['track'] for m in audit['scriptScrolls']['matches']] == ['Rail']
    options = ConversionOptions(ini, tmp_path / 'output', client, visual_assets={
        'hdCapabilities': {'interactiveScrollbar': True}, 'fonts': {}, 'inputs': [], 'unknowns': []})
    plan = create_migration_plan(options, audit, automatic=True)
    row = next(r for r in plan['automaticReview']['scrolls'] if r['section'] == 'Rail')
    assert row['status'] == 'selected' and row['binding']['wheelScrollStep'] == 12
    assert row['binding']['targetPaths']['StaticItems'].endswith('/RailContent/StaticItems')
    del audit['scriptScrolls']  # Replay an audit saved before this mapping existed.
    assert create_migration_plan(options, audit)['graphPlan'] == plan['graphPlan']
    prefab = tmp_path / 'Panel.prefab'
    assert execute_plan(plan, prefab, tmp_path / 'report.json')['ok']
    match, = call_json('prefab_tool', 'find', prefab, '--comp', 'cc.Scrollbar')['matches']
    assert match['path'] == 'Panel/Page/Body/Scroll_RailContent/Rail'
