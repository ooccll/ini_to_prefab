"""Bind native Creator animation clips and validate their dependencies."""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
import uuid

from .toolkit import read_json, write_json


def find_existing_clips(prefab: Path, sections: dict) -> tuple[dict, list]:
    from .animation_generation import generated_clip_uuid
    from .core import _int

    names = [name for name, cfg in sections.items()
             if cfg.get('._WndType') == 'Animate' and _int(cfg.get('LoopCount'), -1) != 0]
    if not names:
        return {}, []
    assets = next((p for p in prefab.parents if p.name.casefold() == 'assets'), None)
    candidates = defaultdict(list)
    preferred = None
    if assets is not None:
        animation_root = assets / 'Animation'
        prefab_folders = prefab.relative_to(assets).parts[1:-1]
        preferred = animation_root.joinpath(*prefab_folders, prefab.stem)
        stems = set(names)
        for path in animation_root.rglob('*.anim'):
            folders = path.relative_to(animation_root).parts[:-1]
            if (folders and (path.parent == preferred or folders[0].casefold() != 'iniconverted') and
                    path.parent.name.casefold() == prefab.stem.casefold() and path.stem in stems):
                if path.parent != preferred:
                    # Same-named screens in different folders can use different UITex groups.
                    # Keep the fallback search for authored clips, which often live under Login/.
                    try:
                        meta = read_json(path.with_suffix('.anim.meta'))
                        if isinstance(meta, dict) and meta.get('uuid') == generated_clip_uuid(path.relative_to(assets)):
                            continue
                    except (OSError, ValueError):
                        pass  # Report invalid candidates through the normal lookup below.
                candidates[path.stem].append(path)

    clips, warnings = {}, []
    for name in names:
        paths = candidates[name]
        options = [path for path in paths if path.parent == preferred] or paths
        warning = {'code': 'animation_clip_missing', 'node': name}
        if len(options) != 1:
            warnings.append(dict(warning, reason='ambiguous' if options else 'not_found',
                                 candidates=sorted(path.relative_to(assets).as_posix() for path in options)))
            continue
        path = options[0]
        meta_path = path.with_name(path.name + '.meta')
        try:
            data, meta_data = path.read_bytes(), meta_path.read_bytes()
            clip, meta = (json.loads(raw.decode('utf-8-sig')) for raw in (data, meta_data))
            if (not isinstance(clip, dict) or clip.get('__type__') != 'cc.AnimationClip' or
                    not isinstance(meta, dict) or meta.get('importer') != 'animation-clip' or
                    not isinstance(meta.get('uuid'), str)):
                raise ValueError('invalid animation clip or metadata')
            identifier = meta['uuid']
            uuid.UUID(identifier)
        except (OSError, ValueError) as exc:
            warnings.append(dict(warning, reason='invalid_asset', asset=path.relative_to(assets).as_posix(), error=str(exc)))
            continue
        clips[name] = {'uuid': identifier, 'asset': path.relative_to(assets).as_posix(), 'inputs': [
            {'path': str(source.resolve()), 'sha256': hashlib.sha256(raw).hexdigest()}
            for source, raw in ((path, data), (meta_path, meta_data))]}
    return clips, warnings


def add_animations(b):
    from .core import _int

    clips = b.visual_assets.get('existingAnimationClips', {})
    generated = b.visual_assets.get('generatedAnimationClips', {})
    for name, cfg in b.sections.items():
        if cfg.get('._WndType') != 'Animate':
            continue
        if _int(cfg.get('LoopCount'), -1) == 0:
            b.visual_bindings[name].update(playbackMode='stopped', playbackImplemented=True)
            continue
        asset = clips.get(name) or generated.get(name)
        if not asset:
            continue
        owner = b.sprite_targets[name]
        clip_ref = {'__uuid__': asset['uuid']}
        cid = b.add({'__type__': 'cc.Animation', '_name': '', '_objFlags': 0, 'node': {'__id__': owner},
                     '_enabled': True, '_defaultClip': clip_ref, '_clips': [clip_ref.copy()],
                     'playOnLoad': True, 'playOnLoadDelay': -1, '_id': ''})
        b.objects[owner]['_components'].append({'__id__': cid})
        b.visual_bindings[name].update(playbackImplemented=True, playbackMode='native_animation',
            timingMode='cocos_continuous_time', animationSource='generated' if name in generated else 'existing',
            animationClip=asset['uuid'], animationAsset=asset['asset'])


def clip_dependencies(prefab, refs, *, resolver=None):
    """Resolve UUIDs inside animation resources, which prefab-only scans miss."""
    import tempfile
    from .toolkit import call_json
    assets=next((p for p in Path(prefab).resolve().parents if p.name.lower()=='assets'),None)
    paths=sorted({str(assets/r['asset']) for r in refs if assets is not None
                  and str(r.get('asset','')).lower().endswith('.anim')})
    if not paths:return {'ok':True,'clips':0,'references':0,'missing':[]}
    payload=[{'animation':read_json(Path(p))} for p in paths]
    with tempfile.TemporaryDirectory(prefix='ini_animation_refs_') as folder:
        probe=Path(folder)/'references.prefab'
        write_json(probe,[{'__type__':'cc.Prefab','data':{'__id__':1}},
            {'__type__':'cc.Node','_name':'AnimationReferences','_parent':None,'_children':[],
             '_components':[],'animationResources':payload}])
        if resolver is not None:
            checked = resolver.references(probe)
        else:
            checked=call_json('prefab_tool','uuid',probe,'--resolve','--assets',assets)
            from .asset_identity import include_embedded_textures
            checked = include_embedded_textures(probe, checked, assets_root=assets)
    missing=[dict(r,clip=paths[int(r['field'].split('.')[1])]) for r in checked['refs'] if r.get('asset')=='(未找到)']
    return {'ok':not missing,'clips':len(paths),'references':checked['count'],'missing':missing}
