import pytest

from ini_to_prefab.audit import audit_ini
from ini_to_prefab.core import ConversionOptions, create_migration_plan
from ini_to_prefab.planning import execute_plan
from ini_to_prefab.toolkit import call_json
from test_hd_font_schemes import hd_font_project


HEADER = 'ID\tLength\tString\r\n'
GLOBAL = 'Scheme/Case/string.txt'
PRIVATE = 'Scheme/Case/string_Screen.txt'


def write_table(ui, table, rows):
    path = ui / table
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((HEADER + ''.join(f'{key}\t{len(text)}\t{text}\r\n' for key, text in rows)).encode('gbk'))
    return path


@pytest.fixture
def localization_project(hd_font_project):
    source, project, elem = hd_font_project
    component = project.parent / 'engine/cocos2d/core/components/CCLocalization.js'
    component.write_text('cc.Localization tablePath: key:', encoding='ascii')
    label_parser = project / 'packages/creator-luacpp-support/core/parser/Label.js'
    label_parser.write_text('cc.Localization textRef = localized.ref labelText = localized.value', encoding='ascii')
    binding = project / 'packages/localization-editor/binding.js'
    binding.parent.mkdir(parents=True)
    binding.write_text('tables.resolve tablePath cc.ClearFlag', encoding='ascii')
    return source, project, elem.parents[1]


def source_ini(client, controls):
    path = client / 'ui/Config/Default/Screen.ini'
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ['[Screen]', '._WndType=WndFrame', 'Width=200', 'Height=220',
             r'StringTable=ui\Scheme\Case\string_Screen.txt',
             '[TextNodes]', '._WndType=Handle', '._Parent=Screen', 'HandleType=0',
             'Width=200', 'Height=220']
    for i, (name, fields) in enumerate(controls.items()):
        fields = {'._WndType': 'Text', '._Parent': 'TextNodes', 'Width': '150',
                  'Height': '14', 'Top': str(i * 15), **fields}
        lines.extend([f'[{name}]', *(f'{key}={value}' for key, value in fields.items())])
    path.write_bytes(('\r\n'.join(lines) + '\r\n').encode('gbk'))
    return path


def plan_for(path, source, project):
    return create_migration_plan(ConversionOptions(path, project / 'assets/Prefab', source), audit_ini(path))


def test_direct_plan_and_generation_preserve_global_local_and_interactive_table_keys(tmp_path, localization_project):
    source, project, target_ui = localization_project
    for ui in (source / 'ui', target_ui):
        write_table(ui, GLOBAL, [('SHARED', '登录'), ('ESCAPED', r'上一行\n下一行')])
        private = write_table(ui, PRIVATE, [('SHARED', '私有文案')])
    ini = source_ini(source, {
        'Global': {'$Text': 'SHARED', 'TableType': '0'},
        'Private': {'$Text': 'SHARED', 'TableType': '1'},
        'Interactive': {'$Text': 'ESCAPED', 'EventID': '1', 'MultiLine': '1'},
        'Literal': {'$Text': 'SHARED', 'OrgText': '1'},
        'Dynamic': {'$Text': '', 'OrgText': '0'},
        'Edit': {'._WndType': 'WndEdit', '._Parent': 'Screen', '$Text': 'SHARED',
                 '$Placeholder': 'SHARED', 'PlaceholderTableType': '1'},
    })
    plan = plan_for(ini, source, project)
    graph = plan['graphPlan']
    names = {node['key']: node['name'] for node in graph['nodes']}
    mapped = {names[c['node']]: (c['attrs']['tablePath'], c['attrs']['key'])
              for c in graph['components'] if c['type'] == 'cc.Localization'}
    assert mapped == {
        'Global': (GLOBAL, 'SHARED'), 'Private': (PRIVATE, 'SHARED'),
        'Interactive__text': (GLOBAL, 'ESCAPED'),
    }
    labels = {names[c['node']]: c['attrs']['_string'] for c in graph['components'] if c['type'] == 'cc.Label'}
    assert (labels['Global'], labels['Private'], labels['Interactive__text']) == ('登录', '私有文案', '上一行\n下一行')
    assert (labels['Literal'], labels['Dynamic']) == ('SHARED', '')
    assert (labels['TEXT_LABEL'], labels['PLACEHOLDER_LABEL']) == ('登录', '私有文案')
    assert {w['field'] for w in plan['warnings'] if w['code'] == 'hd_localization_static' and
            w['node'] == 'Edit'} == {'$Text', '$Placeholder'}
    assert str(private) in {r['path'] for r in plan['resources']}

    path = tmp_path / 'candidate.prefab'
    result = execute_plan(plan, path, tmp_path / 'result.json')
    assert result['ok'], result
    report = call_json('prefab_tool', 'find', path, '--comp', 'cc.Localization', '--force')
    assert set(mapped) == {item['name'] for item in report['matches']}


def test_missing_and_divergent_rows_preserve_the_existing_static_text(localization_project):
    source, project, target_ui = localization_project
    write_table(source / 'ui', GLOBAL, [('DIFF', 'source text'), ('MISSING_TARGET', 'source text'),
                ('DUP', 'first'), ('DUP', 'second'), ('SAME_DUP', 'same'), ('SAME_DUP', 'same'),
                ('MARKUP', '<KEY Move>'), ('WORD', 'WORD')])
    write_table(target_ui, GLOBAL, [('DIFF', 'target text'), ('MISSING_SOURCE', 'target text'),
                ('DUP', 'first'), ('DUP', 'second'), ('SAME_DUP', 'same'), ('SAME_DUP', 'same'),
                ('MARKUP', '<KEY Move>'), ('WORD', 'WORD')])
    ini = source_ini(source, {
        'Mismatch': {'$Text': 'DIFF'},
        'MissingTarget': {'$Text': 'MISSING_TARGET'},
        'MissingSource': {'$Text': 'MISSING_SOURCE'},
        'Duplicate': {'$Text': 'DUP'},
        'SameDuplicate': {'$Text': 'SAME_DUP'},
        'Markup': {'$Text': 'MARKUP'},
        'Literal': {'$Text': 'WORD', 'OrgText': '2'},
        'WrongTable': {'$Text': 'DIFF', 'TableType': '2'},
    })
    plan = plan_for(ini, source, project)
    graph = plan['graphPlan']
    names = {node['key']: node['name'] for node in graph['nodes']}
    assert [names[c['node']] for c in graph['components'] if c['type'] == 'cc.Localization'] == ['SameDuplicate']
    labels = {names[c['node']]: c['attrs']['_string'] for c in graph['components'] if c['type'] == 'cc.Label'}
    assert (labels['Mismatch'], labels['MissingTarget'], labels['MissingSource']) == ('source text', 'source text', '')
    assert labels['Markup'] == '[Move]'
    assert labels['Literal'] == 'WORD'
    assert {'Mismatch', 'MissingTarget', 'MissingSource', 'Duplicate', 'Markup', 'WrongTable'} <= {
        w['node'] for w in plan['warnings'] if w['code'] == 'hd_localization_static'}


def test_missing_localization_capability_leaves_label_static(localization_project):
    source, project, target_ui = localization_project
    component = project.parent / 'engine/cocos2d/core/components/CCLocalization.js'
    component.unlink()
    for ui in (source / 'ui', target_ui):
        write_table(ui, GLOBAL, [('SHARED', 'static text')])
    ini = source_ini(source, {'Stable': {'$Text': 'SHARED'}})
    components = plan_for(ini, source, project)['graphPlan']['components']
    assert not any(c['type'] == 'cc.Localization' for c in components)
    assert next(c['attrs']['_string'] for c in components if c['type'] == 'cc.Label') == 'static text'
