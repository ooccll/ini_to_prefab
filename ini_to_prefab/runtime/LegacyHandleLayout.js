// KGUI non-rich-text Handle flow. Nodes keep their original names and parents.
cc.Class({
    extends: cc.Component,
    editor: {executeInEditMode: true},
    properties: {
        items: {default: [], type: [cc.Node]},
        richItems: {default: [], type: [cc.Node]},
        handleType: 3, minRowHeight: 0, maxRowHeight: 1048575,
        rowSpacing: 0, rowReverse: false, hAlign: 0, vAlign: 0, contentVAlign: 0,
        autoSize: false, ignoreInvisibleChild: false
    },
    onEnable: function () { this._signature = ''; },
    lateUpdate: function () { this.reflow(); },
    reflow: function () {
        const items = this.items.filter(n => n && n.parent === this.node && (!this.ignoreInvisibleChild || n.active));
        const signature = JSON.stringify([this.node.width, this.node.height, items.map(n => [n.uuid, n.width, n.height, n.active]),
            this.handleType, this.minRowHeight, this.maxRowHeight, this.rowSpacing, this.rowReverse,
            this.hAlign, this.vAlign, this.contentVAlign, this.autoSize, this.ignoreInvisibleChild]);
        if (signature === this._signature) return;
        this._signature = signature;
        if (!items.length) { if (this.autoSize) this.node.setContentSize(0, 0); return; }
        const width = this.autoSize ? 100000 : this.node.width;
        const rows = []; let row = [], used = 0;
        const flush = () => {
            if (!row.length) return;
            let h = this.minRowHeight;
            if(this.handleType !== 1) for(const n of row) {
                h=Math.max(h,n.height);
                if(this.handleType===2 && this.richItems.indexOf(n)>=0 && n.height>this.maxRowHeight) h=this.maxRowHeight;
            }
            rows.push({items: row, width: used, height: h}); row = []; used = 0;
        };
        for (const n of items) {
            if (row.length && (this.handleType === 5 || (width > 0 && used + n.width > width))) flush();
            row.push(n); used += n.width;
        }
        flush();
        if (this.handleType === 5) rows.forEach(r => {r.height = r.items[0].height;});
        const gap = this.handleType === 5 ? 0 : this.rowSpacing;
        const sourceHeight=this.autoSize?100000:this.node.height;
        const placed=[];let cursor=0;
        for(const r of rows) {
            let x=(!this.autoSize||this.handleType===1)?(width-r.width)*[0,.5,1][this.hAlign]:0;
            const ry=this.rowReverse?sourceHeight-cursor-r.height:cursor;
            for(const n of r.items) {
                placed.push({n,x,y:ry+(r.height-n.height)*[0,.5,1][this.vAlign]});
                x+=n.width;
            }
            cursor+=r.height+gap;
        }
        // KGUI measures occupied child bounds, not the nominal last row height.
        const contentWidth=Math.max(0,...placed.map(p=>p.x+p.n.width));
        const total=this.rowReverse?sourceHeight-Math.min(sourceHeight,...placed.map(p=>p.y)):
            Math.max(0,...placed.map(p=>p.y+p.n.height));
        if (this.autoSize) {
            const dx = (contentWidth - this.node.width) * this.node.anchorX;
            const dy = (total - this.node.height) * (1 - this.node.anchorY);
            this.node.setContentSize(contentWidth, total);
            this.node.setPosition(this.node.x + dx, this.node.y - dy);
            if(this.rowReverse)placed.forEach(p=>{p.y+=total-sourceHeight;});
        }
        const cy=this.autoSize?0:(this.rowReverse?(total-this.node.height)*[1,.5,0][this.contentVAlign]:
            (this.node.height-total)*[0,.5,1][this.contentVAlign]);
        for(const p of placed) {
            const n=p.n;
            n.setPosition(-this.node.anchorX*this.node.width+p.x+n.anchorX*n.width,
                (1-this.node.anchorY)*this.node.height-p.y-cy-(1-n.anchorY)*n.height);
        }
    }
});
