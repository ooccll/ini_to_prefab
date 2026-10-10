// Preserve the audited first-frame rectangle; resize only after text/style edits.
cc.Class({
    extends:cc.Component,
    editor:{executeInEditMode:true},
    properties:{label:{default:null,type:cc.Label},initialText:''},
    signature:function(text){const l=this.label;return JSON.stringify([text,l.fontSize,l.lineHeight,l.spacingX,l.font&&l.font._uuid]);},
    onEnable:function(){if(this.label)this._key=this.signature(this.initialText);},
    lateUpdate:function(){
        const l=this.label;if(!l)return;
        const key=this.signature(l.string);if(key===this._key)return;this._key=key;
        const x=this.node.x-this.node.anchorX*this.node.width,y=this.node.y+(1-this.node.anchorY)*this.node.height;
        l.enableWrapText=false;l.overflow=cc.Label.Overflow.NONE;l._forceUpdateRenderData();
        l.overflow=cc.Label.Overflow.CLAMP;
        this.node.setPosition(x+this.node.anchorX*this.node.width,y-(1-this.node.anchorY)*this.node.height);
        this.initialText=l.string;
    }
});
