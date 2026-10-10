cc.Class({
    extends: cc.Component,
    editor: {executeInEditMode:true},
    properties: {
        edit:{default:null,type:cc.EditBox}, left:0,right:0,top:0,bottom:0,
        placeholderX:0,placeholderY:0,textAlign:0,textVAlign:0,placeholderAlign:0,placeholderVAlign:1
    },
    start:function(){this.applyPadding();},
    lateUpdate:function(){this.applyPadding();},
    applyPadding:function(){
        if(!this.edit)return;
        const w=Math.max(0,this.node.width-this.left-this.right),h=Math.max(0,this.node.height-this.top-this.bottom);
        [this.edit.textLabel,this.edit.placeholderLabel].forEach((label,i)=>{
            if(!label)return;
            const n=label.node,x=-this.node.anchorX*this.node.width+this.left+(i?this.placeholderX:0),
                y=(1-this.node.anchorY)*this.node.height-this.top-(i?this.placeholderY:0);
            if(n.anchorX!==0||n.anchorY!==1)n.setAnchorPoint(0,1);
            if(n.width!==w||n.height!==h)n.setContentSize(w,h);
            if(n.x!==x||n.y!==y)n.setPosition(x,y);
            label.horizontalAlign=i?this.placeholderAlign:this.textAlign;
            label.verticalAlign=i?this.placeholderVAlign:this.textVAlign;
        });
    }
});
