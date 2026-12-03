import pytest

from ini_to_prefab.target_creator import load_hd_project


@pytest.fixture
def layout_creator(tmp_path):
    creator = tmp_path / 'Tools/CocosCreator'
    dx = creator / 'project_hd'
    package = dx / 'packages/creator-luacpp-support'
    sources = {
        'engine': creator / 'engine/cocos2d/core/components/CCLayout.js',
        'layout': package / 'core/parser/Layout.js',
        'scroll': package / 'core/parser/ScrollView.js',
        'schema': package / 'CreatorReader.fbs',
    }
    files = {
        dx / 'project.json': '{"ui_solution":"hd","version":"2.4.9"}',
        creator / 'engine/package.json': '{"version":"2.4.9"}',
        sources['engine']: '''
            CENTER: 2, SPACE_AROUND: 1,
            spacingModeX: {}, spacingModeY: {},
            HorizontalDirection.CENTER; VerticalDirection.CENTER;
        ''',
        sources['layout']: '''
            spacingModeX: component._N$spacingModeX,
            spacingModeY: component._N$spacingModeY,
            horizontalDirection: component._N$horizontalDirection,
            verticalDirection: component._N$verticalDirection,
            Object.assign(this._properties, Layout.arrangementProperties(lay_component));
        ''',
        sources['scroll']: '''
            const innerContainerInfo = Layout.arrangementProperties(lay_component);
            this._properties.innerContainerInfo = innerContainerInfo;
        ''',
        sources['schema']: 'table Layout { spacingModeX:int = 0; spacingModeY:int = 0; }',
    }
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    return dx, sources


def test_layout_arrangement_capability_tracks_target_sources(layout_creator):
    dx, sources = layout_creator
    manifest = {'inputs': []}
    assert load_hd_project(dx, manifest)
    assert manifest['hdCapabilities']['layoutArrangement']
    assert {str(path.resolve()) for path in sources.values()} <= {item['path'] for item in manifest['inputs']}

    vk = dx.rename(dx.with_name('project'))
    vk_manifest = {'inputs': []}
    assert load_hd_project(vk, vk_manifest) is None
    assert 'hdCapabilities' not in vk_manifest


@pytest.mark.parametrize('part, token', [
    ('engine', 'VerticalDirection.CENTER'),
    ('layout', 'spacingModeY: component._N$spacingModeY'),
    ('scroll', 'Layout.arrangementProperties(lay_component)'),
    ('schema', 'spacingModeX:int = 0;'),
])
def test_layout_arrangement_requires_engine_and_export_support(layout_creator, part, token):
    dx, sources = layout_creator
    path = sources[part]
    path.write_text(path.read_text(encoding='utf-8').replace(token, ''), encoding='utf-8')
    manifest = {'inputs': []}
    assert load_hd_project(dx, manifest)
    assert not manifest['hdCapabilities']['layoutArrangement']
