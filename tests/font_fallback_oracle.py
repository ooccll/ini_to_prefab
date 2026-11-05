"""Shared font-fallback probe for the opt-in real Creator/exporter check."""
from pathlib import Path
from unittest.mock import patch

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.visual import prepare_visual_assets
from ini_to_prefab.toolkit import call_json, read_json, write_json, sha256
from ini_to_prefab.planning import symbolic_plan


def prepare_probe(out, project, fonts):
    client = out / 'font-client'
    source = client / 'ui/Font/missing-in-creator.ttf'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'Unmatched font fingerprint: this source must never be imported')
    sections = {'Root': {'._WndType':'WndFrame','Width':'300','Height':'80'},
        'FallbackText': {'._WndType':'Text','._Parent':'Root','FontScheme':'18',
                         '$Text':'字体回退测试','OrgText':'1','Width':'280','Height':'50'}}
    facts = {'nodes': {'FallbackText': {'text': {'fontPath':str(source), 'fontSize':24,
        'resolved':'字体回退测试','color':[240,230,220,255],'stroke':2,'strokeColor':[0,0,0,255],
        'shadow':1,'shadowColor':[10,10,10,255]}}}}
    def scheme(path):
        return {'18':{'FontID':'0','FontScale':'1.5','BorderSize':'2','ProjectionSize':'1'}} if path.name=='Font.ini' else {
            '0':{'File':'ui/Font/missing-in-creator.ttf','Size':'16'}}
    # Use the real resource preparation path with fixture source facts, then
    # import the selected existing font into the disposable project only.
    stage = out / 'font-stage/assets'
    before = {p:sha256(p) for p in fonts.rglob('*') if p.is_file()}
    with patch('ini_to_prefab.toolkit.read_ini', scheme):
        manifest = prepare_visual_assets([{'sections':sections,'visual':facts}], client, out/'old', stage, fonts)
    assert all(sha256(p)==digest for p,digest in before.items())
    assert len(manifest['fonts']) == 1
    entry = next(iter(manifest['fonts'].values()))
    assert entry['fallback'] and not entry['publish']
    import shutil
    target = project/'assets/Fonts/Base/fzht_GBK.TTF'
    target.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ('', '.meta'):
        selected=Path(entry['stagedPath']+suffix); dest=Path(str(target)+suffix)
        if dest.exists(): assert sha256(dest)==sha256(selected)
        else: shutil.copy2(selected,dest)
    builder=PrefabBuilder('Root', sections, {'warnings':[]}, None, visual_assets=manifest, visual_facts=facts)
    objects=builder.build()
    prefab=project/'assets/Prefab/FontFallback.prefab'
    prefab.parent.mkdir(parents=True,exist_ok=True)
    call_json('prefab_tool','create',prefab,'--plan','-','--force','--allow-unknown',request=symbolic_plan(objects,'font-fallback-oracle'))
    refs=call_json('prefab_tool','uuid',prefab,'--resolve')
    assert any(r.get('uuid')==entry['uuid'] and r.get('asset','').endswith('fzht_GBK.TTF') for r in refs['refs'])
    write_json(out/'font-fallback-manifest.json',manifest)
    return {'source':str(prefab),'prefabUuid':read_json(Path(str(prefab)+'.meta'))['uuid'], 'fontUuid':entry['uuid']}


SCENE = r"""
async function verifyFontFallback(request, parse, uuidmap) {
  const probe = request.fontProbe;
  parse([probe.source], 'creator', request.exportOutput, uuidmap, false);
  const result = JSON.parse(fs.readFileSync(path.join(request.exportOutput, 'Prefab/FontFallback.prefab.json'), 'utf8'));
  const label = result.root.children.find(n => n.object.labelText === '字体回退测试');
  if (!label || label.object.fontType !== 'TTF' || !label.object.fontName.replace(/\\/g,'/').endsWith('Fonts/Base/fzht_GBK.TTF'))
    throw Error('Exporter lost fallback font: ' + JSON.stringify(label));
  if (label.object.fontSize !== 24 || label.object.outline.width !== 2 || label.object.shadow.offset.x !== 1)
    throw Error('Exporter changed source text styling');
  const prefab = await loadAsset(probe.prefabUuid);
  const root = cc.instantiate(prefab);
  cc.director.getScene().addChild(root);
  try {
    const text = root.getChildByName('FallbackText');
    const component = text.getComponent(cc.Label);
    if (!component.font || component.font._uuid !== probe.fontUuid || component.useSystemFont)
      throw Error('Creator did not bind the existing fallback font');
    const repaint = setInterval(() => cc.engine.repaintInEditMode(),16);
    try { await delay(500); } finally { clearInterval(repaint); }
    const geometry = component._assembler && component._assembler._renderData;
    if (text.width <= 0 || text.height <= 0 || !geometry || !geometry.vDatas[0] || !geometry.vDatas[0].length)
      throw Error('Fallback text did not produce render geometry');
    return {fontUuid:component.font._uuid,fontName:label.object.fontName,fontSize:component.fontSize,
            text:component.string,width:text.width,height:text.height,exported:true};
  } finally { root.active=false;root.destroy(); }
}
"""
