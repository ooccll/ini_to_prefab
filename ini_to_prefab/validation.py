from __future__ import annotations

from pathlib import Path
from .toolkit import call_json, sha256, write_json


def validate_renders(ini: Path, prefab: Path, output_root: Path, *, canvas: tuple[int, int],
                     mode: str, reference_origin=None, candidate_origin=None) -> dict:
    from verify_render import compare_images
    if min(canvas) <= 0: raise ValueError('canvas dimensions must be positive')
    if mode == 'canvas' and (reference_origin is None or candidate_origin is None):
        raise ValueError('canvas comparison requires both explicit render origins')
    if mode == 'content' and (reference_origin is not None or candidate_origin is not None):
        raise ValueError('content mode does not accept canvas origins')
    outputs = {k: output_root / name for k,name in {'reference':'legacy.png', 'candidate':'prefab.png', 'diff':'diff.png', 'report':'validation.json'}.items()}
    if any(p.exists() for p in outputs.values()): raise FileExistsError('validation artifacts already exist; choose a new output directory')
    inputs = {'ini': {'path':str(ini.resolve()),'sha256':sha256(ini)},
              'prefab': {'path':str(prefab.resolve()),'sha256':sha256(prefab)}}
    report = {'kind':'ini-render-validation', 'inputs':inputs, 'canvas':list(canvas),
              'mode':mode, 'stages':{}, 'acceptance':'not_evaluated', 'runtimeValidation':'not_computed'}
    output_root.mkdir(parents=True,exist_ok=True)
    stage='structuralValidation'
    try:
        report['structural']=call_json('prefab_tool','validate',str(prefab),'--force')
        report['stages'][stage]='success'
        stage='legacyRender'
        report['legacyRender']=call_json('ini_render','render','--ini',str(ini),'--out',str(outputs['reference']))
        if not outputs['reference'].is_file(): raise RuntimeError('legacy render did not write its output')
        report['stages'][stage]='success'
        stage='prefabRender'
        report['prefabRender']=render_prefab(prefab, outputs['candidate'], canvas)
        if not outputs['candidate'].is_file(): raise RuntimeError('prefab render did not write its output')
        report['stages'][stage]='success'
        stage='comparison'
        report['metrics']=compare_images(outputs['reference'],outputs['candidate'],outputs['diff'],mode=mode,
            reference_origin=reference_origin or (0,0),candidate_origin=candidate_origin or (0,0))
        report['stages'][stage]='computed';report['ok']=True
    except (RuntimeError,OSError,ValueError) as exc:
        report['ok']=False;report['stages'][stage]='failed';report['error']=str(exc)
    report['outputs']={k:str(p.resolve()) for k,p in outputs.items() if p.exists()}
    report['outputs']['report']=str(outputs['report'].resolve())
    write_json(outputs['report'],report)
    return report


def render_prefab(prefab: Path, output: Path, canvas: tuple[int, int]) -> dict:
    def render(path):
        return call_json('prefab_render', 'render', str(path), '--out', str(output),
                         '--canvas-w', str(canvas[0]), '--canvas-h', str(canvas[1]))
    if str(prefab.resolve()).isascii():
        return render(prefab)
    from .workspace import ascii_path
    assets = next((p for p in prefab.absolute().parents if p.name == 'assets'), None)
    if assets is None:
        raise ValueError('Native font rendering requires a prefab inside an assets directory')
    with ascii_path(assets.parent) as mapped:
        result = render(mapped / 'assets' / prefab.absolute().relative_to(assets))
        result['pathWorkaround'] = {'reason': 'native_font_unicode_path', 'sourceAssets': str(assets)}
        return result
