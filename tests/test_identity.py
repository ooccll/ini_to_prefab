from collections import OrderedDict
from pathlib import Path
import copy
import uuid

import pytest

from test_migration import source,build,audit_for,op
from ini_to_prefab.core import PrefabBuilder,_write_atlas_meta
from ini_to_prefab.planning import symbolic_plan,simplify,logical_identity
from ini_to_prefab.toolkit import call_json,read_json


def keyed(plan):return {n['key']:n for n in plan['nodes']}


def test_folding_a_handle_preserves_every_other_source_node_fileid():
    s=source();objects,_=build(s)
    folded,_,_=simplify(objects,audit_for(s),{'collapseHandles':[op('Handle')]})
    before=keyed(symbolic_plan(objects,'scope/ui/screen.ini'))
    after=keyed(symbolic_plan(folded,'scope/ui/screen.ini'))
    assert set(before)-set(after)=={'n/source/Handle'}
    assert all(before[k]['fileId']==v['fileId'] for k,v in after.items())


def test_inserting_or_reparenting_a_source_node_does_not_renumber_identity():
    s=source();objects,_=build(s)
    before=keyed(symbolic_plan(objects,'scope'))
    s2=OrderedDict([('Root',s['Root']),('New',{'._WndType':'WndWindow','._Parent':'Root'}),*list(s.items())[1:]])
    s2['Label']=dict(s2['Label'],**{'._Parent':'New'})
    objects2,_=build(s2);after=keyed(symbolic_plan(objects2,'scope'))
    assert all(before[k]['fileId']==after[k]['fileId'] for k in before)


def test_absolute_client_directory_is_not_part_of_the_source_identity():
    a=logical_identity('desktop',Path('C:/Clients/One/ui/Config/Default/Test.ini'),Path('C:/Clients/One'))
    b=logical_identity('desktop',Path('D:/Other/Two/ui/Config/Default/Test.ini'),Path('D:/Other/Two'))
    assert a==b=='desktop/ui/config/default/test.ini'
    objects,_=build(source())
    assert symbolic_plan(objects,a)==symbolic_plan(objects,b)
    assert symbolic_plan(objects,'another/'+a)['assetUuid']!=symbolic_plan(objects,a)['assetUuid']


def test_internal_edit_nodes_have_distinct_owner_based_stable_identities(tmp_path):
    class Resolver:
        def resolve(self,*args):return None
    s=OrderedDict({'Root':{'._WndType':'WndFrame'},'EditA':{'._WndType':'WndEdit','._Parent':'Root'},
        'EditB':{'._WndType':'WndEdit','._Parent':'Root'}})
    objects=PrefabBuilder('Root',s,{'warnings':[],'errors':[]},Resolver()).build()
    plan=symbolic_plan(objects,'edits')
    keys=set(keyed(plan))
    assert 'n/internal/EditA/TEXT_LABEL' in keys and 'n/internal/EditB/TEXT_LABEL' in keys
    assert all('_migrationOrigin' not in n['attrs'] for n in plan['nodes'])
    target=tmp_path/'edits.prefab'
    call_json('prefab_tool','create',str(target),'--plan','-','--force','--allow-unknown',request=plan)
    assert call_json('prefab_tool','validate',str(target))['errors']==0


@pytest.mark.parametrize(('kind', 'fields', 'suffix', 'role'), [
    ('Image', {'ImageType': '7'}, '__background', 'background'),
    ('Text', {'EventID': '1'}, '__text', 'event-text'),
    ('SFX', {'Scale': '2', 'EventID': '1'}, '__sfx', 'sfx'),
    ('WndFrame', {'IsCustomDragable': '1', 'DragAreaWidth': '8', 'DragAreaHeight': '8'}, '__dragArea', 'drag-area'),
])
def test_helper_names_only_reserve_final_siblings_and_keep_stable_ids(kind, fields, suffix, role):
    base = 'Owner' + suffix
    src = {
        'Root': {'._WndType': 'WndFrame'},
        'Owner': {'._WndType': kind, '._Parent': 'Root', **fields},
        'Other': {'._WndType': 'WndWindow', '._Parent': 'Root'},
        base: {'._WndType': 'WndButton', '._Parent': 'Other'},
        base + '_': {'._WndType': 'WndWindow', '._Parent': 'Other'},
    }
    renderer_key = 'n/internal/Owner/' + role
    source_key = 'n/source/' + base
    previous_ids = None
    for parent, expected in [('Other', base), ('Owner', base + '__')]:
        for name in (base, base + '_'):
            src[name]['._Parent'] = parent
        objects, _ = build(src)
        nodes = keyed(symbolic_plan(objects, 'test'))
        assert (nodes[renderer_key]['name'], nodes[renderer_key]['parent']) == (expected, 'n/source/Owner')
        assert (nodes[source_key]['name'], nodes[source_key]['parent']) == (base, 'n/source/' + parent)
        ids = (nodes[renderer_key]['fileId'], nodes[source_key]['fileId'])
        assert ids[0] != ids[1]
        if previous_ids:
            assert ids == previous_ids
        previous_ids = ids


def test_fold_keeps_handle_when_source_child_would_shadow_renderer():
    src = {
        'Root': {'._WndType': 'WndFrame'},
        'Image': {'._WndType': 'Image', '._Parent': 'Root', 'ImageType': '7'},
        'Group': {'._WndType': 'Handle', '._Parent': 'Image'},
        'Image__background': {'._WndType': 'Text', '._Parent': 'Group'},
    }
    objects, _ = build(src)
    with pytest.raises(ValueError, match='ambiguous exported child path'):
        simplify(objects, audit_for(src), {'collapseHandles': [op('Group')]})


def test_new_atlas_metadata_uses_fresh_uuid4_for_independent_imports(tmp_path):
    plist={'metadata':{'size':'{10,10}'},'frames':{'legacy_0000.tga':{'frame':'{{0,0},{10,10}}','sourceSize':'{10,10}','offset':'{0,0}'}}}
    a=tmp_path/'one'/'atlas';b=tmp_path/'two'/'atlas'
    a.parent.mkdir();b.parent.mkdir()
    _write_atlas_meta(a,plist,'ui/image/source.uitex');_write_atlas_meta(b,plist,'ui/image/source.uitex')
    identifiers = []
    for base in (a, b):
        texture = read_json(Path(str(base)+'.png.meta'))
        atlas = read_json(Path(str(base)+'.plist.meta'))
        identifiers += [texture['uuid'], atlas['uuid'], atlas['subMetas']['legacy_0000.tga']['uuid']]
        assert atlas['rawTextureUuid'] == texture['uuid']
    assert len(set(identifiers)) == 6
    assert all(uuid.UUID(value).version == 4 for value in identifiers)
