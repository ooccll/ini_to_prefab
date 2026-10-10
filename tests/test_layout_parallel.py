from collections import OrderedDict
import threading

import pytest

from ini_to_prefab import layout


def sections():
    return OrderedDict({
        'Root': {'._WndType':'WndFrame'},
        'Main': {'._WndType':'WndPageSet','._Parent':'Root'},
        'PageA': {'._WndType':'WndPage','._Parent':'Main','LockShowAndHide':'1'},
        'ChildA': {'._WndType':'Handle','._Parent':'PageA'},
        'PageB': {'._WndType':'WndPage','._Parent':'Main','LockShowAndHide':'1'},
        'Inner': {'._WndType':'WndPageSet','._Parent':'PageA'},
        'InnerA': {'._WndType':'WndPage','._Parent':'Inner','LockShowAndHide':'1'},
        'InnerB': {'._WndType':'WndPage','._Parent':'Inner','LockShowAndHide':'1'},
        'Hidden': {'._WndType':'WndWindow','._Parent':'Root','LockShowAndHide':'1'},
        'ChildHidden': {'._WndType':'Handle','._Parent':'Hidden'},
        'Missing': {'._WndType':'Handle','._Parent':'Root'},
        'Unmeasured': {'._WndType':'Handle','._Parent':'Root'},
        'ChildUnmeasured': {'._WndType':'Image','._Parent':'Unmeasured'},
    })


def response(request, source):
    state=request.get('state',[])
    visible={s['section'] for s in state if s['field']=='visible'}
    pages={s['section']:s['value'] for s in state if s['field']=='page'}
    seed=sum(sum(map(ord,s['section']+s['field']+s['value'])) for s in state)
    nodes=[]
    for name,cfg in source.items():
        if name=='Missing':continue
        blockers=[];cur=name
        while cur in source:
            c=source[cur]
            if c.get('LockShowAndHide')=='1' and cur not in visible:blockers.append(cur)
            if c.get('._WndType')=='WndPage' and pages.get(c['._Parent'])!=cur:blockers.append(cur)
            cur=c.get('._Parent')
        final=not blockers and name!='Unmeasured'
        nodes.append({'name':name,'layoutStatus':'final' if final else 'not-in-final-layout',
            'stableRect':{'x':seed,'y':0,'w':0 if name=='ChildA' else 100,'h':100} if final else None,
            'layoutSources':{'sample':name},
            'visibility':{'paintEligible':final,'blockingAncestor':blockers[-1] if blockers else None,
                          'clipChain':['PageA'] if name in {'ChildA','InnerA','InnerB'} else []}})
    return {'data':{'coordinateSpace':{'origin':'layout-world','root':'Root'},'nodes':nodes},
            'diagnostics':[{'stateSeed':seed}]}


def test_out_of_order_queries_preserve_exact_serial_contract_and_deduplication(tmp_path, monkeypatch):
    source=sections();calls=[]
    def serial_query(*args,request):
        calls.append(request)
        return response(request,source)
    monkeypatch.setattr(layout,'call_json',serial_query)
    serial=layout.collect_layout(tmp_path/'Root.ini',source,probe_hidden=True,workers=1)
    expected=calls[1:]
    keys=[tuple((s['section'],s['field'],s['value']) for s in r.get('state',[])) for r in expected]
    assert len(keys)==len(set(keys))==6
    assert serial['nodes']['PageA']['snapshot']==serial['nodes']['ChildA']['snapshot']
    assert serial['nodes']['Hidden']['snapshot']==serial['nodes']['ChildHidden']['snapshot']
    assert serial['nodes']['Unmeasured']['snapshot']==0
    assert serial['nodes']['Missing']['status']=='missing'
    assert serial['nodes']['ChildUnmeasured']['status']=='parent-not-final'
    assert serial['nodes']['ChildA']['rect']['w']==0
    lock=threading.Lock();barrier=threading.Barrier(4);later_done=threading.Event()
    active=peak=0;completed=[];started=[];base_done=False
    def parallel_query(*args,request):
        nonlocal active,peak,base_done
        if not base_done:
            base_done=True
            assert 'state' not in request
            return response(request,source)
        key=tuple((s['section'],s['field'],s['value']) for s in request.get('state',[]))
        index=keys.index(key)
        with lock:active+=1;peak=max(peak,active);started.append(key)
        try:
            if index<4:barrier.wait(timeout=5)
            if index==0:assert later_done.wait(timeout=5)
            return response(request,source)
        finally:
            with lock:completed.append(index);active-=1
            if index!=0:later_done.set()
    monkeypatch.setattr(layout,'call_json',parallel_query)
    parallel=layout.collect_layout(tmp_path/'Root.ini',source,probe_hidden=True)
    assert peak==4 and active==0
    assert sorted(started)==sorted(keys)
    assert completed[0]!=0
    assert parallel==serial
    assert not (tmp_path/'Root.ini').exists()


@pytest.mark.parametrize('workers',[1,2,3,4])
def test_explicit_worker_counts_preserve_state_selection(tmp_path,monkeypatch,workers):
    source=sections()
    monkeypatch.setattr(layout,'call_json',lambda *args,request:response(request,source))
    serial=layout.collect_layout(tmp_path/'Root.ini',source,probe_hidden=True,workers=1)
    assert layout.collect_layout(tmp_path/'Root.ini',source,probe_hidden=True,workers=workers)==serial


@pytest.mark.parametrize('workers',[0,-1,5,1.5,True,'4'])
def test_invalid_worker_count_fails_before_query(tmp_path,monkeypatch,workers):
    def forbidden(*args,**kwargs):raise AssertionError('No query should run')
    monkeypatch.setattr(layout,'call_json',forbidden)
    with pytest.raises(ValueError,match='between 1 and 4'):
        layout.collect_layout(tmp_path/'Root.ini',sections(),probe_hidden=True,workers=workers)


@pytest.mark.parametrize('failure',['tool','coordinate_space','missing_node_name'])
def test_failed_probe_cancels_remaining_requests_and_joins_workers(tmp_path,monkeypatch,failure):
    source=OrderedDict({'Root':{'._WndType':'WndFrame'},**{
        f'Hidden{i}':{'._WndType':'WndWindow','._Parent':'Root','LockShowAndHide':'1'} for i in range(20)}})
    calls=[];lock=threading.Lock();active=0
    def query(*args,request):
        nonlocal active
        if not request.get('state'):return response(request,source)
        name=request['state'][0]['section']
        with lock:calls.append(name);active+=1
        try:
            result=response(request,source)
            if name=='Hidden0':
                if failure=='tool':raise RuntimeError('injected tool failure')
                if failure=='coordinate_space':result['data']['coordinateSpace']['origin']='unsupported'
                else:result['data']['nodes']=[{}]
            return result
        finally:
            with lock:active-=1
    monkeypatch.setattr(layout,'call_json',query)
    with pytest.raises((RuntimeError,ValueError,KeyError)):
        layout.collect_layout(tmp_path/'Root.ini',source,probe_hidden=True)
    assert 1<=len(calls)<=4 and active==0
    assert not any(t.name.startswith('ini-layout') for t in threading.enumerate())


def test_default_query_only_does_not_launch_probe_pool(tmp_path,monkeypatch):
    source=sections();calls=[]
    def query(*args,request):calls.append(request);return response(request,source)
    def forbidden(*args,**kwargs):raise AssertionError('No probe pool should be needed')
    monkeypatch.setattr(layout,'call_json',query)
    monkeypatch.setattr(layout,'ThreadPoolExecutor',forbidden)
    result=layout.collect_layout(tmp_path/'Root.ini',source,probe_hidden=False)
    assert len(calls)==len(result['snapshots'])==1
