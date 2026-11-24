import copy

import pytest

from ini_to_prefab.resource_slices import apply_frame_slices, slice_requirements
from ini_to_prefab.atlas import asset_file, SUFFIXES
from ini_to_prefab.toolkit import read_json, sha256
from ini_to_prefab.publication import Publication
from ini_to_prefab import single_image
from test_atlas_cache import cached_atlas, prepare
from test_official_resources import installed, make_tga


@pytest.mark.parametrize('modes,expected', [([11], [64, 64, 0, 0]), ([12], [0, 0, 9, 9]),
    ([10], [64, 64, 9, 9]), ([11, 12], [64, 64, 9, 9]), ([11, 10], [64, 64, 9, 9]),
    ([18, 19], [64, 64, 9, 9])])
def test_shared_borders_union_axes(modes, expected):
    sub = dict(rawWidth=194, rawHeight=29, borderLeft=0, borderRight=0, borderTop=0, borderBottom=0)
    apply_frame_slices(sub, modes)
    assert [sub[k] for k in ('borderLeft', 'borderRight', 'borderTop', 'borderBottom')] == expected
    previous = copy.deepcopy(sub)
    apply_frame_slices(sub, [0])
    assert sub == previous


def test_requirements_include_all_button_states_and_animation_frames():
    groups = {1: [{'frame_index': 0}, {'frame_index': 2}], 2: [{'frame_index': 3}]}
    uses = [('Button', {'._WndType': 'WndButton', 'ImageType': '11', 'NormalGroup': '1', 'MouseOverGroup': '2'}, {}),
            ('Animate', {'._WndType': 'Animate', 'ImageType': '12', 'Group': '1'}, {})]
    assert slice_requirements(uses, groups) == {0: {11, 12}, 2: {11, 12}, 3: {11}}


def test_sliced_blur_collects_default_declared_and_resolved_frame_borders():
    uses = [
        ('Nine', {'._WndType': 'Image', 'ImageType': '17'}, {}),
        ('Horizontal', {'._WndType': 'Image', 'ImageType': '18', 'Frame': '3'}, {}),
        ('Vertical', {'._WndType': 'Image', 'ImageType': '19'},
         {'resource': {'frameKnown': True, 'selectedFrame': 5}}),
        ('Empty', {'._WndType': 'Image', 'ImageType': '19', 'Frame': '-1'}, {}),
    ]
    assert slice_requirements(uses) == {0: {17}, 3: {18}, 5: {19}}


def test_small_target_warning_uses_shared_nine_slice_borders():
    from ini_to_prefab.core import PrefabBuilder
    class Resolver:
        def resolve(self, *args):
            return {'uuid': 'frame', 'width': 194, 'height': 29, 'borders': [64, 64, 9, 9]}
    report = {'warnings': [], 'errors': []}
    sections = {'Root': {'._WndType': 'WndFrame'}, 'Horizontal': {
        '._WndType': 'Image', '._Parent': 'Root', 'Image': 'a', 'Frame': '0',
        'ImageType': '11', 'Width': '200', 'Height': '10'}}
    PrefabBuilder('Root', sections, report, Resolver()).build()
    assert any(w['code'] == 'nine_slice_small_target_review' and w['node'] == 'Horizontal'
               for w in report['warnings'])


def test_cache_publication_unions_axes_keeps_identity_and_rolls_back(cached_atlas, tmp_path, monkeypatch):
    _, _, _, atlas_root, base, _, cache, fingerprint = cached_atlas
    original = read_json(asset_file(base, '.plist.meta'))['subMetas']['legacy_0000.png']['uuid']
    packed = {s: sha256(asset_file(base, s)) for s in ('.png', '.ktx')}
    for index, (mode, expected) in enumerate([(11, [4, 4, 0, 0]), (12, [4, 4, 4, 4]), (11, [4, 4, 4, 4]), (0, [4, 4, 4, 4])]):
        work = tmp_path / f'round{index}'
        publication = Publication(work, tmp_path / 'journals', [atlas_root])
        manifest = prepare(cached_atlas, work, monkeypatch, image_type=mode, publication=publication)
        dest = work / 'candidate/project/assets/UIAtlas/Common/Test'
        for suffix in SUFFIXES:
            publication.add(asset_file(dest, suffix), asset_file(base, suffix))
        publication.commit(lambda: None)
        sub = read_json(asset_file(base, '.plist.meta'))['subMetas']['legacy_0000.png']
        assert sub['uuid'] == original
        assert [sub[k] for k in ('borderLeft', 'borderRight', 'borderTop', 'borderBottom')] == expected
        entry = next(e for e in read_json(asset_file(base, '.json')) if e['name'] == 'legacy_0000.png')
        assert entry['centerRect'] == {'x': expected[0], 'y': expected[2],
                                       'w': 12 - expected[0] - expected[1], 'h': 12 - expected[2] - expected[3]}
        assert {s: sha256(asset_file(base, s)) for s in packed} == packed
        assert manifest['cacheSummary']['packedReused'] == 1
    before = {p: p.read_bytes() for p in [cache, *base.parent.iterdir()] if p.is_file()}
    work = tmp_path / 'failure'
    publication = Publication(work, tmp_path / 'journals', [atlas_root])
    prepare(cached_atlas, work, monkeypatch, image_type=10, publication=publication)
    dest = work / 'candidate/project/assets/UIAtlas/Common/Test'
    for suffix in SUFFIXES:
        publication.add(asset_file(dest, suffix), asset_file(base, suffix))
    with pytest.raises(RuntimeError, match='injected'):
        publication.commit(lambda: (_ for _ in ()).throw(RuntimeError('injected')))
    assert all(p.read_bytes() == data for p, data in before.items())


def test_single_reuse_and_source_resize_keep_shared_axes(installed, tmp_path):
    from ini_to_prefab.creator_atlas import IdentityStore
    source = make_tga(installed)
    existing = tmp_path / 'live/Background'
    cache = tmp_path / 'cache.json'
    uid = None
    for index, modes in enumerate([(11,), (12,), (), (11,)]):
        if index == 3:
            source.with_suffix('.cfg').write_text('[PreSize]\nWidth=9\nHeight=6')
        work = tmp_path / str(index)
        dest = work / 'Background'
        pub = Publication(work, tmp_path / 'journals', [existing.parent, cache])
        identities = IdentityStore(tmp_path / 'identities', tmp_path / 'project')
        result = single_image.prepare(source, dest, installed, work, existing=existing, cache=cache,
            identities=identities, publication=pub, image_types=modes)
        for suffix in single_image.SUFFIXES:
            pub.add(asset_file(dest, suffix), asset_file(existing, suffix))
        identities.stage(work, pub)
        pub.commit(lambda: single_image.validate(existing))
        sub = single_image.validate(existing)['subMetas']['Background']
        uid = uid or sub['uuid']
        assert sub['uuid'] == uid
        assert sub['borderLeft'] == sub['borderRight'] == (3 if index == 3 else 4)
        assert sub['borderTop'] == sub['borderBottom'] == (0 if index == 0 else 2)
        assert result['packingStatus'] == ('reused' if index in (1, 2) else 'rebuilt')
