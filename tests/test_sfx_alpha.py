import pytest

from test_native_mapping import build, node
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json, read_json


@pytest.mark.parametrize('alpha,expected', [(None, 255), ('0', 0), ('1', 255),
    ('0.5', 127), ('0.25', 63), ('0.999', 254), ('-0.5', 0), ('2', 255)])
def test_window_sfx_normalized_alpha_survives_prefab_serialization(tmp_path, alpha, expected):
    cfg = {'._WndType': 'WndSFX', '._Parent': 'Root', 'SFXFile': 'effect.pss'}
    if alpha is not None:
        cfg['Alpha'] = alpha
    _, objects, _ = build({'Effect': cfg})
    target = tmp_path / 'Sfx.prefab'
    call_json('prefab_tool', 'create', target, '--force', '--allow-unknown', '--plan', '-',
              request=symbolic_plan(objects, 'sfx-alpha-test'))
    effect = node(read_json(target), 'Effect')
    assert effect['_opacity'] == effect['_color']['a'] == expected
    assert call_json('prefab_tool', 'validate', target)['errors'] == 0


@pytest.mark.parametrize('kind', ['SFX', 'Image', 'Handle'])
@pytest.mark.parametrize('alpha,expected', [(None, 255), ('0', 0), ('1', 1), ('128', 128), ('255', 255)])
def test_item_sfx_and_other_nodes_keep_byte_alpha(kind, alpha, expected):
    cfg = {'._WndType': kind, '._Parent': 'Root'}
    if alpha is not None:
        cfg['Alpha'] = alpha
    _, objects, _ = build({'Effect': cfg})
    effect = node(objects, 'Effect')
    assert effect['_opacity'] == effect['_color']['a'] == expected


def test_scaled_sfx_child_inherits_alpha_once():
    _, objects, _ = build({
        'Effect': {'._WndType': 'WndSFX', '._Parent': 'Root', 'Alpha': '0.5', 'Scale': '5.3'},
        'Content': {'._WndType': 'Handle', '._Parent': 'Effect', 'Alpha': '128'},
    }, root={'._WndType': 'WndFrame', 'Alpha': '128'})
    assert node(objects, 'Root')['_opacity'] == 128
    assert node(objects, 'Effect')['_opacity'] == 127
    assert node(objects, 'Effect__sfx')['_opacity'] == node(objects, 'Effect__sfx')['_color']['a'] == 255
    assert node(objects, 'Content')['_opacity'] == 128


@pytest.mark.parametrize('alpha', ['nan', 'inf', '-inf'])
def test_nonfinite_window_alpha_is_reported(alpha):
    _, objects, report = build({'Effect': {'._WndType': 'WndSFX', '._Parent': 'Root', 'Alpha': alpha}})
    assert node(objects, 'Effect')['_opacity'] == 255
    assert any(w['code'] == 'sfx_alpha_invalid' for w in report['warnings'])
