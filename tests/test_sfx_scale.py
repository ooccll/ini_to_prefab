import pytest

from test_native_mapping import build, node
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json, read_json


@pytest.mark.parametrize('kind', ['SFX', 'WndSFX'])
@pytest.mark.parametrize('scale,expected', [('5.300', 5.3), ('0.25', .25), ('0', 1), ('-2', 1), (None, 1)])
def test_sfx_scale_survives_pivot_pass_and_serialization(tmp_path, kind, scale, expected):
    cfg = {'._WndType': kind, '._Parent': 'Root', 'SFXFile': 'effect.pss', 'Left': '214', 'Top': '223'}
    if scale is not None:
        cfg['Scale'] = scale
    _, objects, _ = build({'Effect': cfg})
    target = tmp_path / 'Sfx.prefab'
    call_json('prefab_tool', 'create', target, '--force', '--allow-unknown', '--plan', '-',
              request=symbolic_plan(objects, 'sfx-test'))
    effect = node(read_json(target), 'Effect')
    assert effect['_trs']['array'][7:10] == pytest.approx([expected] * 3)
    assert effect['_trs']['array'][:2] == [114, -173]
    assert call_json('prefab_tool', 'validate', target)['errors'] == 0


def test_model_scale_multiplies_pivot_scale_once():
    _, objects, _ = build({'Effect': {'._WndType':'SFX','._Parent':'Root','Scale':'5.3',
                                     'PivotScaleX':'2','PivotScaleY':'.5','PivotRotate':'.3'}})
    effect = node(objects, 'Effect')
    assert effect['_trs']['array'][7:10] == pytest.approx([10.6, 2.65, 5.3])
    assert effect['_eulerAngles']['z'] == pytest.approx(-.3 * 180 / 3.141592653589793)


@pytest.mark.parametrize('with_child', [True, False])
def test_model_scale_does_not_resize_children_or_mouse_bounds(with_child):
    cfg = {'Effect': {'._WndType':'WndSFX','._Parent':'Root','Scale':'5.3','Width':'80','Height':'40'}}
    if with_child:
        cfg['Content'] = {'._WndType':'Handle','._Parent':'Effect','Left':'10','Top':'10','Width':'20','Height':'10'}
    else:
        cfg['Effect']['EventID'] = '273'
    _, objects, _ = build(cfg)
    owner, renderer = node(objects, 'Effect'), node(objects, 'Effect__sfx')
    assert owner['_trs']['array'][7:10] == [1,1,1]
    assert renderer['_trs']['array'][7:10] == [5.3,5.3,5.3]
    assert renderer['_trs']['array'][:2] == [0,0]
    assert [objects[r['__id__']]['__type__'] for r in renderer['_components']] == ['cc.SFX']
    if with_child:
        assert node(objects, 'Content')['_trs']['array'][7:10] == [1,1,1]


@pytest.mark.parametrize('scale', ['nan', 'inf', 'bad'])
def test_invalid_sfx_scale_is_reported_without_nonfinite_serialization(scale):
    _, objects, report = build({'Effect': {'._WndType':'SFX','._Parent':'Root','Scale':scale}})
    assert node(objects,'Effect')['_trs']['array'][7:10] == [1,1,1]
    assert any(w['code']=='sfx_scale_invalid' for w in report['warnings'])
