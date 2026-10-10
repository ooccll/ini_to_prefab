// Use the same Cocos Label/font to measure, not approximate character widths.
cc.Class({
    extends: cc.Component,
    editor: {executeInEditMode: true},
    properties: {label: {default:null,type:cc.Label}, fullText:'', multiline:false},
    lateUpdate: function () {
        const l=this.label; if(!l) return;
        if(l.string !== (this._output === undefined ? this.fullText : this._output)) this.fullText=l.string;
        const key=JSON.stringify([this.fullText,this.node.width,this.node.height,l.fontSize,l.lineHeight,l.spacingX,l.font&&l.font._uuid,this.multiline]);
        if(key===this._key) return;this._key=key;
        if(!this._measure) {this._measureNode=new cc.Node();this._measure=this._measureNode.addComponent(cc.Label);}
        const m=this._measure;
        m.font=l.font;m.fontFamily=l.fontFamily;m.useSystemFont=l.useSystemFont;
        m.fontSize=l.fontSize;m.lineHeight=l.lineHeight;m.spacingX=l.spacingX;
        m.enableWrapText=this.multiline;m.overflow=this.multiline?cc.Label.Overflow.RESIZE_HEIGHT:cc.Label.Overflow.NONE;
        const fits = text => {
            m.node.width=this.node.width;m.string=text;m._forceUpdateRenderData();
            return this.multiline ? m.node.height<=this.node.height : m.node.width<=this.node.width;
        };
        let result=this.fullText;
        if(!fits(result)) {
            const chars=Array.from(result);let low=0,high=chars.length;
            if(!fits('...')) result='';
            else {
                while(low<high) {const mid=Math.ceil((low+high)/2);if(fits(chars.slice(0,mid).join('')+'...')) low=mid;else high=mid-1;}
                result=chars.slice(0,low).join('')+'...';
            }
        }
        this._output=result;l.string=result;
    },
    onDestroy: function () {if(this._measureNode) this._measureNode.destroy();}
});
