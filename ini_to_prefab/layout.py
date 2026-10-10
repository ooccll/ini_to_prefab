from __future__ import annotations

from collections import Counter
from pathlib import Path
from .toolkit import call_json


def collect_layout(ini: Path, sections: dict, *, probe_hidden=False) -> dict:
    request={'ini':str(ini.resolve()),'select':{'all':[{'field':'name','op':'exists'}]},
             'include':['layout','layoutSources','visibility']}
    snapshots=[]
    def query(state):
        current=dict(request)
        if state:current['state']=state
        response=call_json('ini_render','query','--request','-',request=current)
        data=response['data']
        if data['coordinateSpace']['origin']!='layout-world':raise ValueError('unexpected source coordinate system')
        snapshots.append({'request':current,'coordinateSpace':data['coordinateSpace'],
                          'nodes':data['nodes'],'diagnostics':response['diagnostics']})
        return len(snapshots)-1,{n['name']:n for n in data['nodes']}
    base_id,base=query([])
    selected={name:base_id for name in sections}
    probes={}
    if probe_hidden:
        for name in sections:
            if base.get(name,{}).get('layoutStatus')=='final':continue
            chain=[];cur=name
            while cur in sections:
                chain.append(cur);cur=sections[cur].get('._Parent','')
            state=[]
            for cur in reversed(chain):
                cfg=sections[cur]
                if cfg.get('LockShowAndHide')=='1' or cur==base.get(name,{}).get('visibility',{}).get('blockingAncestor'):
                    state.append({'section':cur,'field':'visible','value':'1'})
                if cfg.get('._WndType')=='WndPage':
                    parent=cfg.get('._Parent')
                    if sections.get(parent,{}).get('._WndType')=='WndPageSet':
                        state.append({'section':parent,'field':'page','value':cur})
            key=tuple((s['section'],s['field'],s['value']) for s in state)
            if key not in probes:probes[key]=query(state)
            snapshot_id,nodes=probes[key]
            if nodes.get(name,{}).get('layoutStatus')=='final':selected[name]=snapshot_id
    nodes={};clips=set()
    for name in sections:
        sid=selected[name];by_name={n['name']:n for n in snapshots[sid]['nodes']}
        node=by_name.get(name)
        if node is None:
            nodes[name]={'status':'missing','snapshot':sid};continue
        parent=sections[name].get('._Parent')
        parent_node=by_name.get(parent)
        rect=node.get('stableRect');parent_rect=parent_node.get('stableRect') if parent_node else None
        status=node['layoutStatus']
        if status=='final' and parent in sections and (not parent_node or parent_node['layoutStatus']!='final'):
            status='parent-not-final'
        clips.update(node.get('visibility',{}).get('clipChain',[]))
        nodes[name]={'status':status,'rect':rect,'parentRect':parent_rect,'snapshot':sid,
            'sources':node.get('layoutSources',{}),'visibility':node.get('visibility',{}),
            'rawConstraints':{k:v for k,v in sections[name].items() if k in {
                'AnchorDst','AnchorArgs','StretchAnchorDst','StretchAnchorArgs','AutoSize','HandleType',
                'FirstItemPosType','PosType','ContainerType','Horizontal','RowSpacing','ColumnSpacing'}}}
    return {'request':request,'probeHidden':probe_hidden,'snapshots':snapshots,'nodes':nodes,
            'clipOwners':sorted(clips & sections.keys()),
            'statusCounts':dict(Counter(n['status'] for n in nodes.values()))}


def rect_geometry(fact: dict, *, root=False) -> tuple[float,float,float,float] | None:
    if fact.get('status')!='final' or fact.get('rect') is None:return None
    r=fact['rect'];w,h=r['w'],r['h']
    if root:return w,h,0.0,0.0
    p=fact.get('parentRect')
    if p is None:return None
    return w,h,(r['x']+w/2)-(p['x']+p['w']/2),(p['y']+p['h']/2)-(r['y']+h/2)


def compare_local_layout(layout: dict, state: dict) -> dict:
    # The native renderer reports final positions AFTER Widget/Layout evaluation.
    target={n['name']:n for n in state['nodes']}
    differences=[];checked=[];unknown=[]
    root=layout['snapshots'][0]['coordinateSpace']['root']
    for name,fact in layout['nodes'].items():
        geometry=rect_geometry(fact,root=name==root)
        if geometry is None:
            unknown.append({'node':name,'reason':fact['status']});continue
        if name not in target:
            differences.append({'node':name,'reason':'missing target node'});continue
        n=target[name];w,h,x,y=geometry
        actual=(n['contentSize']['width'],n['contentSize']['height'],n['position']['x'],n['position']['y'])
        delta=[float(a-b) for a,b in zip(actual,(w,h,x,y))]
        checked.append(name)
        if any(abs(d)>1e-6 for d in delta):differences.append({'node':name,'deltaWHXY':delta})
    return {'checked':len(checked),'unknown':unknown,'differences':differences,'ok':not differences}
