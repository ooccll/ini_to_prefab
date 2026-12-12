"""Resolve the installed HD authoring project independently of the source client."""
import hashlib
import json
import re
from pathlib import Path

from .default_paths import DEFAULT_ASSETS_ROOT, DEFAULT_FONT_ROOT


def creator_project_for_fonts(project_root, imported_font_root):
    if project_root is not None:
        return Path(project_root).resolve()
    if imported_font_root is None:
        return DEFAULT_ASSETS_ROOT.parent
    fonts = Path(imported_font_root).absolute()
    if fonts.parent.name.casefold() == 'assets' and fonts.name.casefold() == 'fonts':
        return fonts.parent.parent
    if fonts.resolve() == DEFAULT_FONT_ROOT.resolve():
        return DEFAULT_ASSETS_ROOT.parent
    return None


class HdCreator:
    def __init__(self, project, manifest, publication):
        self.project = project
        self.engine = project.parent / 'engine'
        self.resources = project.parent.parents[1] / 'JX3Native/ui'
        self.manifest = manifest
        self.publication = publication
        self.snapshots = {}

    def record_inputs(self, hashes):
        for path, digest in hashes.items():
            path = path.resolve()
            if self.publication and self.publication.watch(path) != digest:
                raise RuntimeError(f'目标工程配置在转换期间发生变化: {path}')
            if path not in self.snapshots:
                self.manifest['inputs'].append({'path': str(path), 'sha256': digest})
            elif self.snapshots[path] != digest:
                raise RuntimeError(f'目标工程配置在转换期间发生变化: {path}')
            self.snapshots[path] = digest

    def read_inputs(self, paths):
        """Record the exact bytes used for feature detection, planning and publication."""
        data = {Path(path).resolve(): Path(path).read_bytes() for path in paths}
        self.record_inputs({path: hashlib.sha256(raw).hexdigest() for path, raw in data.items()})
        return data

    def record_absence(self, path):
        if path.exists() or (self.publication and self.publication.watch(path) is not None):
            raise RuntimeError(f'资源输入在转换期间发生变化: {path}')
        absence = {'path': str(path), 'absent': True, 'sha256': None}
        if absence not in self.manifest['inputs']:
            self.manifest['inputs'].append(absence)

    def supports(self, required):
        """Check the fields actually read by this installed engine/exporter pair."""
        if not all(path.is_file() for path in required):
            return False
        sources = self.read_inputs(required)
        return all(all(token.encode() in sources[path.resolve()] for token in tokens)
                   for path, tokens in required.items())

    def _supports_tip_position(self, exporter, schema):
        sources = self.read_inputs([exporter, schema])
        code = sources[exporter.resolve()]
        if b"'MouseSide', 'FollowMouse', 'Fixed'" in code:
            return True  # Older exporters translate the selected position to a name.
        definition = sources[schema.resolve()]
        if b'button.buttonTipsPosition' not in code or not re.search(rb'\bposition\s*:\s*ButtonTipsPosition\b', definition):
            return False
        # Numeric exporters pass the component value through to FlatBuffers.
        enum = re.search(rb'\benum\s+ButtonTipsPosition\s*:\s*\w+\s*\{([^}]*)\}', definition)
        if not enum:
            return False
        values = dict(re.findall(rb'\b(\w+)\s*=\s*(\d+)\b', enum[1]))
        return (values.get(b'MouseSide'), values.get(b'FollowMouse'), values.get(b'Fixed')) == (b'1', b'2', b'3')

    def prepare_bindings(self, client, sections_by_root, scheme_ids):
        from .hd_fonts import prepare_schemes
        from .hd_hit_area import prepare_hit_areas
        from .hd_localization import prepare_localization
        from .hd_rich_text import rich_scheme_ids
        from .hd_shadow import prepare_shadow_fill
        from .hd_toggle_images import prepare_transparent_page_frame
        prepare_localization(self, self.manifest, client, sections_by_root)
        if scheme_ids:
            prepare_schemes(self, self.manifest, client, scheme_ids | rich_scheme_ids(self.manifest))
        prepare_hit_areas(self, self.manifest, client, sections_by_root)
        prepare_shadow_fill(self, self.manifest, sections_by_root)
        prepare_transparent_page_frame(self, self.manifest, sections_by_root)

    def capabilities(self):
        components = self.engine / 'cocos2d/core/components'
        widget_manager = self.engine / 'cocos2d/core/base-ui/CCWidgetManager.js'
        exporter = self.project / 'packages/creator-luacpp-support'
        parser = exporter / 'core/parser'
        schema = exporter / 'CreatorReader.fbs'
        drag_reader = self.supports({
            parser / 'Button.js': ('getNativeFreeDrag(buttonExt)',),
            parser / 'DragBindings.js': ('extension._freedrag', 'extension.freedrag'),
        })
        toggle_owner = self.supports({
            components / 'CCToggle.js': ("extends: require('./CCButton')", 'checkedNormalFontSchemeId:'),
            components / 'CCButton.js': ('labelTransTarget:', 'normalFontSchemeId:'),
            parser / 'Toggle.js': ('FontSchemes.stateSource(', 'toggleStates(source)', 'checkedNormalFontSchemeId', 'buttonTransList'),
            parser / 'FontSchemes.js': ('toggle.labelTransTarget', 'ext.labelTransTarget', 'return toggle'),
        })
        tip_exporter = parser / 'HoverTips.js'
        tip_fields = self.supports({
            components / 'CCButton.js': ('buttonTipsEnabled:', 'buttonTipsText:', 'buttonTipsPosition:', 'buttonTipsKey:', 'buttonTipsTable:'),
            tip_exporter: ('tips.textRef', 'tips.content'),
            schema: ('tips:ButtonTips;',),
        }) and self._supports_tip_position(tip_exporter, schema)
        button_tips = tip_fields and self.supports({parser / 'Button.js': ('exportHoverTips(but_component',)})
        toggle_tips = tip_fields and self.supports({
            components / 'CCToggle.js': ("extends: require('./CCButton')",),
            parser / 'Toggle.js': ('exportHoverTips(toggle_component',),
        })
        hover_anim_fields = self.supports({
            components / 'CCButton.js': ('hoverFrameAnimEnabled:', 'hoverFrameAnimAtlas:',
                                        'hoverFrameAnimGroup:', 'hoverFrameAnimPlayCount:', 'hoverFrameAnimSpeed:'),
            parser / 'HoverFrameAnim.js': ('animationGroups(meta.subMetas)', 'return { frames, playCount, speed }'),
            self.project / 'packages/_common/lib/atlas-animation-groups.js': ('Number.isSafeInteger(index)',),
            schema: ('table HoverFrameAnim', 'hoverFrameAnim:HoverFrameAnim;'),
        })
        drag_marker = self.supports({
            components / 'index.js': ("require('./CCButtonTargetDrag')",),
            components / 'CCButtonTargetDrag.js': ("name: 'cc.ButtonTargetDrag'", 'dragTarget:'),
            parser / 'ConvertFireToJson.js': ("require('./DragBindings').prepare",),
            parser / 'DragBindings.js': ("'cc.ButtonTargetDrag'", 'drag.dragTarget', 'appendLuaBind'),
        })
        node_load = self.supports({
            components / 'index.js': ("require('./CCNodeLoadPrefabEditorOnly')",),
            components / 'CCNodeLoadPrefabEditorOnly.js': ("name: 'cc.NodeLoadPrefab-EditorOnly'",
                                                           'Flags.EditorOnly', 'prefabPath:'),
            parser / 'ConvertFireToJson.js': ("'cc.NodeLoadPrefab-EditorOnly'", 'owner._components.filter'),
        })
        alpha_marker = self.supports({
            components / 'index.js': ("require('./CCFollowGlobalUIAlpha')",),
            components / 'CCFollowGlobalUIAlpha.js': ("name: 'cc.FollowGlobalUIAlpha'",),
            parser / 'Node.js': ('this._properties.followGlobalUIAlpha', "'cc.FollowGlobalUIAlpha'", '_enabled'),
            schema: ('followGlobalUIAlpha:bool',),
        })
        alpha_widget = not alpha_marker and self.supports({
            components / 'CCWidget.js': ('followGlobalUIAlpha:',),
            parser / 'Widget.js': ('data.followGlobalUIAlpha',),
            parser / 'Node.js': ('this._properties.followGlobalUIAlpha',),
            schema: ('followGlobalUIAlpha:bool',),
        })

        def fullscreen_target(field, table, exported_field, manager_reader):
            if not self.supports({
                components / 'CCWidget.js': (field + ':',),
                widget_manager: (manager_reader, '全屏: 1', 'getFullscreenBounds(widget)', 'cc.visibleRect'),
                parser / 'Node.js': ("data['_N$" + field + "'] === fullscreenTargetType",
                                     exported_field + " = 'Fullscreen'", 'const fullscreenTargetType = 1'),
                schema: ('WidgetTargetType',),
            }):
                return False
            definition = self.read_inputs([schema])[schema.resolve()]
            pattern = rb'\btable\s+' + table + rb'\s*\{[^}]*\btargetType\s*:\s*WidgetTargetType\s*=\s*Node\s*;'
            enum = rb'\benum\s+WidgetTargetType\s*:\s*\w+\s*\{[^}]*\bFullscreen\s*=\s*1\b'
            return bool(re.search(pattern, definition) and re.search(enum, definition))

        size_anchor_fields = self.supports({
            components / 'CCWidget.js': ('sizeAnchorWidth:', 'sizeAnchorHeight:', 'sizeAnchorWidthOffset:', 'sizeAnchorHeightOffset:'),
            widget_manager: ('alignSizeAnchor',),
            parser / 'Node.js': ('data.sizeAnchorWidthOffset', 'data.sizeAnchorHeightOffset'),
            schema: ('sizeAnchor:WidgetSizeAnchor;',),
        })
        wrap = self.supports({
            components / 'CCLayout.js': ('WRAP: 4', 'this._doWrapLayout()', 'this.wrapRowReverse',
                                          '_wrapRowReverse:', '_wrapItemVerticalAlign:', 'this.wrapItemVerticalAlign',
                                          'this.horizontalDirection', 'this.verticalDirection'),
            widget_manager: ('type === types.WRAP', 'containerWrite: container ? HEIGHT : 0'),
            parser / 'Layout.js': ('WRAP_LAYOUT = 4', 'layoutType: component._N$layoutType',
                                   'horizontalDirection: component._N$horizontalDirection',
                                   'verticalDirection: component._N$verticalDirection',
                                   'wrapRowReverse: component._wrapRowReverse',
                                   'wrapItemVerticalAlign: component._wrapItemVerticalAlign',
                                   'Object.assign(this._properties, Layout.arrangementProperties(lay_component))'),
            parser / 'ScrollView.js': ('Layout.arrangementProperties(lay_component)',),
            schema: ('Wrap = 4', 'wrapRowReverse:byte = -1;', 'wrapItemVerticalAlign:ubyte = 2;'),
        })
        inline = wrap and self.supports({
            components / 'CCLayout.js': ('getInlineMetrics(label)', 'item.label._creatorInlineLayout ='),
            components / 'CCLabel.js': ('this._creatorInlineLayout.owner._doLayoutDirty()',),
            widget_manager: ('assembler.getInlineMetrics(label)',),
            parser / 'Label.js': ('Label.OVERFLOW_TYPE[component._N$overflow]', "'enableWrap', '_enableWrapText'"),
        })
        assemblers = components.parent / 'renderer/utils/label'
        return {
            'layoutWrap': wrap,
            'layoutWrapTTF': inline and self.supports({
                assemblers / 'ttf.js': ('getInlineMetrics (comp)', 'Overflow.NONE', 'this._calculateInlineFont()'),
            }),
            'layoutWrapBMFont': inline and self.supports({
                assemblers / 'bmfont.js': ('getInlineMetrics (comp)', 'Overflow.NONE', 'this._alignInlineText(',
                                           'comp.spacingX'),
                parser / 'Label.js': ('bitmapSpacingX = Number.isFinite(component._spacingX)',),
                schema: ('bitmapSpacingX:float = 0;',),
            }),
            'spriteExt': self.supports({
                components / 'CCSpriteExt.js': ("name: 'cc.SpriteExt'", 'sync:', 'flippedX:', 'flippedY:',
                                               'bBackgroundBlur:'),
            }),
            'spriteBackgroundBlur': self.supports({
                components / 'CCSpriteExt.js': ("name: 'cc.SpriteExt'", 'bBackgroundBlur:'),
                parser / 'Sprite.js': ("'cc.SpriteExt'",
                                        "add_property_bool('bBackgroundBlur', 'bBackgroundBlur', extComp)"),
                exporter / 'CreatorReader.fbs': ('bBackgroundBlur:bool = false;',),
            }),
            'buttonTouch': self.supports({
                components / 'CCButtonExt.js': ('freedrag:', 'swallowTouches:', 'touchDownHideTips:', 'clickSound:'),
                parser / 'Button.js': ('buttonExt.swallowTouches',
                                       'buttonExt.touchDownHideTips', 'buttonExt.clickSound'),
            }) and (drag_reader or self.supports({parser / 'Button.js': ('buttonExt.freedrag',)})),
            'targetDrag': drag_marker,
            # Older saved visual-assets reports used targetDrag for ButtonExt.
            'buttonTargetDrag': drag_marker,
            'targetDragExportRequiresLuaBind': self.supports({
                parser / 'ConvertFireToJson.js': ("require('./DragBindings').prepare",),
                parser / 'DragBindings.js': ('rootBinds.length !== 1', 'rootBinds[0].scriptPath.trim()'),
            }),
            'hoverTips': button_tips or toggle_tips,
            'buttonHoverTips': button_tips,
            'toggleHoverTips': toggle_tips,
            'buttonHoverFrameAnim': hover_anim_fields and self.supports({
                parser / 'Button.js': ('exportHoverFrameAnim(but_component',),
            }),
            'toggleHoverFrameAnim': hover_anim_fields and self.supports({
                components / 'CCToggle.js': ("extends: require('./CCButton')",),
                parser / 'Toggle.js': ('exportHoverFrameAnim(toggle_component',),
            }),
            'buttonHitPolygon': self.supports({
                components / 'CCButton.js': ('buttonHitPolygonEnabled:', 'buttonHitPolygon:'),
                parser / 'Button.js': ('polygonForStorage(but_component.buttonHitPolygon)',),
                self.project / 'packages/button-hit-area/geometry.js': ('polygonForStorage', 'MAX_POINTS = 50'),
                schema: ('hitPolygon:[Vec2]',),
            }),
            'globalAlpha': alpha_marker or alpha_widget,
            'globalAlphaLegacyWidget': alpha_widget,
            'nodeLoadPrefabEditorOnly': node_load,
            'nodeLoadPrefabIniSource': node_load and self.supports({
                components / 'CCNodeLoadPrefabEditorOnly.js': ('iniSource:',),
            }),
            'buttonFonts': self.supports({
                components / 'CCButton.js': ('labelTransTarget:', 'normalFontSchemeId:', '_labelTextColor_normal:'),
                parser / 'Button.js': ('buttonStates(label,', 'label.labelTransTarget', 'transObjectInfo.fontSchemes'),
            }),
            'buttonSfx': self.supports({
                components / 'CCButton.js': ('buttonSFXEnabled:', 'normalSFX:', 'pressedSFX:', 'hoverSFX:', 'disabledSFX:'),
                parser / 'StateSFX.js': ('component.buttonSFXEnabled', 'buttonFields', 'cc.SFX'),
            }),
            'toggleImages': self.supports({
                components / 'CCToggle.js': ('enableCheckedSprites:', 'checkedPressedSprite:', 'checkedHoverSprite:'),
                parser / 'Toggle.js': ('enableCheckedSprites', 'checkedDisabledSprite', 'Toggle missing state image'),
            }),
            'toggleFontOwnerIsToggle': toggle_owner,
            'toggleFonts': toggle_owner or self.supports({
                components / 'CCButtonExt.js': ('checkedNormalFontSchemeId:', 'labelTransTarget:'),
                parser / 'Toggle.js': ('toggleStates(buttonExt)', 'checkedNormalFontSchemeId', 'buttonTransList'),
            }),
            'toggleSfx': self.supports({
                components / 'CCToggle.js': ('stateSFXEnabled:', 'uncheckedNormalSFX:', 'checkedDisabledSFX:'),
                parser / 'StateSFX.js': ('toggles.filter(component => component.stateSFXEnabled)', 'toggleFields'),
            }),
            'labelOverflow': self.supports({
                components / 'CCLabel.js': ('_autoEtc:', '_autoTip:'),
                components / 'CCLabelExt.js': ("labelProperty('autoEtc'", "labelProperty('autoTip'"),
                parser / 'Label.js': ('this._properties.autoEtc', 'this._properties.autoTip'),
                schema: ('autoEtc:bool', 'autoTip:bool'),
            }),
            'labelVertical': self.supports({
                components / 'CCLabel.js': ('_writingMode:', '_columnDirection:', '_verticalCharacterSpacing:',
                                             '_verticalColumnSpacing:', 'RESIZE_WIDTH: 5'),
                components / 'CCLabelExt.js': ("labelProperty('writingMode'", "labelProperty('columnDirection'"),
                parser / 'Label.js': ('this._properties.writingMode', 'this._properties.columnDirection',
                                      'this._properties.verticalCharacterSpacing', 'this._properties.verticalColumnSpacing',
                                      "'ResizeWidth'"),
                schema: ('writingMode:LabelWritingMode', 'columnDirection:LabelColumnDirection',
                         'verticalCharacterSpacing:float', 'verticalColumnSpacing:float', 'ResizeWidth'),
            }),
            'labelResizeHeight': self.supports({
                components / 'CCLabel.js': ('RESIZE_HEIGHT: 3', '_enableWrapText:'),
                parser / 'Label.js': ("'ResizeHeight'", "'enableWrap', '_enableWrapText'"),
                schema: ('ResizeHeight', 'enableWrap:bool'),
            }),
            'localization': self.supports({
                components / 'CCLocalization.js': ('cc.Localization', 'tablePath:', 'key:'),
                parser / 'Label.js': ('cc.Localization', 'textRef = localized.ref', 'labelText = localized.value'),
                self.project / 'packages/localization-editor/binding.js': ('tables.resolve', 'tablePath', 'cc.ClearFlag'),
            }),
            'richLocalization': self.supports({
                components / 'CCRichText.js': ('cc.RichText', 'horizontalAlign:', 'lineHeight:'),
                parser / 'RichText.js': ('textRef = localized.ref', "rich-text').convert", 'component._N$string'),
                self.project / 'packages/localization-editor/rich-text.js': ('function convert(', 'const runs =', 'getSchemeStyle'),
                schema: ('table RichText', 'textRef:LocalizedTextRef;'),
            }),
            'layoutArrangement': self.supports({
                components / 'CCLayout.js': ('CENTER: 2', 'SPACE_AROUND: 1', 'spacingModeX:', 'spacingModeY:',
                                             'HorizontalDirection.CENTER', 'VerticalDirection.CENTER'),
                parser / 'Layout.js': ('spacingModeX: component._N$spacingModeX',
                                       'spacingModeY: component._N$spacingModeY',
                                       'horizontalDirection: component._N$horizontalDirection',
                                       'verticalDirection: component._N$verticalDirection',
                                       'Object.assign(this._properties, Layout.arrangementProperties(lay_component))'),
                parser / 'ScrollView.js': ('Layout.arrangementProperties(lay_component)',
                                           'this._properties.innerContainerInfo = innerContainerInfo'),
                schema: ('spacingModeX:int = 0;', 'spacingModeY:int = 0;'),
            }),
            'layoutAutoLength': self.supports({
                components / 'CCLayout.js': ('this._doDistributedLayout(withMargins)',
                                             'parent[cross.dimension] = blockSize + cross.padding'),
                parser / 'Layout.js': ('resizeMode: component._resize', 'startAxis: component._N$startAxis'),
            }),
            'layoutCellMargin': self.supports({
                components / 'index.js': ("require('./CCLayoutCellMargin')",),
                components / 'CCLayoutCellMargin.js': ("name: 'cc.LayoutCellMargin'", 'marginLeft:', 'marginTop:',
                                                       'marginRight:', 'marginBottom:'),
                components / 'CCLayout.js': ('child.getComponent(CCLayoutCellMargin)', 'ext.marginLeft',
                                             'ext.marginTop', 'ext.marginRight', 'ext.marginBottom',
                                             'this._doDistributedLayout(withMargins)'),
                parser / 'Node.js': ('this.parse_layout_margin()', "'cc.LayoutCellMargin'", "ext['_N$' + name]",
                                     "side('marginLeft')", "side('marginTop')", "side('marginRight')", "side('marginBottom')",
                                     'this._properties.layoutMargin'),
                schema: ('layoutMargin:LayoutMargin;', 'struct LayoutMargin'),
            }),
            'crossWidgets': self.supports({
                components / 'CCWidget.js': ('_descendantBaseline',),
                widget_manager: ('captureDescendantBaseline',),
                parser / 'Node.js': ('resolve_widget_references', 'targetNodeId', 'widget.descendantBaseline'),
            }) and (self.supports({widget_manager: ('alignCross',)}) or
                    self.supports({widget_manager: ('usesCrossTarget(widget)', 'alignProjected(node, widget, flags)')})),
            'widgetSizeAnchor': size_anchor_fields and self.supports({
                components / 'CCWidget.js': ('sizeAnchorTarget:',),
                widget_manager: ('getSizeAnchorTarget',),
                parser / 'Node.js': ('data.sizeAnchorTarget', 'widget.sizeAnchor.targetNodeId'),
            }),
            'widgetFullscreenPosition': fullscreen_target('targetType', b'Widget', 'widget.targetType',
                                                          'usesFullscreenTarget(widget)'),
            'widgetFullscreenSize': size_anchor_fields and fullscreen_target(
                'sizeAnchorTargetType', b'WidgetSizeAnchor', 'widget.sizeAnchor.targetType', 'usesFullscreenSizeAnchor(widget)'),
            'interactiveScrollbar': self.supports({
                components / 'CCScrollBar.js': ('handleButton:', 'fixedHandleLength:', 'wheelScrollStep:',
                                                'decrementButton:', 'incrementButton:', '_onHandleMove:'),
                components / 'CCScrollView.js': ('authoredBar.handleButton', 'authoredBar.wheelScrollStep'),
                parser / 'ScrollView.js': ('handlePath: localPath(handle)', 'fixedHandleLength:', 'wheelScrollStep:'),
            }),
        }


def load_hd_project(project, manifest, publication=None):
    if project is None or project.name != 'project_hd':
        return None
    project = project.resolve()
    if len(project.parent.parents) < 2:
        return None
    hd = HdCreator(project, manifest, publication)
    files = [project / 'project.json', hd.engine / 'package.json']
    if not all(path.is_file() for path in files):
        return None
    configs = hd.read_inputs(files)
    try:
        settings, engine = (json.loads(configs[p.resolve()].decode('utf-8-sig')) for p in files)
    except ValueError:
        return None
    if (not isinstance(settings, dict) or not isinstance(engine, dict) or
            str(settings.get('ui_solution', '')).strip() != 'hd' or
            settings.get('version') != '2.4.9' or engine.get('version') != '2.4.9'):
        return None
    manifest['targetProject'] = str(hd.project)
    manifest['hdCapabilities'] = hd.capabilities()
    return hd
