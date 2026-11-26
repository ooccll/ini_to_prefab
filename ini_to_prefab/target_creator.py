"""Resolve the installed HD authoring project independently of the source client."""
import hashlib
import json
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

    def supports(self, required):
        """Check the fields actually read by this installed engine/exporter pair."""
        if not all(path.is_file() for path in required):
            return False
        sources = self.read_inputs(required)
        return all(all(token.encode() in sources[path.resolve()] for token in tokens)
                   for path, tokens in required.items())

    def capabilities(self):
        components = self.engine / 'cocos2d/core/components'
        exporter = self.project / 'packages/creator-luacpp-support'
        parser = exporter / 'core/parser'
        return {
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
                parser / 'Button.js': ('buttonExt.freedrag', 'buttonExt.swallowTouches',
                                       'buttonExt.touchDownHideTips', 'buttonExt.clickSound'),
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
            'toggleFonts': self.supports({
                components / 'CCButtonExt.js': ('checkedNormalFontSchemeId:', 'labelTransTarget:'),
                parser / 'Toggle.js': ('toggleStates(buttonExt)', 'checkedNormalFontSchemeId', 'buttonTransList'),
            }),
            'toggleSfx': self.supports({
                components / 'CCToggle.js': ('stateSFXEnabled:', 'uncheckedNormalSFX:', 'checkedDisabledSFX:'),
                parser / 'StateSFX.js': ('toggles.filter(component => component.stateSFXEnabled)', 'toggleFields'),
            }),
            'localization': self.supports({
                components / 'CCLocalization.js': ('cc.Localization', 'tablePath:', 'key:'),
                parser / 'Label.js': ('cc.Localization', 'textRef = localized.ref', 'labelText = localized.value'),
                self.project / 'packages/localization-editor/binding.js': ('tables.resolve', 'tablePath', 'cc.ClearFlag'),
            }),
            'crossWidgets': self.supports({
                components / 'CCWidget.js': ('_descendantBaseline',),
                self.engine / 'cocos2d/core/base-ui/CCWidgetManager.js': ('alignCross', 'captureDescendantBaseline'),
                parser / 'Node.js': ('resolve_widget_references', 'targetNodeId', 'widget.descendantBaseline'),
            }),
            'widgetSizeAnchor': self.supports({
                components / 'CCWidget.js': ('sizeAnchorTarget:', 'sizeAnchorWidth:', 'sizeAnchorHeight:',
                                             'sizeAnchorWidthOffset:', 'sizeAnchorHeightOffset:'),
                self.engine / 'cocos2d/core/base-ui/CCWidgetManager.js': ('alignSizeAnchor', 'getSizeAnchorTarget'),
                parser / 'Node.js': ('data.sizeAnchorTarget', 'data.sizeAnchorWidthOffset',
                                     'data.sizeAnchorHeightOffset', 'widget.sizeAnchor.targetNodeId'),
                exporter / 'CreatorReader.fbs': ('sizeAnchor:WidgetSizeAnchor;',),
            }),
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
