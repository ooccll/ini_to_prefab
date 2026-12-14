'use strict';

// Usage: node tests/verify_layout_cell_margin.js [path/to/CocosCreator/engine]
// Run the actual DX Layout, LayoutCellMargin and Widget modules. The VM host
// supplies scene-node state and events without importing or publishing assets.
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const engineRoot = process.argv[2] || 'M:/jx3ue/JX3Client/Tools/CocosCreator/engine';

class Size {
    constructor(width, height) {
        this.width = width;
        this.height = height;
    }

    equals(other) {
        return this.width === other.width && this.height === other.height;
    }
}

class SceneNode {
    static EventType = {
        SIZE_CHANGED: 'size-changed', POSITION_CHANGED: 'position-changed',
        ANCHOR_CHANGED: 'anchor-changed', SCALE_CHANGED: 'scale-changed',
        CHILD_ADDED: 'child-added', CHILD_REMOVED: 'child-removed', CHILD_REORDER: 'child-reorder',
    };

    static isNode(node) { return node instanceof SceneNode; }

    constructor(name, width, height, parent = null) {
        Object.assign(this, { name, width, height, x: 0, y: 0, anchorX: 0, anchorY: 1, scaleX: 1, scaleY: 1 });
        this._parent = parent;
        this._children = [];
        this._active = true;
        this.events = new EventEmitter();
        this.components = new Map();
        if (parent) parent._children.push(this);
    }

    get parent() { return this._parent; }
    get children() { return this._children; }
    get activeInHierarchy() { return this._active && (!this.parent || this.parent.activeInHierarchy); }
    get _contentSize() { return this.getContentSize(); }
    get _anchorPoint() { return this.getAnchorPoint(); }
    getAnchorPoint() { return { x: this.anchorX, y: this.anchorY }; }
    getContentSize() { return new Size(this.width, this.height); }
    getComponent(type) { return this.components.get(typeof type === 'string' ? type : type.componentName); }
    on(event, fn, target) { this.events.on(event, fn.bind(target)); }

    addComponent(Type, properties) {
        const component = new Type();
        component.node = this;
        Object.assign(component, properties);
        this.components.set(Type.componentName, component);
        component.onLoad?.();
        component.onEnable?.();
        return component;
    }

    setContentSize(width, height) {
        const previous = this.getContentSize();
        Object.assign(this, { width, height });
        if (!this.getContentSize().equals(previous)) this.events.emit(SceneNode.EventType.SIZE_CHANGED, previous);
    }

    setPosition(position, y) {
        const previous = { x: this.x, y: this.y };
        Object.assign(this, typeof position === 'number' ? { x: position, y } : position);
        if (this.x !== previous.x || this.y !== previous.y) this.events.emit(SceneNode.EventType.POSITION_CHANGED, previous);
    }

    setActive(active) {
        this._active = active;
        this.events.emit('active-in-hierarchy-changed');
    }
}

class Component {
    enabled = true;
    get enabledInHierarchy() { return this.enabled && this.node.activeInHierarchy; }
}

function creatorClass(definition) {
    class CreatorComponent extends definition.extends {}
    const defaults = Object.create(null);
    for (const [key, value] of Object.entries(definition.properties)) {
        if (value?.get || value?.set) {
            Object.defineProperty(CreatorComponent.prototype, key, { get: value.get, set: value.set });
        } else if (value?.notify) {
            Object.defineProperty(CreatorComponent.prototype, key, {
                get() { return this['_N$' + key]; },
                set(next) {
                    const previous = this['_N$' + key];
                    this['_N$' + key] = next;
                    value.notify.call(this, previous);
                },
            });
            defaults['_N$' + key] = value.default;
        } else {
            defaults[key] = value && Object.hasOwn(value, 'default') ? value.default : value;
        }
    }
    Object.assign(CreatorComponent.prototype, defaults);
    for (const [key, value] of Object.entries(definition)) {
        if (typeof value === 'function' && key !== 'extends') CreatorComponent.prototype[key] = value;
    }
    return Object.assign(CreatorComponent, definition.statics, { componentName: definition.name });
}

const cc = {
    Node: SceneNode,
    Scene: class extends SceneNode {},
    Class: creatorClass,
    Enum: values => values,
    size: (width, height) => new Size(width, height),
    v2: (x, y) => ({ x, y }),
    Vec2: { ZERO: { x: 0, y: 0 }, ONE: { x: 1, y: 1 } },
    Director: { EVENT_AFTER_UPDATE: 'after-update' },
    director: { on() {} },
    engine: { isPlaying: true, _isPlaying: true },
    js: { array: { MutableForwardIterator: class {
        constructor(array) { this.array = array; }
    } } },
    errorID: (...args) => assert.fail(args.join(' ')),
};

const context = vm.createContext({ cc, CC_DEV: false, CC_EDITOR: true, Editor: { isMainProcess: false } });
const modules = new Map([['../CCNode', SceneNode], ['./CCComponent', Component]]);
function load(relativePath, moduleName) {
    const filename = path.join(engineRoot, 'cocos2d', 'core', relativePath);
    const evaluate = vm.compileFunction(fs.readFileSync(filename, 'utf8'), ['require', 'module'], {
        parsingContext: context, filename,
    });
    const module = { exports: {} };
    evaluate(name => {
        assert(modules.has(name), `Unknown engine dependency ${name} in ${relativePath}`);
        return modules.get(name);
    }, module);
    modules.set(moduleName, module.exports);
    return module.exports;
}

const Manager = load('base-ui/CCWidgetManager.js', '../base-ui/CCWidgetManager');
const Widget = load('components/CCWidget.js', './CCWidget');
const CellMargin = load('components/CCLayoutCellMargin.js', './CCLayoutCellMargin');
const Layout = load('components/CCLayout.js', './CCLayout');

const root = new SceneNode('Root', 100, 100);
const grid = new SceneNode('Grid', 92, 100, root);
const first = new SceneNode('First', 28, 10, grid);
const second = new SceneNode('Second', 37, 12, grid);
const third = new SceneNode('Third', 15, 6, grid);
const fourth = new SceneNode('Fourth', 26, 8, grid);
const layout = grid.addComponent(Layout, {
    type: Layout.Type.GRID, resizeMode: Layout.ResizeMode.NONE, startAxis: Layout.AxisDirection.HORIZONTAL,
    paddingLeft: 5, paddingRight: 7, paddingTop: 6, paddingBottom: 4,
});
first.addComponent(CellMargin, { marginLeft: 3, marginRight: 9, marginTop: 2, marginBottom: 4 });
second.addComponent(CellMargin, { marginLeft: 1, marginRight: 2, marginTop: 5, marginBottom: 3 });
third.addComponent(CellMargin, { marginTop: 1, marginBottom: 3 });
fourth.addComponent(CellMargin, { marginLeft: 4, marginRight: 2, marginTop: 2, marginBottom: 1 });

function verifyPositions(message, expected, cells = grid.children) {
    layout.updateLayout();
    assert.deepEqual(cells.map(({ x, y }) => [x, y]), expected, message);
}

const exactFit = [[8, -8], [46, -11], [5, -27], [24, -28]];
verifyPositions('Two 40-pixel outer widths exactly fit the first row', exactFit);
grid.setContentSize(91, 100);
verifyPositions('One pixel less moves the second cell onto the next row', [[8, -8], [6, -27], [45, -23], [9, -44]]);
grid.setContentSize(92, 100);
verifyPositions('Restoring the exact width brings the second cell back', exactFit);
second.setActive(false);
verifyPositions('Hidden cells reserve neither width nor line height', [[8, -8], [45, -7], [9, -24]], [first, third, fourth]);
second.setActive(true);
verifyPositions('Showing the cell restores its margins and line break', exactFit);

const sizeTarget = new SceneNode('SizeTarget', 20, 10, root);
first.addComponent(Widget, {
    sizeAnchorTarget: sizeTarget, sizeAnchorWidth: true, sizeAnchorHeight: true,
    sizeAnchorWidthOffset: 8, alignMode: Manager.AlignMode.ALWAYS,
});
sizeTarget.setContentSize(21, 14);
Manager.updateAlignment(sizeTarget);
assert.deepEqual([first.width, first.height], [29, 14], 'Widget applies its size anchor');
verifyPositions('Layout uses the Widget-updated size and both vertical margins', [[8, -8], [6, -31], [45, -27], [9, -48]]);

const centered = new SceneNode('Centered', 300, 80, root);
const a = new SceneNode('A', 60, 20, centered);
const b = new SceneNode('B', 100, 20, centered);
const centeredLayout = centered.addComponent(Layout, {
    type: Layout.Type.GRID, resizeMode: Layout.ResizeMode.NONE, startAxis: Layout.AxisDirection.HORIZONTAL,
    horizontalDirection: Layout.HorizontalDirection.CENTER, paddingTop: 4,
});
a.addComponent(CellMargin, { marginLeft: 20 });
centeredLayout.updateLayout();
assert.deepEqual([a.x, b.x], [80, 140], 'Center the entire outer widths');
centered.setContentSize(120, 80);
centeredLayout.updateLayout();
assert.deepEqual([a.x, a.y, b.x, b.y], [40, -4, 10, -24], 'Center each wrapped line');
a.setActive(false);
centeredLayout.updateLayout();
assert.deepEqual([b.x, b.y], [10, -4], 'Release the hidden cell and its margin');

const row = new SceneNode('Equal', 300, 80, root);
row.anchorX = row.anchorY = .5;
const cells = [new SceneNode('First', 35, 20, row), new SceneNode('Second', 35, 30, row)];
const equalLayout = row.addComponent(Layout, {
    type: Layout.Type.HORIZONTAL, resizeMode: Layout.ResizeMode.CHILDREN, paddingTop: 5,
});
for (const cell of cells) {
    cell.anchorX = cell.anchorY = .5;
    cell.addComponent(Widget, { _alignFlags: 1, _top: 5, _target: row, alignMode: Manager.AlignMode.ALWAYS });
}
function verifyEqualRow(expected) {
    equalLayout.updateLayout();
    const active = cells.filter(cell => cell.activeInHierarchy);
    for (const cell of active) Manager.updateAlignment(cell);
    assert.deepEqual(active.map(cell => [cell.x, cell.y, cell.width, cell.height]), expected);
}
verifyEqualRow([[-75, 25, 150, 20], [75, 20, 150, 30]]);
row.setContentSize(50, 100);
verifyEqualRow([[-12.5, 35, 25, 20], [12.5, 30, 25, 30]]);
cells[1].setActive(false);
verifyEqualRow([[0, 35, 50, 20]]);
cells[1].setActive(true);
cells[1].setContentSize(35, 40);
verifyEqualRow([[-12.5, 35, 25, 20], [12.5, 25, 25, 40]]);

// The two FiltersCommon checkboxes occupy 134 x 32 each, including margins.
const filter = new SceneNode('FilterItems', 268, 24, root);
const checks = [new SceneNode('Check', 130, 24, filter), new SceneNode('Radio', 130, 24, filter)];
for (const child of checks) child.addComponent(CellMargin, {marginRight: 4, marginBottom: 8});
const auto = filter.addComponent(Layout, {
    type: Layout.Type.GRID, resizeMode: Layout.ResizeMode.CONTAINER,
    startAxis: Layout.AxisDirection.HORIZONTAL, verticalDirection: Layout.VerticalDirection.CENTER,
});
function verifyFilter(width, height, positions) {
    filter.setContentSize(width, filter.height);
    auto.updateLayout();
    assert.deepEqual([filter.width, filter.height], [width, height]);
    assert.deepEqual(checks.filter(cell => cell.activeInHierarchy).map(cell => [cell.x, cell.y]), positions);
}
verifyFilter(268, 32, [[0, 0], [134, 0]]);
verifyFilter(267, 64, [[0, 0], [0, -32]]);
checks[1].setActive(false);
verifyFilter(267, 32, [[0, 0]]);
checks[1].setActive(true);
verifyFilter(267, 64, [[0, 0], [0, -32]]);
checks.forEach(cell => cell.setActive(false));
verifyFilter(267, 64, []);
checks[0].setActive(true);
verifyFilter(267, 32, [[0, 0]]);
// FiltersCommon's single Wnd_FilterGroup can become taller than the 81px
// fixed-height column. It still occupies one band and controls only the width.
const options = new SceneNode('Options', 252, 81, root);
const group = new SceneNode('Group', 252, 65, options);
group.addComponent(CellMargin, {marginBottom: 16});
const column = options.addComponent(Layout, {
    type: Layout.Type.GRID, resizeMode: Layout.ResizeMode.CONTAINER,
    startAxis: Layout.AxisDirection.VERTICAL, horizontalDirection: Layout.HorizontalDirection.CENTER,
    verticalDirection: Layout.VerticalDirection.TOP_TO_BOTTOM,
});
column.updateLayout();
group.setContentSize(260, 96);
column.updateLayout();
assert.deepEqual([group.x, group.y, options.width, options.height], [0, 0, 260, 81]);
group.setActive(false);
column.updateLayout();
assert.deepEqual([options.width, options.height], [260, 81]);
group.setActive(true);
column.updateLayout();
assert.deepEqual([options.width, options.height], [260, 81]);
assert.equal(Layout.Type.WRAP, 4);
{
    // Exercise the installed Layout with deterministic advances, independent of OS fonts.
    const phrase = new SceneNode('Phrase', 100, 80, root);
    const icon = new SceneNode('Icon', 28, 20, phrase);
    const caption = new SceneNode('Caption', 90, 16, phrase);
    const tail = new SceneNode('Tail', 12, 12, phrase);
    const label = {
        string: '一二三四五六七八九',
        setVertsDirty() { this._creatorInlineLayout?.owner._doLayoutDirty(); },
        _assembler: {
            getInlineMetrics: () => ({lineHeight: 16, measure: text => Array.from(text).length * 10}),
            updateRenderData(comp) {
                const {width, height} = comp._creatorInlineLayout;
                caption.setContentSize(width, height);
            },
        },
    };
    caption.components.set('cc.Label', label);
    const wrap = phrase.addComponent(Layout, {
        type: Layout.Type.WRAP, resizeMode: Layout.ResizeMode.CONTAINER, spacingY: 4,
        wrapItemVerticalAlign: 1, wrapRowReverse: false, verticalDirection: Layout.VerticalDirection.TOP_TO_BOTTOM,
    });
    wrap.updateLayout();
    const lines = () => Array.from(label._creatorInlineLayout.lines,
        piece => [piece.text, caption.x + piece.x, -caption.y + piece.y]);
    assert.deepEqual(lines(), [['一二三四五六七', 28, 2], ['八九', 0, 24]]);
    assert.deepEqual([tail.x, tail.y, phrase.height], [20, -26, 40]);
    phrase.setContentSize(130, 80);
    wrap.updateLayout();
    assert.deepEqual([tail.x, tail.y, phrase.height], [118, -4, 20]);
    label.string = '甲乙\n丙丁';
    label.setVertsDirty();
    wrap.updateLayout();
    assert.deepEqual(lines(), [['甲乙', 28, 2], ['丙丁', 0, 24]]);
    label.string = '';
    label.setVertsDirty();
    wrap.updateLayout();
    assert.deepEqual([tail.x, tail.y, phrase.height], [28, -4, 20]);
    icon.setActive(false);
    tail.setActive(false);
    wrap.updateLayout();
    assert.equal(phrase.height, 0);
}
{
    // A fixed centered Handle keeps its width while visible text is remeasured.
    const row = new SceneNode('Row', 222, 21, root);
    const wrap = row.addComponent(Layout, {
        type: Layout.Type.WRAP, resizeMode: Layout.ResizeMode.NONE, wrapRowReverse: false,
        horizontalDirection: Layout.HorizontalDirection.CENTER,
        verticalDirection: Layout.VerticalDirection.TOP_TO_BOTTOM,
    });
    const labels = ['Title', 'Value'].map(name => {
        const node = new SceneNode(name, 0, 16, row);
        const label = {string: '', setVertsDirty() {}, _assembler: {
            getInlineMetrics: () => ({lineHeight: 16, measure: text => text.length * 6}),
            updateRenderData(comp) {
                const {width, height} = comp._creatorInlineLayout;
                node.setContentSize(width, height);
            },
        }};
        node.components.set('cc.Label', label);
        return label;
    });
    for (const strings of [['Pets:', '1'], ['Pets:', '123456789012345678901234567890'],
                           ['Pets:', ''], ['Longer title:', '123'], ['', ''], ['Pets:', '123']]) {
        labels.forEach((label, i) => label.string = strings[i]);
        wrap._doLayoutDirty();
        wrap.updateLayout();
        let x = (222 - strings.join('').length * 6) / 2;
        row.children.forEach((node, i) => {
            if (!strings[i]) return;
            assert.equal(node.x, x);
            x += node.width;
        });
        assert.deepEqual([row.width, row.height], [222, 21]);
    }
}
// SearchWnd's Handle stays outside the layout. The edit is the only child
// whose width follows the owner; cell margins still belong to Grid / Wrap.
for (const centered of [false, true]) {
    const initial = centered ? 192 : 190;
    const owner = new SceneNode('Search', initial, 24, root);
    const art = new SceneNode('Handle', 128, 23, owner);
    const layer = new SceneNode('Layout', initial, 24, owner);
    const icon = new SceneNode('Icon', 28, centered ? 20 : 24, layer);
    const edit = new SceneNode('Edit', centered ? 142 : 137, 18, layer);
    const clear = new SceneNode('Clear', 16, 16, layer);
    for (const node of [owner, layer, icon, edit, clear]) node.anchorX = node.anchorY = .5;
    layer.addComponent(Widget, {_alignFlags: 45, _target: owner, alignMode: Manager.AlignMode.ALWAYS});
    const flow = layer.addComponent(Layout, {
        type: centered ? Layout.Type.WRAP : Layout.Type.GRID, resizeMode: Layout.ResizeMode.NONE,
        startAxis: Layout.AxisDirection.HORIZONTAL, wrapItemVerticalAlign: 0, wrapRowReverse: false,
        verticalDirection: centered ? Layout.VerticalDirection.CENTER : Layout.VerticalDirection.TOP_TO_BOTTOM,
    });
    edit.addComponent(CellMargin, {marginTop: centered ? 1 : 3});
    clear.addComponent(CellMargin, {marginLeft: centered ? 6 : 5, marginTop: centered ? 2 : 4,
                                    marginRight: centered ? 0 : 4});
    const fill = edit.addComponent(Widget, {
        sizeAnchorTarget: owner, sizeAnchorWidth: true, sizeAnchorWidthOffset: centered ? -50 : -53,
        alignMode: Manager.AlignMode.ALWAYS,
    });
    function verify(width, expectedEditWidth) {
        owner.setContentSize(width, 24);
        Manager.updateAlignment(owner);
        Manager.updateAlignment(layer);
        flow.updateLayout();
        const topLeft = node => [node.x + (layer.width - node.width) / 2, (layer.height - node.height) / 2 - node.y];
        assert.deepEqual([art.x, art.y, layer.width, edit.width], [0, 0, width, expectedEditWidth]);
        assert.deepEqual(topLeft(icon), [0, centered ? 2 : 0]);
        assert.deepEqual(topLeft(edit), [28, 3]);
        if (clear.activeInHierarchy) assert.deepEqual(topLeft(clear), [width - (centered ? 16 : 20), 4]);
    }
    verify(initial, centered ? 142 : 137);
    verify(initial + 30, centered ? 172 : 167);
    clear.setActive(false);
    verify(initial + 30, centered ? 172 : 167);
    fill.sizeAnchorWidthOffset = -28; // The business script must release the button's footprint.
    verify(initial + 30, initial + 2);
}
console.log('DX Creator Flex layout checks passed');
