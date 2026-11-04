"""Isolate publication/cache regressions from the external UITex converter.

These tests use PNG bytes as a fake UITex input; real decoding and converter
invocation are covered separately by test_official_resources and empty_frames.
"""
import copy
from pathlib import Path
import shutil
from ini_to_prefab import atlas, visual, resource_identity, official_resources
from ini_to_prefab.toolkit import sha256


def fake_backend(monkeypatch, source, base, packed, cut_name='frame_0000.png'):
    original_catalog, original_groups, original_fingerprint = atlas.frame_catalog, visual.animation_groups, resource_identity.source_fingerprint
    def fake(p): return p.read_bytes().startswith(b'\x89PNG')
    monkeypatch.setattr(atlas, 'frame_catalog', lambda p, **k: [{'index': 0, 'width': 12, 'height': 12}] if fake(p) else original_catalog(p, **k))
    monkeypatch.setattr(visual, 'animation_groups', lambda p: {} if fake(p) else original_groups(p))
    monkeypatch.setattr(resource_identity, 'source_fingerprint', lambda p, cache=None: {'source': sha256(p)} if fake(p) else original_fingerprint(p, cache))
    calls = []
    def convert(src, client, work, **kwargs):
        calls.append(src)
        folder = Path(work) / 'fake-official'
        folder.mkdir(parents=True, exist_ok=True)
        output = folder / 'atlas'
        shutil.copy2(src, atlas.asset_file(output, '.png'))
        shutil.copy2(atlas.asset_file(base, '.ktx'), atlas.asset_file(output, '.ktx'))
        cuts = folder / 'cuts'
        cuts.mkdir(exist_ok=True)
        shutil.copy2(src, cuts / cut_name)
        from ini_to_prefab.creator_atlas import game_frames, merge_metas
        payload = copy.deepcopy(packed)
        payload['frames'] = {k: v for k, v in payload['frames'].items() if '__slice' not in k}
        _, meta = merge_metas(payload, 12, 12, {}, {})
        return {'empty': False, 'base': output, 'packed': payload, 'cuts': [cuts / cut_name],
                'entries': game_frames(meta) + [{'name': 'animates', 'animates': {}}], 'log': ''}
    monkeypatch.setattr(official_resources, 'convert_atlas', convert)
    return calls
