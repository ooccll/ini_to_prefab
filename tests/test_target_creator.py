from hashlib import sha256

import pytest

from ini_to_prefab.target_creator import load_hd_project
from test_hd_frame_drag import hd_assets


@pytest.mark.parametrize('position, enum, supported', [
    ("['ByDirection', 'MouseSide', 'FollowMouse', 'Fixed'][button.buttonTipsPosition]", 'MouseSide, FollowMouse, Fixed', True),
    ('button.buttonTipsPosition', 'MouseSide=1, FollowMouse=2, Fixed=3', True),
    ('button.buttonTipsPosition', 'MouseSide=1, FollowMouse=3, Fixed=2', False),
    ('1', 'MouseSide=1, FollowMouse=2, Fixed=3', False),
])
def test_hover_tips_require_compatible_exported_positions(tmp_path, position, enum, supported):
    project = hd_assets(tmp_path).parent
    components = project.parent / 'engine/cocos2d/core/components'
    package = project / 'packages/creator-luacpp-support'
    parser = package / 'core/parser'
    (components / 'CCButton.js').write_text(
        'buttonTipsEnabled: {}, buttonTipsText: {}, buttonTipsPosition: {}, buttonTipsKey: {}, buttonTipsTable: {}')
    (components / 'CCToggle.js').write_text("extends: require('./CCButton')")
    (parser / 'Button.js').write_text('exportHoverTips(but_component)')
    (parser / 'Toggle.js').write_text('exportHoverTips(toggle_component)')
    (parser / 'HoverTips.js').write_text(f'tips.position = {position}; tips.content = content; tips.textRef = ref;')
    schema = 'table Button { tips:ButtonTips; } table ButtonTips { position:ButtonTipsPosition; }'
    schema += f' enum ButtonTipsPosition:ubyte {{ ByDirection=0, {enum} }}'
    (package / 'CreatorReader.fbs').write_text(schema)

    manifest = {'inputs': []}
    load_hd_project(project, manifest)
    caps = manifest['hdCapabilities']
    assert caps['buttonHoverTips'] is supported
    assert caps['toggleHoverTips'] is supported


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


@pytest.fixture
def layout_cell_margin_creator(layout_creator):
    dx, sources = layout_creator
    components = sources['engine'].parent
    sources.update(index=components / 'index.js', component=components / 'CCLayoutCellMargin.js',
                   node=sources['layout'].with_name('Node.js'))
    sources['index'].write_text("require('./CCLayoutCellMargin')", encoding='utf-8')
    sources['component'].write_text('''
        cc.Class({name: 'cc.LayoutCellMargin', properties: {
            marginLeft: 0, marginTop: 0, marginRight: 0, marginBottom: 0,
        }});
    ''', encoding='utf-8')
    with sources['engine'].open('a', encoding='utf-8') as engine:
        engine.write('''
            var ext = child.getComponent(CCLayoutCellMargin);
            var edges = [ext.marginLeft, ext.marginTop, ext.marginRight, ext.marginBottom];
            this._doDistributedLayout(withMargins);
        ''')
    sources['node'].write_text('''
        this.parse_layout_margin();
        const ext = getComponent('cc.LayoutCellMargin');
        const side = name => ext['_N$' + name];
        const left = side('marginLeft'), top = side('marginTop');
        const right = side('marginRight'), bottom = side('marginBottom');
        this._properties.layoutMargin = { left, top, right, bottom };
    ''', encoding='utf-8')
    with sources['schema'].open('a', encoding='utf-8') as schema:
        schema.write('''
            table Node { layoutMargin:LayoutMargin; }
            struct LayoutMargin { left:float; top:float; right:float; bottom:float; }
        ''')
    return dx, sources


def test_layout_cell_margin_records_exact_target_inputs(layout_cell_margin_creator):
    dx, sources = layout_cell_margin_creator
    manifest = {'inputs': []}
    assert load_hd_project(dx, manifest)
    assert manifest['hdCapabilities']['layoutCellMargin']
    fingerprints = {item['path']: item['sha256'] for item in manifest['inputs']}
    for part in ('index', 'component', 'engine', 'node', 'schema'):
        path = sources[part]
        assert fingerprints[str(path.resolve())] == sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize('part, token', [
    ('index', "require('./CCLayoutCellMargin')"),
    ('component', 'marginBottom:'),
    ('engine', 'this._doDistributedLayout(withMargins)'),
    ('node', 'this.parse_layout_margin()'),
    ('node', "side('marginTop')"),
    ('schema', 'layoutMargin:LayoutMargin;'),
])
def test_layout_cell_margin_requires_engine_and_export_support(layout_cell_margin_creator, part, token):
    dx, sources = layout_cell_margin_creator
    path = sources[part]
    path.write_text(path.read_text(encoding='utf-8').replace(token, ''), encoding='utf-8')
    manifest = {'inputs': []}
    assert load_hd_project(dx, manifest)
    assert not manifest['hdCapabilities']['layoutCellMargin']
    assert manifest['hdCapabilities']['layoutArrangement']


def test_old_layout_arrangement_does_not_offer_cell_margins(layout_creator):
    dx, _ = layout_creator
    manifest = {'inputs': []}
    assert load_hd_project(dx, manifest)
    assert manifest['hdCapabilities']['layoutArrangement']
    assert not manifest['hdCapabilities']['layoutCellMargin']
    assert not manifest['hdCapabilities']['layoutWrap']


def test_wrap_requires_engine_widget_parser_and_schema_and_probes_fonts_separately(layout_creator):
    dx, sources = layout_creator
    core = sources['engine'].parent.parent
    additions = {
        sources['engine']: '''WRAP: 4, this._doWrapLayout() this.wrapRowReverse this.wrapItemVerticalAlign
            _wrapRowReverse: -1, _wrapItemVerticalAlign: 2, this.horizontalDirection this.verticalDirection
            getInlineMetrics(label) item.label._creatorInlineLayout = layout''',
        core / 'base-ui/CCWidgetManager.js': '''type === types.WRAP containerWrite: container ? HEIGHT : 0
            assembler.getInlineMetrics(label)''',
        sources['layout']: '''WRAP_LAYOUT = 4 layoutType: component._N$layoutType,
            wrapRowReverse: component._wrapRowReverse, wrapItemVerticalAlign: component._wrapItemVerticalAlign''',
        sources['schema']: '''Wrap = 4, wrapRowReverse:byte = -1; wrapItemVerticalAlign:ubyte = 2;
            bitmapSpacingX:float = 0;''',
        core / 'components/CCLabel.js': 'this._creatorInlineLayout.owner._doLayoutDirty()',
        sources['layout'].with_name('Label.js'): '''Label.OVERFLOW_TYPE[component._N$overflow]
            'enableWrap', '_enableWrapText' bitmapSpacingX = Number.isFinite(component._spacingX)''',
        core / 'renderer/utils/label/ttf.js': 'getInlineMetrics (comp) Overflow.NONE this._calculateInlineFont()',
        core / 'renderer/utils/label/bmfont.js': 'getInlineMetrics (comp) Overflow.NONE this._alignInlineText( comp.spacingX',
    }
    for path, content in additions.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a', encoding='utf8') as file:
            file.write(content)

    def capabilities():
        manifest = {'inputs': []}
        assert load_hd_project(dx, manifest)
        return tuple(manifest['hdCapabilities'][k] for k in ('layoutWrap', 'layoutWrapTTF', 'layoutWrapBMFont'))

    assert capabilities() == (True, True, True)
    for path in additions:
        original = path.read_bytes()
        path.write_bytes(b'')
        if path.name == 'ttf.js':
            assert capabilities() == (True, False, True)
        elif path.name == 'bmfont.js':
            assert capabilities() == (True, True, False)
        elif path.name in ('CCLabel.js', 'Label.js'):
            assert capabilities() == (True, False, False)
        else:
            assert capabilities() == (False, False, False)
        path.write_bytes(original)


@pytest.mark.parametrize('tables', [(), ('Widget',), ('WidgetSizeAnchor',), ('Widget', 'WidgetSizeAnchor')])
def test_fullscreen_position_and_size_require_their_own_export_fields(layout_creator, tables):
    dx, sources = layout_creator
    component = sources['engine'].with_name('CCWidget.js')
    manager = component.parent.parent / 'base-ui/CCWidgetManager.js'
    manager.parent.mkdir()
    component.write_text('targetType: {}, sizeAnchorTargetType: {}, sizeAnchorWidth: false, sizeAnchorHeight: false, '
                         'sizeAnchorWidthOffset: 0, sizeAnchorHeightOffset: 0')
    manager.write_text('全屏: 1; usesFullscreenTarget(widget); usesFullscreenSizeAnchor(widget); '
                       'alignSizeAnchor(widget); getFullscreenBounds(widget); cc.visibleRect;', encoding='utf8')
    parser = sources['layout'].with_name('Node.js')
    parser.write_text("""const fullscreenTargetType = 1;
        const offsets = [data.sizeAnchorWidthOffset, data.sizeAnchorHeightOffset];
        if (data['_N$targetType'] === fullscreenTargetType) widget.targetType = 'Fullscreen';
        if (data['_N$sizeAnchorTargetType'] === fullscreenTargetType) widget.sizeAnchor.targetType = 'Fullscreen';
    """)
    field = 'targetType:WidgetTargetType = Node;'
    sources['schema'].write_text('enum WidgetTargetType:byte { Node = 0, Fullscreen = 1 }\n'
                                 f'table Widget {{ sizeAnchor:WidgetSizeAnchor; {field if "Widget" in tables else ""} }}\n'
                                 f'table WidgetSizeAnchor {{ {field if "WidgetSizeAnchor" in tables else ""} }}')
    manifest = {'inputs': []}
    load_hd_project(dx, manifest)
    assert manifest['hdCapabilities']['widgetFullscreenPosition'] == ('Widget' in tables)
    assert manifest['hdCapabilities']['widgetFullscreenSize'] == ('WidgetSizeAnchor' in tables)
