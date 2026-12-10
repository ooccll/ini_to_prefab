from __future__ import annotations

from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import islice
from pathlib import Path
from .toolkit import call_json
from .flex_layout import ITEM_FIELDS


DEFAULT_LAYOUT_WORKERS = 4
RAW_CONSTRAINT_KEYS = {
    'AnchorDst', 'AnchorArgs', 'StretchAnchorDst', 'StretchAnchorArgs', 'AutoSize', 'HandleType',
    'RowReverse', 'HAlign', 'VAlign', 'ContentVAlign', 'MinRowHeight', 'MaxRowHeight',
    'FirstItemPosType', 'PosType', 'ContainerType', 'Column', 'Horizontal', 'RowSpacing',
    'ColumnSpacing', 'IgnoreInvisibleChild', 'FlexDirection', 'Direction', 'Wrap',
    'JustifyContent', 'AlignContent', 'AlignItems', 'AutoLength', 'FlexPaddingLeft',
    'FlexPaddingTop', 'FlexPaddingRight', 'FlexPaddingBottom', *ITEM_FIELDS,
    'PivotX', 'PivotY', 'PivotRotate', 'PivotScaleX', 'PivotScaleY',
}


def _ordered_queries(query, states, workers):
    """Keep at most workers requests outstanding and consume in source order."""
    if workers == 1:
        yield from map(query, states)
        return
    executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='ini-layout')
    pending = deque()
    states = iter(states)
    try:
        for state in islice(states, workers):
            pending.append(executor.submit(query, state))
        while pending:
            yield pending.popleft().result()
            for state in islice(states, 1):
                pending.append(executor.submit(query, state))
    finally:
        executor.shutdown(wait=True, cancel_futures=True)


def collect_layout(ini: Path, sections: dict, *, probe_hidden=False, workers=DEFAULT_LAYOUT_WORKERS) -> dict:
    if type(workers) is not int or not 1 <= workers <= DEFAULT_LAYOUT_WORKERS:
        raise ValueError('layout workers must be an integer between 1 and 4')
    request={'ini':str(ini.resolve()),'scanLayoutScripts':False,'select':{'all':[{'field':'name','op':'exists'}]},
             'include':['layout','layoutSources','visibility']}
    def query(state):
        current=dict(request)
        if state:current['state']=state
        response=call_json('ini_render','query','--request','-',request=current)
        data=response['data']
        if data['coordinateSpace']['origin']!='layout-world':raise ValueError('unexpected source coordinate system')
        return {'request':current,'coordinateSpace':data['coordinateSpace'],
                'nodes':data['nodes'],'diagnostics':response['diagnostics']}
    # The default snapshot is always first; it is the only source of visibility
    # blockers used to construct independent transient state requests.
    snapshots=[query([])]
    by_snapshot=[{n['name']:n for n in snapshots[0]['nodes']}]
    base=by_snapshot[0]
    selected={name:0 for name in sections}
    probes={}
    states={}
    node_probes={}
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
            states.setdefault(key,state)
            node_probes[name]=key
        if states:
            with closing(_ordered_queries(query,states.values(),min(workers,len(states)))) as results:
                for key,snapshot in zip(states,results):
                    snapshot_id=len(snapshots)
                    snapshots.append(snapshot)
                    by_name={n['name']:n for n in snapshot['nodes']}
                    by_snapshot.append(by_name)
                    probes[key]=(snapshot_id,by_name)
        for name,key in node_probes.items():
            snapshot_id,nodes=probes[key]
            if nodes.get(name,{}).get('layoutStatus')=='final':selected[name]=snapshot_id
    nodes={};clips=set()
    for name in sections:
        sid=selected[name];by_name=by_snapshot[sid]
        node=by_name.get(name)
        if node is None:
            nodes[name]={'status':'missing','snapshot':sid};continue
        parent=sections[name].get('._Parent')
        parent_node=by_name.get(parent)
        rect=node.get('stableRect');parent_rect=parent_node.get('stableRect') if parent_node else None
        status=node['layoutStatus']
        if status=='final' and parent in sections and (not parent_node or parent_node['layoutStatus']!='final'):
            status='parent-not-final'
        visibility = node.get('visibility', {})
        # The renderer also lists scroll relationships in clipChain. An applied
        # mask includes its own node and a measured clip rectangle.
        if name in visibility.get('clipChain', ()) and visibility.get('clipRect') is not None:
            clips.add(name)
        nodes[name]={'status':status,'rect':rect,'parentRect':parent_rect,'snapshot':sid,
            'sources':node.get('layoutSources',{}),'visibility':visibility,
            'rawConstraints':{k:v for k,v in sections[name].items() if k in RAW_CONSTRAINT_KEYS}}
    return {'request':request,'probeHidden':probe_hidden,'snapshots':snapshots,'nodes':nodes,
            'clipOwners':sorted(clips),
            'statusCounts':dict(Counter(n['status'] for n in nodes.values()))}


def restrict_layout_to_subtree(layout: dict, sections: dict, root: str) -> None:
    """Trim a private copy of full-frame measurements for an instance-owned Widget."""
    layout['nodes'] = {n: fact for n, fact in layout['nodes'].items() if n in sections}
    layout['nodes'][root]['parentRect'] = None
    layout['clipOwners'] = [n for n in layout['clipOwners'] if n in sections]
    for snapshot in layout['snapshots']:
        snapshot['nodes'] = [n for n in snapshot['nodes'] if n['name'] in sections]
        snapshot['coordinateSpace']['root'] = root


def measured_size(fact: dict) -> tuple[float, float] | None:
    # An unresolved parent affects local placement, but the renderer still measured this node.
    rect = fact.get('rect')
    if rect is not None and fact.get('status') in {'final', 'parent-not-final'}:
        return rect['w'], rect['h']
    return None


def rect_geometry(fact: dict, *, root=False,
                  parent_size: tuple[float, float] | None = None) -> tuple[float, float, float, float] | None:
    if fact.get('status')!='final' or fact.get('rect') is None:return None
    r=fact['rect'];w,h=r['w'],r['h']
    if root:return w,h,0.0,0.0
    p=fact.get('parentRect')
    if p is None:return None
    pw, ph = parent_size if parent_size is not None else (p['w'], p['h'])
    return w, h, r['x'] - p['x'] + (w - pw) / 2, p['y'] - r['y'] + (ph - h) / 2


def compare_local_layout(layout: dict, state: dict) -> dict:
    # The native renderer reports final positions AFTER Widget/Layout evaluation.
    target={n['name']:n for n in state['nodes']}
    differences=[];checked=[];unknown=[]
    root=layout['snapshots'][0]['coordinateSpace']['root']
    hit_geometry = layout.get('buttonHitGeometry', {})
    for name,fact in layout['nodes'].items():
        geometry=hit_geometry.get(name) or rect_geometry(fact,root=name==root)
        if geometry is None:
            unknown.append({'node':name,'reason':fact['status']});continue
        if name not in target:
            differences.append({'node':name,'reason':'missing target node'});continue
        n=target[name];w,h,x,y=geometry
        anchor=n.get('anchorPoint', {'x': 0.5, 'y': 0.5})
        actual=(n['contentSize']['width'],n['contentSize']['height'],
                n['position']['x'] + (0.5-anchor.get('x', 0.5))*n['contentSize']['width'],
                n['position']['y'] + (0.5-anchor.get('y', 0.5))*n['contentSize']['height'])
        delta=[float(a-b) for a,b in zip(actual,(w,h,x,y))]
        checked.append(name)
        if any(abs(d)>1e-6 for d in delta):differences.append({'node':name,'deltaWHXY':delta})
    return {'checked':len(checked),'unknown':unknown,'differences':differences,'ok':not differences}
