cc.Class({
    extends: cc.Component,
    properties: {
        sprite: {default: null, type: cc.Sprite},
        frames: {default: [], type: [cc.SpriteFrame]},
        intervals: {default: [], type: [cc.Float]},
        loopCount: -1,
        reverse: false, startFrame: 0
    },
    onLoad: function () { this.restart(); },
    restart: function () {
        // KGUI EnableReverse changes direction without jumping to the last frame.
        this._index = Math.max(0, Math.min(this.frames.length - 1, this.startFrame));
        this._elapsed = 0; this._loops = 0; this._finished = false;
        this.showFrame();
    },
    showFrame: function () {
        if (this.sprite && this.frames[this._index]) this.sprite.spriteFrame = this.frames[this._index];
    },
    update: function (dt) {
        if (!this.frames.length || this.loopCount === 0 || this._finished) return;
        this._elapsed += Math.max(0, dt);
        if (this._elapsed < Math.max(0, this.intervals[this._index] || 0)) return;
        // KGUI advances at most one frame per activation and discards excess time.
        this._elapsed = 0;
        let next = this._index + (this.reverse ? -1 : 1);
        if (next < 0 || next >= this.frames.length) {
            this._loops++;
            if (this.loopCount >= 0 && this._loops >= this.loopCount) {
                this._finished = true; return; // Hold the last displayed frame.
            }
            next = this.reverse ? this.frames.length - 1 : 0;
        }
        this._index = next; this.showFrame();
    }
});
