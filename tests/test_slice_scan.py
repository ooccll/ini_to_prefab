from pathlib import Path

import pytest

from ini_to_prefab.slice_scan import collect_ini_uses, discover_ini_files
from ini_to_prefab.visual import resource_frames


@pytest.mark.parametrize('encoding', ['gbk', 'utf-8-sig', 'utf-16'])
def test_recursive_scan_preserves_unicode_and_uses_runtime_image_frame(tmp_path, encoding):
    folder = tmp_path / '界面'
    folder.mkdir()
    ini = folder / '皮肤.INI'
    text = ('[图片 Image=例子]\n._WndType=Image\nImage=ui/Image/宫格 Frame=2 Image=示例.UITex\n'
            'ImageType=11\nGroup=3\nNormalGroup=3\n'
            '[空帧]\n._WndType=Image\nImage=ui/Image/宫格.UITex\nImageType=12\nFrame=-1\n'
            '[普通]\n._WndType=Image\nImage=ui/Image/plain.UITex\nImageType=0\n')
    ini.write_text(text, encoding=encoding)
    other = tmp_path / 'unused.txt'
    other.write_text(text, encoding=encoding)
    events = []
    inputs = {}
    count, uses, warnings = collect_ini_uses(tmp_path, inputs=inputs, progress=lambda *args: events.append(args))
    assert not warnings
    assert discover_ini_files(tmp_path) == [ini]
    assert count == 1 and set(inputs) == {ini}
    assert events == [(1, 1, Path('界面/皮肤.INI'))]
    first, second = uses
    assert first.section == '图片 Image=例子'
    assert first.image == 'ui/Image/宫格 Frame=2 Image=示例.UITex'
    assert first.image_type == 11 and first.ini == Path('界面/皮肤.INI')
    groups = {3: [{'frame_index': 12}]}
    assert resource_frames(first.cfg, first.fact, groups)['normal'][0]['frame_index'] == 0
    assert resource_frames(second.cfg, second.fact, groups) == {}


def test_animated_controls_translate_animate_type_and_button_default_groups(tmp_path):
    ini = tmp_path / 'animated.ini'
    ini.write_text(
        '[Button]\n._WndType=WndButton\nAnimateType=8\nImage=ui/Image/button.UITex\n'
        'NormalGroup=1\nMouseOverGroup=2\nFrame=99\nImageType=19\n'
        '[Animate]\n._WndType=Animate\nAnimateType=9\nImage=ui/Image/animate.UITex\nGroup=1\nFrame=99\n'
        '[Checkbox]\n._WndType=WndCheckBox\nAnimateType=10\nImage=ui/Image/check.UITex\nCheckAndEnable=2\n'
        '[OrdinaryButton]\n._WndType=WndButton\nImageType=10\nImage=ui/Image/ordinary.UITex\n',
        encoding='utf-8')
    _, uses, warnings = collect_ini_uses(tmp_path)
    assert not warnings
    assert [(use.section, use.image_type) for use in uses] == [('Button', 10), ('Animate', 11), ('Checkbox', 12)]
    groups = {k: [{'frame_index': i} for i in indices] for k, indices in enumerate([(4,), (5, 6), (7,)])}
    button, animated, checkbox = uses
    states = resource_frames(button.cfg, button.fact, groups)
    assert states['normal'] == groups[1] and states['hover'] == groups[2]
    assert states['pressed'] == states['disabled'] == groups[0]
    assert resource_frames(animated.cfg, animated.fact, groups) == {'normal': groups[1]}
    assert resource_frames(animated.cfg, animated.fact, {}) == {}
    states = resource_frames(checkbox.cfg, checkbox.fact, groups, checkbox_defaults=True)
    assert states['checked'] == groups[2] and states['unchecked'] == groups[0]


def test_game_ini_prefers_gbk_even_if_the_bytes_are_valid_utf8(tmp_path):
    (tmp_path / 'source.ini').write_text(
        '[页签]\n._WndType=Image\nImageType=11\nImage=ui/Image/煤.UITex\n', encoding='gbk')
    _, uses, warnings = collect_ini_uses(tmp_path)
    assert not warnings
    assert uses[0].section == '页签' and uses[0].image == 'ui/Image/煤.UITex'


def test_icon_alias_uses_client_table_and_watches_missing_file(tmp_path):
    root = tmp_path / 'client/ui/Config/Default'
    root.mkdir(parents=True)
    (root / 'icon.ini').write_text(
        '[Icon]\n._WndType=Image\nImage=FromIconID\nImageType=10\nFrame=123\n'
        '[Missing]\n._WndType=Image\nImage=FromIconID\nImageType=11\nFrame=234\n',
        encoding='utf-8')
    table = tmp_path / 'client/ui/Scheme/Case/icon.txt'
    inputs = {}
    _, uses, warnings = collect_ini_uses(root, inputs=inputs)
    assert not uses
    assert [row['code'] for row in warnings] == ['icon_unresolved', 'icon_unresolved']
    assert inputs[table] is None

    table.parent.mkdir(parents=True)
    table.write_text('ID\tFileName\tFrame\n123\tPanel\\道具.UITex\t7\n', encoding='gbk')
    inputs = {}
    _, uses, warnings = collect_ini_uses(root, inputs=inputs)
    assert len(warnings) == 1 and warnings[0]['section'] == 'Missing'
    assert uses[0].image == 'ui/Image/icon/Panel/道具.UITex'
    assert uses[0].fact['resource']['selectedFrame'] == 7
    assert len(inputs[table]) == 64


def test_invalid_reference_does_not_block_other_files(tmp_path):
    (tmp_path / '坏.ini').write_bytes(b'[Bad]\nImageType=10\n.\x00')
    (tmp_path / 'ok.ini').write_text(
        '[Bad]\n._WndType=Image\nImageType=11\nImage=ui/Image/bad.UITex\nFrame=nope\n'
        '[Valid]\n._WndType=Image\nImageType=19\nImage=ui/Image/valid.UITex\nFrame=9\n',
        encoding='utf-8')
    count, uses, warnings = collect_ini_uses(tmp_path)
    assert count == 2 and [use.section for use in uses] == ['Valid']
    assert {warning['code'] for warning in warnings} == {'ini_read_failed', 'invalid_image_reference'}


def test_list_node_only_expands_nonempty_state_frames(tmp_path):
    (tmp_path / 'list.ini').write_text(
        '[ListItem]\n._WndType=WndListNode\nImage=ui/Image/list.UITex\nImageType=10\n'
        'Frame=99\nNormalFrame=3\nMouseOverFrame=-1\nMouseDownFrame=3\nSelectedFrame=5\n',
        encoding='utf-8')
    _, uses, warnings = collect_ini_uses(tmp_path)
    assert not warnings
    assert [resource_frames(use.cfg, use.fact, {})['normal'][0]['frame_index'] for use in uses] == [3, 5]
