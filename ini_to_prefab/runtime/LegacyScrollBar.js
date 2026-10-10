// KGUI scrollbar: hiding depends on range, not an idle fade timer.
cc.Class({
    extends:cc.Component,
    properties:{
        scroll:{default:null,type:cc.ScrollView},thumb:{default:null,type:cc.Node},
        previous:{default:null,type:cc.Node},next:{default:null,type:cc.Node},vertical:true,
        autoHide:false,autoResize:false,stepSize:10,pageSteps:0,initialStep:0,interactable:true
    },
    onEnable:function(){
        if(this.previous)this.previous.on('click',this.backward,this);
        if(this.next)this.next.on('click',this.forward,this);
        if(this.thumb){this.thumb.on('touch-start',this.beginDrag,this);this.thumb.on('touch-move',this.drag,this);}
        this.node.on('touch-end',this.page,this);
    },
    start:function(){if(this.initialStep)this.seek(this.initialStep*Math.max(1,this.stepSize));this.sync();},
    onDisable:function(){
        if(this.previous)this.previous.off('click',this.backward,this);
        if(this.next)this.next.off('click',this.forward,this);
        if(this.thumb){this.thumb.off('touch-start',this.beginDrag,this);this.thumb.off('touch-move',this.drag,this);}
        this.node.off('touch-end',this.page,this);
    },
    range:function(){const m=this.scroll.getMaxScrollOffset();return this.vertical?m.y:m.x;},
    offset:function(){const p=this.scroll.getScrollOffset();return this.vertical?p.y:-p.x;},
    seek:function(value){
        if(!this.scroll||!this.scroll.content)return;
        const p=this.scroll.getScrollOffset(),v=Math.max(0,Math.min(this.range(),value));
        this.scroll.stopAutoScroll();this.scroll.scrollToOffset(cc.v2(this.vertical?-p.x:v,this.vertical?v:p.y),0);
        this.sync();
    },
    backward:function(){if(this.scroll&&this.interactable)this.seek(this.offset()-Math.max(1,this.stepSize));},
    forward:function(){if(this.scroll&&this.interactable)this.seek(this.offset()+Math.max(1,this.stepSize));},
    coordinate:function(event){const p=this.node.convertToNodeSpaceAR(event.getLocation());return this.vertical?(1-this.node.anchorY)*this.node.height-p.y:p.x+this.node.anchorX*this.node.width;},
    beginDrag:function(event){
        if(!this.interactable)return;
        const size=this.vertical?this.thumb.height:this.thumb.width,track=this.vertical?this.node.height:this.node.width;
        this._grab=this.coordinate(event)-(track-size)*(this.range()>0?this.offset()/this.range():0);
        event.stopPropagation();
    },
    drag:function(event){
        if(!this.interactable)return;
        const travel=(this.vertical?this.node.height-this.thumb.height:this.node.width-this.thumb.width);
        const step=Math.max(1,this.stepSize),count=Math.ceil(this.range()/step);
        if(travel>0)this.seek(Math.round((this.coordinate(event)-(this._grab||0))/travel*count)*step);
        event.stopPropagation();
    },
    page:function(event){
        if(!this.scroll||!this.interactable||event.target===this.thumb)return;
        const total=this.range(),track=this.vertical?this.node.height:this.node.width;
        const amount=Math.max(0,this.pageSteps)*Math.max(1,this.stepSize);
        this.seek(this.offset()+(this.coordinate(event)<(total?this.offset()/total:0)*track?-amount:amount));
    },
    lateUpdate:function(){this.sync();},
    sync:function(){
        if(!this.scroll||!this.scroll.content||!this.thumb)return;
        const range=this.range(),track=this.vertical?this.node.height:this.node.width;
        this.thumb.active=!(this.autoHide&&range<=0);
        if(this.autoResize){
            const steps=Math.ceil(range/Math.max(1,this.stepSize));
            const ratio=this.pageSteps>0?this.pageSteps/(steps+this.pageSteps):(steps>0?1/steps:1);
            if(this.vertical)this.thumb.height=track*ratio;else this.thumb.width=track*ratio;
        }
        const size=this.vertical?this.thumb.height:this.thumb.width;
        const offset=Math.max(0,track-size)*Math.max(0,Math.min(1,range>0?this.offset()/range:0));
        if(this.vertical)this.thumb.y=(1-this.node.anchorY)*this.node.height-offset-(1-this.thumb.anchorY)*size;
        else this.thumb.x=-this.node.anchorX*this.node.width+offset+this.thumb.anchorX*size;
    }
});
