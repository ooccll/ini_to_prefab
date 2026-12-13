import json
from pathlib import Path
import subprocess

import pytest

from ini_to_prefab import pipeline
from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT
from ini_to_prefab.toolkit import call_json, sha256
from test_hd_frame_drag import source_ini


def ref(key):
    return {'$ref': key}


def authored_prefab(path, *, variable_node='Action', clip=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    graph = {
        'kind': 'prefab-create-plan', 'root': 'root',
        'nodes': [{'key': 'root', 'name': 'OldRoot', 'parent': None},
                  {'key': 'handle', 'name': 'BoundHandle', 'parent': 'root'},
                  {'key': 'wrapper', 'name': 'OldGroup', 'parent': 'root'},
                  {'key': 'action', 'name': variable_node, 'parent': 'wrapper'}],
        'components': [
            {'key': 'bind', 'type': 'cc.LuaBind', 'node': 'root', 'attrs': {
                'scriptPath': 'Lua/UI/Test.lua', 'bFirstOnEnter': False, 'variables': [ref('actionVar')],
                'constVariables': [ref('const')], 'variablesTable': [ref('table')], 'animNode': ref('handle'),
                'fadeInClips': [{'__uuid__': clip}] if clip else [], 'fadeOutClips': []}},
            {'key': 'subBind', 'type': 'cc.LuaBind', 'node': 'handle', 'attrs': {
                'scriptPath': 'Lua/UI/Child.lua', 'variables': [], 'constVariables': [], 'variablesTable': []}}],
        'objects': [
            {'key': 'actionVar', 'type': 'cc.LuaVariable',
             'attrs': {'name': 'Confirm', 'type': 3, '_node': ref('action')}},
            {'key': 'const', 'type': 'cc.LuaConstVariable', 'attrs': {'name': 'Mode', 'value': '选择'}},
            {'key': 'table', 'type': 'cc.LuaVariableTable', 'attrs': {
                'tableName': 'controls', 'luaVariableTable': [ref('handleVar'), ref('actionVar')]}},
            {'key': 'handleVar', 'type': 'cc.LuaVariable',
             'attrs': {'name': 'Panel', 'type': 0, '_node': ref('handle')}},
        ]}
    return call_json('prefab_tool', 'create', path, '--plan', '-', '--force', '--allow-unknown', request=graph)


def conversion(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    client, ini = source_ini(tmp_path, {})
    with ini.open('a', encoding='ascii') as stream:
        stream.write('[BoundHandle]\n._WndType=Handle\n._Parent=Screen\nWidth=20\nHeight=20\n')
    assets = tmp_path / 'project/assets'
    options = dict(client_root=client, prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas')
    return ini, assets / 'Prefab/Screen.prefab', options


@pytest.mark.parametrize('subdirectory', ['', 'MessageBox'])
def test_publish_preserves_lua_bind_graph_and_external_clips_across_rebuilds(tmp_path, monkeypatch, subdirectory):
    ini, prefab, options = conversion(tmp_path, monkeypatch)
    assets = prefab.parent.parent
    if subdirectory:
        nested_ini = options['client_root'] / 'ui/Config/Default' / subdirectory / ini.name
        nested_ini.parent.mkdir(parents=True)
        ini.rename(nested_ini)
        ini = nested_ini
        prefab = prefab.parent / subdirectory / prefab.name
    clip = assets / 'Animation/Fade.anim'
    clip.parent.mkdir(parents=True)
    clip.write_text(json.dumps({'__type__': 'cc.AnimationClip', '_name': 'Fade'}))
    clip_uuid = '11111111-1111-4111-8111-111111111111'
    clip.with_suffix('.anim.meta').write_text(json.dumps({'uuid': clip_uuid, 'importer': 'animation-clip'}))
    old = authored_prefab(prefab, clip=clip_uuid)
    output = pipeline.automatic_convert(ini, **options)
    assert output.ok, output.report.get('error')
    assert not any(w['code'] == 'lua_bind_type_mismatch' for w in output.report['warnings'])
    summary = output.report['luaBindMerge']
    assert (summary['components'], summary['valueObjects']) == (2, 4)
    assert summary['assets'] == {clip_uuid: 'Animation/Fade.anim'}
    assert output.report['finalValidation']['animationFrames']['clips'] == 1
    objects = call_json('prefab_tool', 'info', prefab, '--id', 'all')['objects']
    def deref(ref):
        return objects[ref['__id__']]
    root = deref(objects[0]['data'])
    bind, = [c for c in map(deref, root['_components']) if c['__type__'] == 'cc.LuaBind']
    assert bind['scriptPath'] == 'Lua/UI/Test.lua' and bind['bFirstOnEnter'] is False
    assert deref(bind['animNode'])['_name'] == 'BoundHandle'
    assert bind['fadeInClips'] == [{'__uuid__': clip_uuid}]
    action = deref(bind['variables'][0])
    assert action['name'] == 'Confirm' and action['type'] == 3
    assert action['_node']['__id__'] != old['ids']['action']
    assert deref(action['_node'])['_name'] == 'Action'
    table = deref(bind['variablesTable'][0])
    assert table['tableName'] == 'controls'
    assert deref(table['luaVariableTable'][0])['_node'] == bind['animNode']
    assert table['luaVariableTable'][1] == bind['variables'][0]
    assert deref(bind['constVariables'][0])['value'] == '选择'
    assert not any(obj.get('_name') == 'OldGroup' for obj in objects)
    before = sha256(prefab)
    again = pipeline.automatic_convert(ini, generate_prefab_meta=False, **options)
    assert again.ok, again.report.get('error')
    assert sha256(prefab) == before

    project = DEFAULT_ASSETS_ROOT.parent
    if (project / 'packages/creator-luacpp-support').is_dir():
        script = Path(__file__).with_name('verify_hd_export.js')
        run = subprocess.run(['node', str(script), str(prefab), str(project), str(assets)],
                             capture_output=True, encoding='utf-8', timeout=90)
        assert run.returncode == 0, run.stderr
        exported = json.loads(run.stdout)['root']['object']['luaBind']
        assert exported['scriptPath'] == bind['scriptPath']
        assert exported['variables'][0] == {'nodePath': 'Action', 'nodeName': 'Confirm', 'nodeType': 'Button'}
        assert exported['variablesTable'][0]['luaVariableTable'][0]['nodePath'] == 'BoundHandle'
        assert exported['fadeInClipNameList'] == ['Fade']


@pytest.mark.parametrize('name, clip', [('MissingAction', None), ('Action', 'unknown-clip')])
def test_unresolved_authored_binding_leaves_destination_intact(tmp_path, monkeypatch, name, clip):
    ini, prefab, options = conversion(tmp_path, monkeypatch)
    authored_prefab(prefab, variable_node=name, clip=clip)
    before = sha256(prefab)
    result = pipeline.automatic_convert(ini, **options)
    assert not result.ok and 'LuaBind' in result.report['error'] and (clip or name) in result.report['error']
    assert sha256(prefab) == before
    assert not prefab.with_suffix('.prefab.meta').exists()


def test_stable_file_id_wins_and_a_duplicate_name_alone_cannot_rebind(tmp_path, monkeypatch):
    ini, prefab, options = conversion(tmp_path, monkeypatch)
    authored_prefab(prefab)
    first = pipeline.automatic_convert(ini, **options)
    assert first.ok, first.report
    action, = call_json('prefab_tool', 'find', prefab, '--name', '^Action$')['matches']
    call_json('prefab_tool', 'set', prefab, '--id', action['id'], '--attr', '_name', '--value', 'Edited', '--force')
    again = pipeline.automatic_convert(ini, **options)
    assert again.ok, again.report
    data = call_json('prefab_tool', 'info', prefab, '--id', 'all')['objects']
    variable, = [v for v in data if v['__type__'] == 'cc.LuaVariable' and v['name'] == 'Confirm']
    assert data[variable['_node']['__id__']]['_name'] == 'Action'

    # Drop the stable identity and put the referenced node under another parent.
    # A second old node still owns the original relative path.
    index = variable['_node']['__id__']
    info = data[index]['_prefab']['__id__']
    call_json('prefab_tool', 'set', prefab, '--id', info, '--attr', 'fileId', '--value', 'A' * 22, '--force')
    call_json('prefab_tool', 'move', prefab, '--id', index, '--parent', 'Screen/BoundHandle', '--force')
    call_json('prefab_tool', 'add-node', prefab, '--parent', 'Screen', '--name', 'Action', '--force')
    before = sha256(prefab)
    failed = pipeline.automatic_convert(ini, **options)
    assert not failed.ok and '无法唯一匹配' in failed.report['error'] and 'Confirm' in failed.report['error']
    assert sha256(prefab) == before


def test_hidden_type_mismatches_warn_and_preserve_variables_and_table(tmp_path, monkeypatch):
    ini, prefab, options = conversion(tmp_path, monkeypatch)
    old = authored_prefab(prefab)
    for key, kind in [('actionVar', '2'), ('handleVar', '1')]:
        call_json('prefab_tool', 'set', prefab, '--id', old['ids'][key], '--attr', 'type', '--value', kind, '--force')
    messages = []
    result = pipeline.automatic_convert(ini, progress=messages.append, **options)
    assert result.ok, result.report.get('error')
    warnings = [w for w in result.report['warnings'] if w['code'] == 'lua_bind_type_mismatch']
    assert [(w['variable'], w['node'], w['declaredType']) for w in warnings] == [
        ('Confirm', 'Action', 'cc.Label'), ('Panel', 'BoundHandle', 'cc.Sprite')]
    assert 'cc.Button' in warnings[0]['actualComponents']
    assert sum('LuaBind' in line and 'cc.Label' in line and 'Confirm' in line for line in messages) == 1

    objects = call_json('prefab_tool', 'info', prefab, '--id', 'all')['objects']
    bind, = [o for o in objects if o.get('scriptPath') == 'Lua/UI/Test.lua']
    table = objects[bind['variablesTable'][0]['__id__']]
    assert table['luaVariableTable'][1] == bind['variables'][0]
    for ref, name, kind, node_name, missing in [
        (bind['variables'][0], 'Confirm', 2, 'Action', 'cc.Label'),
        (table['luaVariableTable'][0], 'Panel', 1, 'BoundHandle', 'cc.Sprite'),
    ]:
        variable = objects[ref['__id__']]
        node = objects[variable['_node']['__id__']]
        assert (variable['name'], variable['type'], node['_name']) == (name, kind, node_name)
        assert missing not in {objects[c['__id__']]['__type__'] for c in node['_components']}


def test_invalid_local_id_still_blocks_publication(tmp_path, monkeypatch):
    ini, prefab, options = conversion(tmp_path, monkeypatch)
    variable = authored_prefab(prefab)['ids']['actionVar']
    call_json('prefab_tool', 'set', prefab, '--id', variable, '--attr', '_node', '--value', '{"__id__":-1}', '--force')
    before = sha256(prefab)
    failed = pipeline.automatic_convert(ini, **options)
    assert not failed.ok and '无效对象引用 -1' in failed.report['error'] and sha256(prefab) == before
