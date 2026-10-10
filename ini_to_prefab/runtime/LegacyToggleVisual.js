// Generated INI migration adapter for the project's Cocos Creator 2.4 Toggle.
// Page visibility remains owned by ToggleObject. Do not use checkMark: the
// target engine clears that property in Toggle.start().
cc.Class({
    extends: cc.Component,
    editor: {executeInEditMode: true, requireComponent: cc.Toggle},
    properties: {
        toggle: {default: null, type: cc.Toggle},
        uncheckedFrames: {default: [], type: [cc.SpriteFrame]},
        checkedFrames: {default: [], type: [cc.SpriteFrame]}
    },
    onEnable: function () {
        this.node.on('toggle', this.sync, this);
        this.sync();
    },
    start: function () { this.sync(); },
    onDisable: function () { this.node.off('toggle', this.sync, this); },
    lateUpdate: function () {
        // Group-driven uncheck and script assignments may suppress events.
        if (this.toggle && this._checked !== this.toggle.isChecked) this.sync();
    },
    sync: function () {
        const toggle = this.toggle;
        if (!toggle) return;
        const frames = toggle.isChecked ? this.checkedFrames : this.uncheckedFrames;
        if (frames.length !== 4) return;
        this._checked = toggle.isChecked;
        toggle.transition = cc.Button.Transition.SPRITE;
        toggle.normalSprite = frames[0];
        toggle.hoverSprite = frames[1];
        toggle.pressedSprite = frames[2];
        toggle.disabledSprite = frames[3];
    }
});
