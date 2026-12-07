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

    setPosition(position) {
        const previous = { x: this.x, y: this.y };
        Object.assign(this, position);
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

console.log('DX Creator LayoutCellMargin: asymmetric margins, exact wrap boundary, visibility and Widget size anchoring passed');
