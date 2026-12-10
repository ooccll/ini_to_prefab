from pathlib import Path

import pytest

from ini_to_prefab import pipeline
from ini_to_prefab.animation_generation import create_clip_files, generated_clip_uuid, plan_missing_clips
from ini_to_prefab.animations import find_existing_clips
from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.toolkit import sha256, write_json


def write_clip(path, clip_uuid):
    meta = path.with_suffix('.anim.meta')
    write_json(path, {'__type__': 'cc.AnimationClip', '_name': path.stem, 'curveData': {}, 'events': []})
    write_json(meta, {'uuid': clip_uuid, 'importer': 'animation-clip'})
    return meta


def test_lookup_uses_matching_interface_and_leaves_other_clips_unbound(tmp_path):
    assets = tmp_path / 'assets'
    prefab = assets / 'Prefab/LoginPassword.prefab'
    relative_path = 'Animation/Login/LoginPassword/Animate_OptionQuit.anim'
    clip_path = assets / relative_path
    clip_uuid = '77f88c26-6cee-59ef-a4d5-0f72b1a22a54'
    meta_path = write_clip(clip_path, clip_uuid)
    foreign = assets / 'Animation/Login/OtherScreen'
    write_clip(foreign / clip_path.name, '11111111-1111-4111-8111-111111111111')
    write_clip(foreign / 'Animate_OnlyOnOtherScreen.anim', '22222222-2222-4222-8222-222222222222')
    sections = {
        'LoginPassword': {'._WndType': 'WndFrame'},
        'Animate_OptionQuit': {'._WndType': 'Animate', '._Parent': 'LoginPassword', 'Image': 'a'},
        'Animate_OnlyOnOtherScreen': {'._WndType': 'Animate', '._Parent': 'LoginPassword', 'Image': 'a'},
    }

    clips, warnings = find_existing_clips(prefab, sections)

    assert set(clips) == {'Animate_OptionQuit'}
    assert clips['Animate_OptionQuit']['uuid'] == clip_uuid
    assert clips['Animate_OptionQuit']['asset'] == relative_path
    assert {record['path']: record['sha256'] for record in clips['Animate_OptionQuit']['inputs']} == {
        str(path.resolve()): sha256(path) for path in (clip_path, meta_path)
    }
    assert [(warning['code'], warning['node']) for warning in warnings] == [
        ('animation_clip_missing', 'Animate_OnlyOnOtherScreen'),
    ]


def test_lookup_prefers_the_matching_prefab_subfolder(tmp_path):
    assets = tmp_path / 'assets'
    sections = {'Animate_Exit': {'._WndType': 'Animate'}}
    first = 'Animation/Login/Screen/Animate_Exit.anim'
    second = 'Animation/Demo/Screen/Animate_Exit.anim'
    write_clip(assets / first, '11111111-1111-4111-8111-111111111111')
    write_clip(assets / second, '22222222-2222-4222-8222-222222222222')

    clips, warnings = find_existing_clips(assets / 'Prefab/Login/Screen.prefab', sections)
    assert clips['Animate_Exit']['asset'] == first
    assert warnings == []

    clips, warnings = find_existing_clips(assets / 'Prefab/Screen.prefab', sections)
    assert clips == {}
    assert warnings[0]['reason'] == 'ambiguous'

    write_clip(assets / first, generated_clip_uuid(Path(first)))
    clips, warnings = find_existing_clips(assets / 'Prefab/Screen.prefab', sections)
    assert clips['Animate_Exit']['asset'] == second
    assert not warnings


def test_publication_reuses_clip_and_logs_missing_clip_once(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    ui = tmp_path / 'client/ui'
    ini = ui / 'Config/Default/Screen.ini'
    ini.parent.mkdir(parents=True)
    ini.write_text(
        '[Screen]\n._WndType=WndFrame\nWidth=100\nHeight=100\n'
        '[Animate_Existing]\n._WndType=Animate\n._Parent=Screen\n'
        '[Animate_Missing]\n._WndType=Animate\n._Parent=Screen\n',
        encoding='ascii',
    )
    schemes = ui / 'Scheme/Elem'
    schemes.mkdir(parents=True)
    for filename in ('Font.ini', 'fontlist.ini'):
        (schemes / filename).write_text('[0]\n', encoding='ascii')
    assets = tmp_path / 'project/assets'
    asset_path = 'Animation/Group/Screen/Animate_Existing.anim'
    clip = assets / asset_path
    clip_uuid = '77f88c26-6cee-59ef-a4d5-0f72b1a22a54'
    meta = write_clip(clip, clip_uuid)
    before = {path: (sha256(path), path.stat().st_mtime_ns) for path in (clip, meta)}
    messages = []

    result = pipeline.automatic_convert(ini, prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas',
                                        progress=messages.append)

    assert result.ok, result.report
    assert result.report['visualBindings']['Animate_Existing']['animationClip'] == clip_uuid
    assert result.report['visualBindings']['Animate_Missing']['playbackImplemented'] is False
    assert {(ref['field'], ref['asset']) for ref in result.report['resourceReferences']['external']
            if ref['uuid'] == clip_uuid} == {('_defaultClip', asset_path), ('_clips.0', asset_path)}
    assert result.report['finalValidation']['animationFrames']['clips'] == 1
    assert [msg for msg in messages if '动画片段' in msg] == ['节点 Animate_Missing 无法生成动画片段，保留静态画面。源动画组缺失或为空']
    assert set((assets / 'Animation').rglob('*.anim')) == {clip}
    assert {path: (sha256(path), path.stat().st_mtime_ns) for path in (clip, meta)} == before


@pytest.mark.parametrize('interval, available, expected', [
    (0, True, '毫秒间隔'), (33, False, 'SpriteFrame'),
])
def test_missing_frame_or_interval_keeps_the_whole_node_static(tmp_path, interval, available, expected):
    name = 'Loading'
    frame_id = '11111111-1111-4111-8111-111111111111'
    source = {'rawPath': 'icon.UITex', 'groups': {0: [
        {'frame_index': 7, 'interval_ms': 33}, {'frame_index': 5, 'interval_ms': interval}]}}

    class Resolver:
        def resolve(self, image, index, image_type=0):
            return {'uuid': frame_id} if index == 7 or available else None

    sections = {name: {'._WndType': 'Animate', 'Image': 'icon.UITex'}}
    builder = PrefabBuilder(name, sections, {'warnings': []}, Resolver(),
                            visual_assets={'images': {'icon': source}})
    prefab = tmp_path / 'assets/Prefab/Test.prefab'
    _, warnings = find_existing_clips(prefab, sections)
    assert not plan_missing_clips(builder, prefab, warnings)
    assert expected in builder.report['warnings'][-1]['detail']
    assert not (tmp_path / 'assets/Animation').exists()


def test_clip_dry_run_conflict_and_failed_prefab_creation(tmp_path):
    identifier = '22222222-2222-4222-8222-222222222222'
    assets = tmp_path / 'assets'
    target = assets / 'Prefab/Login.prefab'
    clips = {'Loading': {'asset': 'Animation/Login/Loading.anim', 'uuid': identifier,
                         'sequence': [[identifier, 33]], 'loop': True, 'metaHash': None}}
    clip = assets / clips['Loading']['asset']
    with create_clip_files(clips, target, dry_run=True):
        assert not assets.exists()
    with pytest.raises(RuntimeError, match='failed'):
        with create_clip_files(clips, target, dry_run=False):
            assert clip.is_file()
            raise RuntimeError('Prefab creation failed')
    assert not list(assets.rglob('*.meta')) and not clip.exists()
    clip.write_bytes(b'authored')
    with pytest.raises(FileExistsError):
        with create_clip_files(clips, target, dry_run=False):
            pytest.fail('an authored clip was replaced')
    assert clip.read_bytes() == b'authored'
