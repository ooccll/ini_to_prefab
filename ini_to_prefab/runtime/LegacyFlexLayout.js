const Yoga = require('./Yoga');
const num = (o,k,d=0) => o[k] === undefined ? d : Number(o[k]);
const nz = (o,k) => Math.abs(num(o,k)) > .00001;
cc.Class({
    extends: cc.Component,
    editor: {executeInEditMode: true},
    properties: {items: {default: [], type: [cc.Node]}, settings: '', itemSettings: ''},
    onEnable: function () { this._signature = ''; this._original = new Map(); },
    lateUpdate: function () {
        const parent = this.node.parent && this.node.parent.getComponent(this.constructor);
        if (parent && parent.enabled && parent.items.indexOf(this.node) >= 0) return;
        this.reflow();
    },
    reflow: function () {
        const signature = n => {
            const c=n.getComponent(this.constructor);
            return [n.width,n.height,n.active,c&&c.settings,c&&c.itemSettings,n.children.map(signature)];
        };
        const key = JSON.stringify([signature(this.node),this.settings,this.itemSettings]);
        if (key === this._signature) return;
        this._signature = key;
        const originals = this._original || (this._original = new Map());
        const original = (n,cfg) => {
            let s = originals.get(n);
            if (!s) {s={w:num(cfg,'Width',n.width),h:num(cfg,'Height',n.height),outW:n.width,outH:n.height}; originals.set(n,s);}
            if (n.width !== s.outW) s.w = n.width;
            if (n.height !== s.outH) s.h = n.height;
            return s;
        };
        const limits = (y,c) => {
            for (const k of ['MinWidth','MinHeight','MaxWidth','MaxHeight']) if(nz(c,k)) y['set'+k](num(c,k));
        };
        const config = Yoga.Config.create();
        config.setPointScaleFactor(0);
        const root = Yoga.Node.createWithConfig(config);
        const make = (component,y,rootNode) => {
            const c=JSON.parse(component.settings || '{}');
            const row=[2,3].indexOf(num(c,'FlexDirection',2))>=0;
            y.setFlexDirection(num(c,'FlexDirection',2)); y.setFlexWrap(num(c,'Wrap',1));
            y.setJustifyContent(num(c,'JustifyContent')); y.setAlignItems(num(c,'AlignItems',1)); y.setAlignContent(num(c,'AlignContent',1));
            if(rootNode) {y.setWidth(component.node.width);y.setHeight(component.node.height);}
            if(num(c,'AutoLength')===1) {if(row) y.setHeightAuto(); else y.setWidthAuto();}
            [['Left',Yoga.EDGE_LEFT],['Top',Yoga.EDGE_TOP],['Right',Yoga.EDGE_RIGHT],['Bottom',Yoga.EDGE_BOTTOM]].forEach(([s,e])=>y.setPadding(e,num(c,'FlexPadding'+s)));
            limits(y,c);
            const attributes=JSON.parse(component.itemSettings || '[]');
            const entries=[];
            component.items.forEach((n,i)=>{
                if(!n || n.parent!==component.node || !n.active) return;
                const a=attributes[i]||{}, s=original(n,a), child=Yoga.Node.createWithConfig(config);
                child.setWidth(s.w); child.setHeight(s.h); limits(child,a);
                for(const k of ['FlexGrow','FlexShrink','FlexBasis','AspectRatio']) if(nz(a,k)) child['set'+k](num(a,k));
                [['Left',Yoga.EDGE_LEFT],['Top',Yoga.EDGE_TOP],['Right',Yoga.EDGE_RIGHT],['Bottom',Yoga.EDGE_BOTTOM]].forEach(([side,e])=>{
                    const v=num(a,'FlexMargin'+side); if(v<0) child.setMarginAuto(e); else if(v) child.setMargin(e,v);
                });
                y.insertChild(child,entries.length);
                const nested=n.getComponent(this.constructor);
                const branch=nested && nested.enabled ? make(nested,child,false) : null;
                entries.push({n,y:child,s,branch});
            });
            return {component,c,row,entries};
        };
        try {
            const tree=make(this,root,true);
            root.calculateLayout(undefined,undefined,num(tree.c,'Direction',1));
            const apply = branch => {
                const parent=branch.component.node;
                for(const e of branch.entries) {
                    const r=e.y.getComputedLayout();
                    e.n.setContentSize(Math.trunc(r.width),Math.trunc(r.height));
                    e.n.setPosition(-parent.anchorX*parent.width+Math.trunc(r.left)+e.n.anchorX*e.n.width,
                        (1-parent.anchorY)*parent.height-Math.trunc(r.top)-(1-e.n.anchorY)*e.n.height);
                    e.s.outW=e.n.width;e.s.outH=e.n.height;
                    if(e.branch) apply(e.branch);
                }
            };
            if(num(tree.c,'AutoLength')===1) {
                const w=tree.row?this.node.width:Math.trunc(root.getComputedWidth());
                const h=tree.row?Math.trunc(root.getComputedHeight()):this.node.height;
                const dx=(w-this.node.width)*this.node.anchorX,dy=(h-this.node.height)*(1-this.node.anchorY);
                this.node.setContentSize(w,h);this.node.setPosition(this.node.x+dx,this.node.y-dy);
            }
            apply(tree);
        } finally {root.freeRecursive();config.free();}
    }
});
