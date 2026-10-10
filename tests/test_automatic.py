from collections import OrderedDict
from pathlib import Path
import pytest

from ini_to_prefab.automatic import automatic_decisions, automatic_scrolls
from ini_to_prefab.audit import discover_lua_facts, graph_facts
from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.planning import simplify
from ini_to_prefab.pipeline import automatic_convert, infer_client
from ini_to_prefab.toolkit import read_json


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
    assert 'luaReviewed' not in decisions['collapseHandles'][0]


@pytest.mark.parametrize('properties', [{'HandleType': '3'}, {'LockShowAndHide': '1'}, {'EventID': '1'}, {'AnchorDst': 'Btn'}])
def test_automatic_retains_behavioral_handles(properties):
    sections = fixture()
    sections['Handle'].update(properties)
    objects, audit = build(sections)
    decisions, review = automatic_decisions(objects, audit)
    assert decisions['collapseHandles'] == []
    assert review['candidates'][0]['status'] == 'retained'
    assert review['candidates'][0]['reason']


def test_automatic_does_not_treat_absent_direct_lua_hits_as_proof():
    objects, audit = build(fixture())
    audit['lua']['files'] = [{'path': 'screen.lua'}]
    decisions, review = automatic_decisions(objects, audit)
    assert not decisions['collapseHandles']
    assert review['candidates'][0]['reason'] == 'lua_indirect_bindings_not_proven_safe'
    with pytest.raises(ValueError, match='luaReviewed'):
        simplify(objects, audit, {'collapseHandles': [{'section': 'Handle', 'reason': 'test', 'staticReviewed': True}]})


def test_preserve_hierarchy_disables_automatic_deletions():
    objects, audit = build(fixture())
    decisions, review = automatic_decisions(objects, audit, preserve_hierarchy=True)
    assert not decisions['collapseHandles']
    assert review['candidates'][0]['reason'] == 'preserve_hierarchy_requested'


def test_explicit_scroll_content_is_not_folded():
    sections = fixture()
    sections['Btn']['._WndType'] = 'WndScroll'
    sections['Btn']['ScrollHandle'] = 'Handle'
    objects, audit = build(sections)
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


def test_pipeline_validates_canvas_before_starting(tmp_path):
    with pytest.raises(ValueError, match='positive'):
        automatic_convert(tmp_path / 'no.ini', canvas=(0, 100), out_root=tmp_path / 'output')
    assert not (tmp_path / 'output').exists()


def test_unmeasured_handle_is_retained():
    objects, audit = build(fixture())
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
