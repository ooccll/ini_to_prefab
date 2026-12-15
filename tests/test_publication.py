import copy
import os
import plistlib
import subprocess
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from ini_to_prefab.publication import Publication
from ini_to_prefab.resource_identity import preserve_atlas, reusable, cache_file
from ini_to_prefab.settings import DEFAULTS, load_settings, save_settings
from ini_to_prefab.toolkit import read_json, write_json, sha256
from ini_to_prefab.workspace import safe_remove_task, ascii_path
from ini_to_prefab.atlas import SUFFIXES, asset_file
from ini_to_prefab.pipeline import atlas_asset_subdir_for_output


def test_settings_defaults_roundtrip_and_corrupt_recovery(tmp_path):
    path = tmp_path/'配置.json'
    assert load_settings(path) == (DEFAULTS, None)
    changed = dict(DEFAULTS, ini='J:/界面/CharacterPanel.ini', preserve_hierarchy=True,
                   prefab_root='G:/project/assets/Prefab/dx', atlas_output_root='G:/client/mui/UIAtlas2/dx')
    save_settings(path, changed)
    assert load_settings(path) == (changed, None)
    path.write_text('{bad', encoding='utf-8')
    result, warning = load_settings(path)
    assert result == DEFAULTS and warning
    save_settings(path, changed)
    assert load_settings(path)[0] == changed


def transaction(tmp_path):
    work=tmp_path/'task'; work.mkdir()
    dest=tmp_path/'final'; dest.mkdir()
    return Publication(work, tmp_path/'journals', [dest]), dest


def test_publication_only_replaces_changed_files(tmp_path):
    pub, dest = transaction(tmp_path)
    source=tmp_path/'input'; source.write_bytes(b'new')
    same=dest/'same'; same.write_bytes(b'new')
    old=dest/'old'; old.write_bytes(b'old')
    unrelated=dest/'unrelated'; unrelated.write_bytes(b'keep')
    mtime=same.stat().st_mtime_ns
    for target in (same, old, dest/'new'): pub.add(source, target)
    result=pub.commit(lambda: None)
    assert sum(r['changed'] for r in result)==2
    assert same.stat().st_mtime_ns==mtime
    assert old.read_bytes()==b'new' and unrelated.read_bytes()==b'keep'


def test_publication_retries_temporarily_locked_journal(tmp_path, monkeypatch):
    from ini_to_prefab import publication

    pub, _ = transaction(tmp_path)
    pub._record('publishing', [])
    replace = os.replace
    locked = {pub.journal, pub.index}

    def temporarily_locked(source, target):
        if target in locked:
            locked.remove(target)
            assert read_json(target)['status'] == 'publishing'
            error = PermissionError('journal open on shared drive')
            error.winerror = 5
            raise error
        replace(source, target)

    monkeypatch.setattr(publication.os, 'replace', temporarily_locked)
    pub._record('committed', [])
    assert not locked
    assert all(read_json(p)['status'] == 'committed' for p in (pub.journal, pub.index))


def test_publication_detects_changes_before_writing(tmp_path):
    pub, dest=transaction(tmp_path)
    source=tmp_path/'input'; source.write_bytes(b'new')
    target=dest/'file'; target.write_bytes(b'old')
    pub.add(source, target)
    target.write_bytes(b'edited elsewhere')
    with pytest.raises(RuntimeError, match='changed'): pub.commit(lambda: None)
    assert target.read_bytes()==b'edited elsewhere'


@pytest.mark.parametrize('failure', ['write', 'validation'])
def test_failed_publication_rolls_back_existing_and_new_files(tmp_path, monkeypatch, failure):
    pub, dest=transaction(tmp_path)
    source=tmp_path/'input'; source.write_bytes(b'new')
    target=dest/'existing'; target.write_bytes(b'old')
    for p in (target, dest/'new', dest/'last'): pub.add(source,p)
    original=pub._replace
    def replace(src,dst):
        if failure=='write' and dst.name=='last': raise OSError('injected write failure')
        original(src,dst)
    monkeypatch.setattr(pub,'_replace',replace)
    def validate(): raise RuntimeError('injected validation failure')
    with pytest.raises((RuntimeError,OSError)):
        pub.commit(validate)
    assert target.read_bytes()==b'old'
    assert not (dest/'new').exists() and not (dest/'last').exists()
    assert read_json(pub.journal)['status']=='rolled_back'
    assert not list(dest.glob('*.ini-publish-*'))


def test_interrupted_publication_blocks_overlapping_destinations(tmp_path):
    pub,dest=transaction(tmp_path)
    pub._record('publishing',[])
    next_work=tmp_path/'next'; next_work.mkdir()
    with pytest.raises(RuntimeError,match='Interrupted'):
        Publication(next_work,tmp_path/'journals',[dest/'sub'])
    Publication(next_work,tmp_path/'journals',[tmp_path/'unrelated'])


def test_cleanup_never_deletes_root_or_external_links(tmp_path):
    root=tmp_path/'temp'; root.mkdir()
    task=root/'run'; task.mkdir()
    external=tmp_path/'external'; external.mkdir()
    sentinel=external/'keep'; sentinel.write_bytes(b'keep')
    with pytest.raises(ValueError): safe_remove_task(root,root)
    with pytest.raises(ValueError): safe_remove_task(external,root)
    if os.name=='nt':
        import subprocess
        subprocess.run(['cmd','/c','mklink','/J',str(task/'link'),str(external)],check=True,capture_output=True)
    else:
        (task/'link').symlink_to(external,target_is_directory=True)
    try:
        with pytest.raises(ValueError,match='link'): safe_remove_task(task,root)
        assert sentinel.read_bytes()==b'keep'
    finally:
        if os.name=='nt': (task/'link').rmdir()
        else: (task/'link').unlink()
    safe_remove_task(task,root)
    assert not task.exists()


@pytest.mark.parametrize('name,force', [('中文目录', False), ('ascii-directory', True)])
def test_ascii_mapping_points_to_owned_data_and_is_removed(tmp_path, name, force):
    root=tmp_path/name; root.mkdir()
    (root/'probe.txt').write_bytes(b'probe')
    if os.name!='nt': pytest.skip('Windows mapping')
    with ascii_path(root, force=force) as mapped:
        assert str(mapped).isascii()
        assert len(str(mapped)) == 3
        assert (mapped/'probe.txt').read_bytes()==b'probe'
        drive=mapped
    assert not drive.exists()
    assert (root/'probe.txt').read_bytes()==b'probe'


def sample_frame(uid, width=12):
    return {'uuid':uid,'rawWidth':width,'rawHeight':12,'width':width,'height':12,
            'borderLeft':0,'borderRight':0,'borderTop':0,'borderBottom':0}


def test_repacking_uses_official_names_preserves_uuids_and_removes_old_slices(tmp_path):
    base=tmp_path/'Atlas'
    old={'uuid':'old-atlas','subMetas':{
        'old_0000.tga':sample_frame('old-frame'),
        'old_0000__slice10.tga':sample_frame('old-slice'),
        'old_0001.tga':sample_frame('old-other')}}
    write_json(asset_file(base,'.png.meta'),{'uuid':'old-texture','filterMode':'custom'})
    write_json(asset_file(base,'.plist.meta'),old)
    asset_file(base,'.plist').write_bytes(plistlib.dumps({'frames':{n:{} for n in old['subMetas']}}))
    fresh={'uuid':'new-atlas','subMetas':{'new_0000.tga':sample_frame('new-frame',18),
        'new_0001.tga':sample_frame('new-other'), 'new_0002.tga':sample_frame('new-added')}}
    packed={'frames':{n:{'frame':'updated'} for n in fresh['subMetas']}}
    result,texture,meta=preserve_atlas(base,packed,{'uuid':'new-texture','width':48,'height':12},fresh)
    assert texture['uuid']=='old-texture' and texture['filterMode']=='custom'
    assert meta['uuid']=='old-atlas'
    assert meta['subMetas']['new_0000.tga']['uuid']=='old-frame'
    assert set(meta['subMetas']) == set(fresh['subMetas'])
    assert not any('__slice' in name for name in result['frames'])
    assert meta['subMetas']['new_0001.tga']['uuid']=='old-other'
    assert 'new_0002.tga' in result['frames']
    del fresh['subMetas']['new_0001.tga']
    with pytest.raises(ValueError,match='remove an existing'): preserve_atlas(base,packed,texture,fresh)


def test_fingerprint_rejects_changed_source_tools_or_target(tmp_path):
    base=tmp_path/'Atlas'
    for suffix in SUFFIXES: asset_file(base,suffix).write_bytes(b'original')
    cache=cache_file(tmp_path/'state',base)
    fingerprint={'source':'hash1','tools':'hash2'}
    write_json(cache,{'fingerprint':fingerprint,'files':{s:sha256(asset_file(base,s)) for s in SUFFIXES}})
    assert reusable(base,cache,fingerprint)
    assert not reusable(base,cache,dict(fingerprint,source='changed'))
    assert not reusable(base,cache,dict(fingerprint,tools='changed'))
    asset_file(base,'.png').write_bytes(b'manual edit')
    assert not reusable(base,cache,fingerprint)


def fake_package(ini, *, out_root, components=(), **kwargs):
    from ini_to_prefab.core import ConversionResult
    from ini_to_prefab.toolkit import call_json
    from ini_to_prefab.report_io import ReportStore, write_report
    prefab=out_root/'project/assets/Prefab/Screen.prefab'
    prefab.parent.mkdir(parents=True)
    atlas_subdir = Path(kwargs.get('atlas_asset_subdir', 'UIAtlas2/dx'))
    marker = out_root/'project/assets'/atlas_subdir/'pipeline-marker.bin'
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_bytes(b'atlas-output')
    plan={'kind':'prefab-create-plan','root':'root','assetUuid':'2f8f31f8-e26f-4af2-946e-dea0c77b9a04',
          'nodes':[{'key':'root','name':'Screen','parent':None,'fileId':'L48x+OJvSvKUbt6gx3uaBA','attrs':{}}],'components':components}
    call_json('prefab_tool','create',prefab,'--plan','-','--force',request=plan)
    write_json(out_root/'visual-assets.json',{'unknowns':[]})
    write_json(out_root/'simplification-review.json',{'candidates':[{'section':'Handle','status':'retained','reason':'lua_indirect_bindings_not_proven_safe'}]})
    write_json(out_root/'decisions.json',{})
    write_json(out_root/'runtime-contract.json',{'required':True,'status':'needs_implementation'})
    evidence = {'snapshots': [{'nodes': []}], 'nodes': {}}
    store = ReportStore()
    for kind, field, name in [('ini-migration-audit', 'layout', 'audit'),
                              ('ini-migration-plan', 'layoutContract', 'plan'),
                              ('ini-migration-result', 'layoutContract', 'generation')]:
        write_report(out_root/(name+'.json'), {'kind': kind, field: evidence}, store=store)
    assert len(list(out_root.glob('layout-*.json.gz'))) == 1
    return ConversionResult(True,prefab,out_root/'result.json',{'ok':True,'stages':{},'warnings':[]})


def test_atlas_output_maps_to_any_uiatlas2_descendant_and_rejects_other_paths(tmp_path):
    assets = tmp_path/'project/assets'
    assert atlas_asset_subdir_for_output(assets, assets/'UIAtlas2/common') == Path('UIAtlas2/common')
    assert atlas_asset_subdir_for_output(assets, assets/'UIAtlas2/legacy/v1') == Path('UIAtlas2/legacy/v1')
    with pytest.raises(ValueError, match='subdirectory'):
        atlas_asset_subdir_for_output(assets, assets/'UIAtlas2')
    with pytest.raises(ValueError, match='inside'):
        atlas_asset_subdir_for_output(assets, assets/'Other')


def test_hd_physical_atlas_root_and_descendants_do_not_require_a_creator_link(tmp_path):
    assets = tmp_path / 'Tools/CocosCreator/project_hd/assets'
    physical = tmp_path / 'JX3Native/ui/UIAtlas'
    assert atlas_asset_subdir_for_output(assets, physical) == Path('UIAtlas')
    assert atlas_asset_subdir_for_output(assets, physical / 'Login') == Path('UIAtlas/Login')
    with pytest.raises(ValueError, match='inside'):
        atlas_asset_subdir_for_output(assets, physical.parent / 'Other')


def test_atlas_output_accepts_external_target_through_uiatlas2_junction(tmp_path):
    if os.name != 'nt':
        pytest.skip('junction behavior is Windows-specific')
    assets = tmp_path/'project/assets'; assets.mkdir(parents=True)
    external = tmp_path/'client/mui/UIAtlas2'; external.mkdir(parents=True)
    link = assets/'UIAtlas2'
    subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(external)], check=True, capture_output=True)
    try:
        assert atlas_asset_subdir_for_output(assets, external/'common') == Path('UIAtlas2/common')
    finally:
        link.rmdir()


@pytest.mark.parametrize('atlas_path', ['project/assets/UIAtlas2/common', 'JX3Native/ui/UIAtlas'])
def test_final_pipeline_publishes_to_selected_atlas_directory(tmp_path, monkeypatch, atlas_path):
    import ini_to_prefab.pipeline as pipeline
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path/'tool')
    monkeypatch.setattr(pipeline, '_convert_package', fake_package)
    ini = tmp_path/'Screen.ini'; ini.write_bytes(b'[Screen]')
    assets = tmp_path/'project/assets'
    atlas = tmp_path / atlas_path
    result = pipeline.automatic_convert(ini, prefab_root=assets/'Prefab/dx', atlas_output_root=atlas)
    assert result.ok, result.report
    assert (atlas/'pipeline-marker.bin').read_bytes() == b'atlas-output'
    assert result.report['atlasOutput'] == str(atlas.absolute())


def test_final_pipeline_cleans_scratch_and_keeps_only_final_paths(tmp_path, monkeypatch):
    from ini_to_prefab import asset_identity
    import ini_to_prefab.pipeline as pipeline
    monkeypatch.setattr(pipeline,'PROJECT_ROOT',tmp_path/'tool')
    monkeypatch.setattr(pipeline,'_convert_package',fake_package)
    ini=tmp_path/'Screen.ini'; ini.write_bytes(b'[Screen]')
    assets=tmp_path/'project/assets'
    result=pipeline.automatic_convert(ini,prefab_root=assets/'Prefab/dx',atlas_output_root=assets/'UIAtlas2/dx')
    assert result.ok, result.report
    assert result.prefab_path==assets/'Prefab/dx/Screen.prefab'
    assert result.prefab_path.is_file()
    assert not list((tmp_path/'tool/temp').iterdir())
    assert result.report['cleanup']=='success'
    assert 'workDirectory' not in result.report
    assert read_json(result.report_path.parent/'simplification-review.json')['candidates'][0]['reason']
    assert not list((assets/'Prefab/dx').glob('*.json'))
    assert not list((assets/'Prefab/dx').glob('*/project'))
    assert not list(assets.rglob('layout-*.json.gz'))
    before={p:(sha256(p),p.stat().st_mtime_ns) for p in assets.rglob('*') if p.is_file()}

    def unexpected_walk(*args, **kwargs):
        pytest.fail('Publishing the same Prefab UUID should skip the project-wide META scan')

    monkeypatch.setattr(asset_identity, 'os', SimpleNamespace(walk=unexpected_walk))
    again=pipeline.automatic_convert(ini,prefab_root=assets/'Prefab/dx',atlas_output_root=assets/'UIAtlas2/dx')
    assert again.ok, again.report
    assert before=={p:(sha256(p),p.stat().st_mtime_ns) for p in assets.rglob('*') if p.is_file()}
    assert read_json(again.report_path.parent / 'resource-identities.json') == [
        {'uuid': '2f8f31f8-e26f-4af2-946e-dea0c77b9a04', 'meta': str(result.prefab_path.with_suffix('.prefab.meta')),
         'key': '$'},
    ]


def test_optional_prefab_meta_skips_uuid_conflict_and_preserves_existing_metadata(tmp_path, monkeypatch):
    from ini_to_prefab import pipeline
    from test_report_cli import client_fixture

    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    _, ini = client_fixture(tmp_path)
    assets = tmp_path / 'project/assets'
    outputs = {'prefab_root': assets / 'Prefab', 'atlas_output_root': assets / 'UIAtlas'}
    meta = assets / 'Prefab/Screen.prefab.meta'
    duplicate = assets / 'Prefab/Login/PanelScreen.prefab.meta'
    identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, 'legacy-ui/ui/config/default/screen.ini/prefab'))
    write_json(duplicate, {'uuid': identifier, 'importer': 'prefab'})

    conflict = pipeline.automatic_convert(ini, **outputs, generate_prefab_meta=True)
    assert not conflict.ok and 'Creator UUID conflict' in conflict.report['error']
    assert not conflict.prefab_path.exists() and not meta.exists()

    for _ in range(2):
        result = pipeline.automatic_convert(ini, **outputs, generate_prefab_meta=False)
        assert result.ok, result.report
        assert result.prefab_path.is_file() and not meta.exists()
        assert str(meta) not in {file['target'] for file in result.report['files']}

    duplicate.replace(tmp_path / duplicate.name)
    generated = pipeline.automatic_convert(ini, **outputs, generate_prefab_meta=True)
    assert generated.ok, generated.report
    assert read_json(meta)['uuid'] == identifier

    before = (meta.read_bytes(), meta.stat().st_mtime_ns)
    updated = pipeline.automatic_convert(ini, **outputs, generate_prefab_meta=False)
    assert updated.ok, updated.report
    assert (meta.read_bytes(), meta.stat().st_mtime_ns) == before


def test_publication_accepts_creator_metadata_created_during_prefab_import(tmp_path, monkeypatch):
    from ini_to_prefab import pipeline

    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    monkeypatch.setattr(pipeline, '_convert_package', fake_package)
    ini = tmp_path / 'client/ui/Config/Default/MessageBox/Screen.ini'
    ini.parent.mkdir(parents=True)
    ini.write_bytes(b'[Screen]')
    assets = tmp_path / 'project/assets'
    prefab = assets / 'Prefab/MessageBox/Screen.prefab'
    meta = prefab.with_suffix('.prefab.meta')
    imported = {'uuid': str(uuid.uuid4()), 'importer': 'prefab'}
    replace = Publication._replace

    def import_after_replacement(source, target):
        replace(source, target)
        if target == prefab:
            write_json(meta, imported)

    monkeypatch.setattr(Publication, '_replace', staticmethod(import_after_replacement))
    result = pipeline.automatic_convert(ini, prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas',
                                        generate_prefab_meta=False)
    assert result.ok, result.report
    assert read_json(meta) == imported


def test_mirror_prefab_migrates_report_owned_flat_file_and_rejects_conflicts(tmp_path, monkeypatch):
    from ini_to_prefab import pipeline
    from ini_to_prefab.prefab_output import PrefabPaths, repair_paths

    project = tmp_path / 'tool'
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', project)
    monkeypatch.setattr(pipeline, '_convert_package', fake_package)
    ini = tmp_path / 'client/UI/Config/Default/A/B/Screen.ini'
    ini.parent.mkdir(parents=True)
    ini.touch()
    root = tmp_path / 'project/assets/Prefab/Custom'
    options = dict(prefab_root=root, atlas_output_root=root.parent.parent / 'UIAtlas')
    with monkeypatch.context() as legacy:
        legacy.setattr(PrefabPaths, 'from_source', PrefabPaths.in_directory)
        first = pipeline.automatic_convert(ini, **options)
    assert first.ok, first.report.get('error')
    old = first.prefab_path
    old_uuid = read_json(old.with_suffix('.prefab.meta'))['uuid']
    paths = PrefabPaths.in_directory(ini, root)
    paths.state_path(project / 'state/publications').unlink()
    assert repair_paths(ini, root, project) == [old]

    new = root / 'A/B/Screen.prefab'
    new.parent.mkdir(parents=True)
    meta = new.with_suffix('.prefab.meta')
    write_json(meta, {'uuid': 'occupied'})
    blocked = pipeline.automatic_convert(ini, **options)
    assert not blocked.ok and str(new) in blocked.report['error']
    assert old.is_file() and read_json(meta)['uuid'] == 'occupied'
    meta.unlink()
    report = read_json(first.report_path)
    first.report_path.unlink()
    unknown = pipeline.automatic_convert(ini, **options)
    assert not unknown.ok and str(old) in unknown.report['error']
    assert old.is_file() and not new.exists()
    write_json(first.report_path, report)
    migrated = pipeline.automatic_convert(ini, **options)
    assert migrated.ok, migrated.report.get('error')
    assert migrated.prefab_path == new and read_json(meta)['uuid'] == old_uuid
    assert not old.exists() and not old.with_suffix('.prefab.meta').exists()


def test_overlapping_flat_and_widget_paths_respect_the_recorded_owner(tmp_path):
    from ini_to_prefab.prefab_output import PrefabPaths, prepare_prefab_publication, repair_paths

    client = tmp_path / 'client'
    default = client / 'ui/Config/Default'
    outer = default / 'Screen.ini'
    inner = default / 'Screen/Screen.ini'
    root = tmp_path / 'project/assets/Prefab'
    outer_paths = PrefabPaths.from_source(outer, root)
    inner_paths = PrefabPaths.from_source(inner, root)
    shared = inner_paths.flat
    assert outer_paths.grouped == shared
    shared.parent.mkdir(parents=True)
    shared.touch()
    project = tmp_path / 'tool'
    journal = project / 'state/publications'
    write_json(inner_paths.state_path(journal), {'source': str(inner), 'grouped': False, 'names': []})
    assert repair_paths(inner, root, project) == [shared]
    assert repair_paths(outer, root, project) == []
    publication = Publication(tmp_path / 'scratch', journal, [shared])
    with pytest.raises(ValueError, match='属于另一个源界面'):
        prepare_prefab_publication(publication, outer, client, outer_paths, outer_paths,
                                   {'templates': [{}]}, False, project / 'reports')
    assert shared.is_file()


def test_existing_mirrored_prefab_with_empty_legacy_location_updates_in_place(tmp_path, monkeypatch):
    from ini_to_prefab import pipeline
    from ini_to_prefab.prefab_output import PrefabPaths
    from test_report_cli import client_fixture

    project = tmp_path / 'tool'
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', project)
    _, source = client_fixture(tmp_path)
    ini = source.parent / 'MessageBox/Screen.ini'
    ini.parent.mkdir()
    source.rename(ini)
    root = tmp_path / 'project/assets/Prefab'
    options = dict(prefab_root=root, atlas_output_root=root.parent / 'UIAtlas')
    first = pipeline.automatic_convert(ini, **options)
    assert first.ok, first.report.get('error')
    legacy = PrefabPaths.in_directory(ini, root)
    old_state = legacy.state_path(project / 'state/publications')
    write_json(old_state, {'source': str(ini), 'grouped': False, 'names': []})
    # Two actual assets are ambiguous. Two records with one actual asset are not.
    legacy.flat.touch()
    conflict = pipeline.automatic_convert(ini, **options)
    assert not conflict.ok and str(legacy.flat) in conflict.report['error'] and old_state.is_file()
    legacy.flat.unlink()
    meta = first.prefab_path.with_suffix('.prefab.meta')
    identity = meta.read_bytes()
    again = pipeline.automatic_convert(ini, generate_prefab_meta=False, **options)
    assert again.ok, again.report.get('error')
    assert first.prefab_path == again.prefab_path == root / 'MessageBox/Screen.prefab'
    assert meta.read_bytes() == identity and not old_state.exists()


@pytest.mark.parametrize('publish', [False, True])
def test_conversion_logs_missing_image_once_and_keeps_diagnostic(tmp_path, monkeypatch, publish):
    from ini_to_prefab import pipeline, toolkit
    from test_report_cli import client_fixture

    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')

    def run_without_render(args, **kwargs):
        if Path(args[0]).stem in {'ini_render', 'prefab_render'}:
            assert args[1] != 'render', f'unexpected comparison render: {args[0]}'
        return subprocess.run(args, **kwargs)

    monkeypatch.setattr(toolkit, 'subprocess', SimpleNamespace(run=run_without_render))
    _, ini = client_fixture(tmp_path)
    with ini.open('ab') as stream:
        stream.write(b'[Pictures]\r\n._WndType=Handle\r\n._Parent=Screen\r\n'
                     b'[Missing]\r\n._WndType=Image\r\n._Parent=Pictures\r\n'
                     b'Width=30\r\nHeight=20\r\nImage=ui/Image/Missing.png\r\n')
    assets = tmp_path / 'project/assets'
    if publish:
        output = {'prefab_root': assets / 'Prefab', 'atlas_output_root': assets / 'UIAtlas'}
    else:
        output = {'out_root': tmp_path / 'package', 'imported_font_root': assets / 'Fonts'}
    log = []
    result = pipeline.automatic_convert(ini, progress=log.append, **output)

    assert result.ok, result.report
    assert result.prefab_path.is_file()
    assert result.report['stages']['resources'] == 'success'
    assert result.report['stages']['references'] == 'success'
    logged_warnings = [line for line in log if '图片引用已留空' in line]
    assert len(logged_warnings) == 1
    assert '节点 Missing' in logged_warnings[0]
    assert '源图片不存在' in logged_warnings[0]
    assert 'ui/Image/Missing.png' in logged_warnings[0]
    report = read_json(result.report_path)
    assert 'visualValidation' not in report['stages']
    assert 'visualSummary' not in report
    assert not (result.report_path.parent / 'render').exists()
    warnings = [warning for warning in report['warnings'] if warning['code'] == 'missing_image_reference']
    assert len(warnings) == 1
    assert warnings[0]['node'] == 'Missing' and warnings[0]['image'] == 'ui/Image/Missing.png'
    assert all(warning['code'] != 'missing_image_reference' for warning in report.get('resourceWarnings', []))


def test_unresolved_icon_log_identifies_icon_without_claiming_a_missing_file():
    from ini_to_prefab.pipeline import _missing_image_message

    message = _missing_image_message({'node': 'Icon', 'image': 'fromiconid',
                                      'reason': 'icon_unresolved', 'iconId': 6512})
    assert '节点 Icon 的图片引用已留空' in message
    assert '找不到该图标编号对应的图片' in message
    assert '图标编号 6512' in message


def test_final_pipeline_preserves_failed_scene(tmp_path,monkeypatch):
    import ini_to_prefab.pipeline as pipeline
    monkeypatch.setattr(pipeline,'PROJECT_ROOT',tmp_path/'tool')
    def fail(*args,**kwargs): raise RuntimeError('injected preparation failure')
    monkeypatch.setattr(pipeline,'_convert_package',fail)
    ini=tmp_path/'Screen.ini'; ini.write_bytes(b'[Screen]')
    assets=tmp_path/'project/assets'
    result=pipeline.automatic_convert(ini,prefab_root=assets/'Prefab/dx',atlas_output_root=assets/'UIAtlas2/dx')
    assert not result.ok and 'preparation failure' in result.report['error']
    assert Path(result.report['workDirectory']).is_dir()
    assert not result.prefab_path.exists()
    assert result.report_path.is_file()


def test_failed_pipeline_keeps_readable_shared_layout_evidence(tmp_path, monkeypatch):
    import ini_to_prefab.pipeline as pipeline
    from ini_to_prefab.report_io import read_report
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path/'tool')
    def failed(ini, **kwargs):
        result = fake_package(ini, **kwargs)
        result.ok = False
        result.report.update(ok=False, error='injected after reports')
        return result
    monkeypatch.setattr(pipeline, '_convert_package', failed)
    ini = tmp_path/'Screen.ini'; ini.write_bytes(b'[Screen]')
    assets = tmp_path/'project/assets'
    result = pipeline.automatic_convert(ini, prefab_root=assets/'Prefab/dx',
                                         atlas_output_root=assets/'UIAtlas2/dx')
    assert not result.ok and not result.prefab_path.exists()
    package = Path(result.report['workDirectory'])/'package'
    assert len(list(package.glob('layout-*.json.gz'))) == 1
    assert read_report(package/'audit.json')['layout'] == read_report(package/'plan.json')['layoutContract']
    assert read_report(package/'generation.json')['layoutContract']['snapshots'] == [{'nodes': []}]


def test_cleanup_failure_is_separate_from_successful_publication(tmp_path,monkeypatch):
    import ini_to_prefab.pipeline as pipeline
    import ini_to_prefab.workspace as workspace
    monkeypatch.setattr(pipeline,'PROJECT_ROOT',tmp_path/'tool')
    monkeypatch.setattr(pipeline,'_convert_package',fake_package)
    def fail(*args): raise OSError('file is in use')
    monkeypatch.setattr(workspace,'safe_remove_task',fail)
    ini=tmp_path/'Screen.ini'; ini.write_bytes(b'[Screen]')
    assets=tmp_path/'project/assets'
    result=pipeline.automatic_convert(ini,prefab_root=assets/'Prefab/dx',atlas_output_root=assets/'UIAtlas2/dx')
    assert result.ok and result.prefab_path.is_file()
    assert result.report['cleanup']=='failed'
    assert Path(result.report['workDirectory']).is_dir()


def test_output_modes_cannot_be_mixed(tmp_path):
    from ini_to_prefab.pipeline import automatic_convert
    with pytest.raises(ValueError,match='cannot be combined'):
        automatic_convert(tmp_path/'x.ini',out_root=tmp_path/'package',prefab_root=tmp_path/'Prefab')
    assert not (tmp_path/'package').exists()


def test_metadata_precedes_payloads_and_prefab_is_published_last(tmp_path, monkeypatch):
    pub,dest=transaction(tmp_path)
    source=tmp_path/'source'; source.write_bytes(b'payload')
    for name in ['Panel.prefab','Atlas.png','Atlas.plist','Panel.prefab.meta','Atlas.png.meta','Atlas.plist.meta']:
        pub.add(source,dest/name)
    order=[]
    original=pub._replace
    def replace(src,target):
        if target.suffix!='.meta':
            assert Path(str(target)+'.meta').is_file()
        if target.suffix=='.prefab':
            assert (dest/'Atlas.png').is_file() and (dest/'Atlas.plist').is_file()
        order.append(target.name)
        original(src,target)
    monkeypatch.setattr(pub,'_replace',replace)
    pub.commit(lambda:None)
    assert all(n.endswith('.meta') for n in order[:3])
    assert order[-1]=='Panel.prefab'


def test_atomic_sidecar_is_hidden_from_creator_asset_importer(tmp_path,monkeypatch):
    import ini_to_prefab.publication as publication
    source=tmp_path/'source'; source.write_bytes(b'payload')
    target=tmp_path/'Atlas.png'
    original=publication.os.replace
    def replace(src,dst):
        assert Path(src).name.startswith('.')
        return original(src,dst)
    monkeypatch.setattr(publication.os,'replace',replace)
    Publication._replace(source,target)
    assert target.read_bytes()==b'payload'
    assert not list(tmp_path.glob('.*ini-publish-*'))


def test_creator_duplicate_uuid_in_old_result_package_blocks_publication(tmp_path):
    from ini_to_prefab.asset_identity import verify_project_identities
    assets=tmp_path/'assets'
    original=assets/'Prefab/dx/old_result/project/assets/UIAtlas2/Icon.png.meta'
    write_json(original,{'uuid':'duplicate'})
    candidate=tmp_path/'candidate.png.meta';write_json(candidate,{'uuid':'duplicate'})
    target=assets/'UIAtlas2/dx/Icon.png.meta'
    with pytest.raises(ValueError,match='Creator UUID conflict'):
        verify_project_identities({target:candidate},assets)


def test_unchanged_uuid_locations_skip_the_project_scan_and_keep_identity_records(tmp_path, monkeypatch):
    from ini_to_prefab import asset_identity

    assets = tmp_path / 'assets'
    atlas = assets / 'UIAtlas/Panel.plist.meta'
    write_json(atlas, {'uuid': 'atlas-id', 'subMetas': {'Panel_0.png': {'uuid': 'frame-id'}}})
    write_json(atlas.with_name('Panel.json'), [{'name': 'Panel_0.png', 'frame': 12}])
    reused = tmp_path / 'reused.plist.meta'
    reused.write_bytes(atlas.read_bytes())
    texture = assets / 'Texture/Panel.png.meta'
    write_json(texture, {'uuid': 'texture-id', 'width': 18})
    staged = tmp_path / 'staged.png.meta'
    write_json(staged, {'uuid': 'texture-id', 'width': 36})

    def unexpected_walk(*args, **kwargs):
        pytest.fail('Unchanged UUID definitions should not trigger a project-wide META scan')

    monkeypatch.setattr(asset_identity, 'os', SimpleNamespace(walk=unexpected_walk))
    records = asset_identity.verify_project_identities({atlas: reused, texture: staged}, assets, changed_only=True)
    assert records == [
        {'uuid': 'atlas-id', 'meta': str(atlas), 'key': '$'},
        {'uuid': 'frame-id', 'meta': str(atlas), 'key': '/subMetas/Panel_0.png', 'frame': 12},
        {'uuid': 'texture-id', 'meta': str(texture), 'key': '$'},
    ]
    asset_identity.verify_published_identities(records)


@pytest.mark.parametrize('prior', ['missing', 'changed-key', 'malformed'])
def test_new_uuid_locations_block_collisions_while_reused_duplicates_are_ignored(tmp_path, prior):
    from ini_to_prefab.asset_identity import verify_project_identities

    assets = tmp_path / 'assets'
    reused = assets / 'UIAtlas/Existing.png.meta'
    write_json(reused, {'uuid': 'unchanged-id'})
    write_json(assets / 'OldCopies/Existing.png.meta', {'uuid': 'unchanged-id'})
    target = assets / 'UIAtlas/Panel.plist.meta'
    if prior == 'changed-key':
        write_json(target, {'uuid': 'atlas-id', 'subMetas': {'Panel_0.png': {'uuid': 'candidate-frame-id'}}})
    elif prior == 'malformed':
        target.write_bytes(b'{invalid previous metadata')
    candidate = tmp_path / 'stage.plist.meta'
    write_json(candidate, {'uuid': 'atlas-id', 'subMetas': {'Panel_1.png': {'uuid': 'candidate-frame-id'}}})
    files = {reused: reused, target: candidate}

    assert len(verify_project_identities(files, assets, changed_only=True)) == 3
    write_json(assets / 'OldCopies/Other.plist.meta',
               {'uuid': 'other-atlas-id', 'subMetas': {'other.png': {'uuid': 'candidate-frame-id'}}})
    with pytest.raises(ValueError, match='Creator UUID conflict: candidate-frame-id'):
        verify_project_identities(files, assets, changed_only=True)


def test_published_identity_changes_are_detected(tmp_path):
    from ini_to_prefab.asset_identity import verify_project_identities, verify_published_identities
    assets=tmp_path/'assets';target=assets/'Atlas.plist.meta'
    write_json(target,{'uuid':'atlas','subMetas':{'frame':{'uuid':'frame'}}})
    records=verify_project_identities({target:target},assets)
    verify_published_identities(records)
    write_json(target,{'uuid':'atlas','subMetas':{'frame':{'uuid':'new-frame'}}})
    with pytest.raises(ValueError,match='identity changed'):
        verify_published_identities(records)


def test_publish_resolves_installed_frames_fonts_and_embedded_textures_without_scan(tmp_path, monkeypatch):
    from ini_to_prefab import asset_identity, pipeline
    from ini_to_prefab.core import SPRITE_MATERIAL_UUID
    from ini_to_prefab.toolkit import call_json

    assets = tmp_path / 'project/assets'
    atlas = assets / 'UIAtlas/Panel.plist.meta'
    font = assets / 'Fonts/Existing.ttf.meta'
    texture = assets / 'Texture/Panel.png.meta'
    write_json(atlas, {'uuid': 'atlas', 'subMetas': {'Panel.png': {'uuid': 'frame'}}})
    write_json(font, {'uuid': 'font'})
    write_json(texture, {'uuid': 'texture'})
    ini = tmp_path / 'Screen.ini'
    ini.touch()

    def package(ini, *, out_root, **kwargs):
        components = [
            {'key': 'sprite', 'node': 'root', 'type': 'cc.Sprite', 'attrs': {
                '_materials': [{'__uuid__': SPRITE_MATERIAL_UUID}], '_atlas': {'__uuid__': 'atlas'},
                '_spriteFrame': {'__uuid__': 'frame'}}},
            {'key': 'button', 'node': 'root', 'type': 'cc.Button', 'attrs': {
                '_N$normalSprite': {'__uuid__': 'frame'},
                '_N$disabledSprite': {'__type__': 'cc.SpriteFrame', 'content': {'texture': 'texture'}}}},
            {'key': 'label', 'node': 'root', 'type': 'cc.Label', 'attrs': {'_N$file': {'__uuid__': 'font'}}},
        ]
        result = fake_package(ini, out_root=out_root, components=components, **kwargs)
        write_json(out_root / 'visual-assets.json', {'unknowns': [], 'inputs': [{'path': str(font)}],
                   'reusedFiles': {str(p): str(p) for p in (atlas, texture)}})
        return result

    def no_resolve(tool, *args, **kwargs):
        assert '--resolve' not in args
        return call_json(tool, *args, **kwargs)

    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    monkeypatch.setattr(pipeline, '_convert_package', package)
    monkeypatch.setattr(pipeline, 'call_json', no_resolve)
    monkeypatch.setattr(asset_identity, 'call_json', no_resolve)
    monkeypatch.setattr(asset_identity, 'os', SimpleNamespace(walk=lambda *a, **kw: pytest.fail('full scan')))
    result = pipeline.automatic_convert(ini, prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas',
                                        generate_prefab_meta=False)
    assert result.ok, result.report
    # Both Sprite and Label carry the built-in material. Preserve all occurrences
    # plus the literal texture reference that the CLI's uuid command omits.
    assert result.report['finalValidation']['references'] == 7
    assert result.report['finalValidation']['unresolved'] == []


def test_unknown_project_reference_falls_back_and_missing_uuid_rolls_back(tmp_path, monkeypatch):
    from ini_to_prefab import pipeline

    assets = tmp_path / 'project/assets'
    external = assets / 'Other/External.png.meta'
    write_json(external, {'uuid': 'external', 'subMetas': {'icon': {'uuid': 'from-project'}}})
    outside = tmp_path / 'other-project/External.png.meta'
    write_json(outside, {'uuid': 'missing'})
    ini = tmp_path / 'Screen.ini'
    ini.touch()

    def package(ini, *, out_root, **kwargs):
        sprite = {'key': 'sprite', 'node': 'root', 'type': 'cc.Sprite',
                  'attrs': {'_spriteFrame': {'__uuid__': identifier}}}
        result = fake_package(ini, out_root=out_root, components=[sprite], **kwargs)
        write_json(out_root / 'visual-assets.json', {'unknowns': [], 'inputs': [{'path': str(outside)}]})
        return result

    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    monkeypatch.setattr(pipeline, '_convert_package', package)
    options = dict(prefab_root=assets / 'Prefab', atlas_output_root=assets / 'UIAtlas', generate_prefab_meta=False)
    identifier = 'from-project'
    first = pipeline.automatic_convert(ini, **options)
    assert first.ok, first.report
    before = sha256(first.prefab_path)
    identifier = 'missing'
    write_json(external, {'uuid': 'external', 'settings': {'uuid': identifier}})
    failed = pipeline.automatic_convert(ini, **options)
    assert not failed.ok and failed.report['stages']['publication'] == 'failed'
    assert 'cannot resolve published resources' in failed.report['error'] and identifier in failed.report['error']
    assert read_json(Path(failed.report['workDirectory']) / 'publication.json')['status'] == 'rolled_back'
    assert sha256(first.prefab_path) == before


def test_published_animation_uses_shared_resolver_and_checks_literal_textures(tmp_path, monkeypatch):
    from ini_to_prefab import asset_identity
    from ini_to_prefab.animations import clip_dependencies

    assets = tmp_path / 'assets'
    clip = assets / 'Animation/Screen/Loop.anim'
    write_json(clip, {'frames': [{'__uuid__': 'frame'},
                                {'__type__': 'cc.SpriteFrame', 'content': {'texture': 'texture'}}]})
    atlas = assets / 'UIAtlas/Panel.plist.meta'
    texture = assets / 'Texture/Panel.png.meta'
    write_json(atlas, {'uuid': 'atlas', 'subMetas': {'Panel.png': {'uuid': 'frame'}}})
    write_json(texture, {'uuid': 'texture'})
    visits = []

    def scan(root):
        visits.append(root)
        yield atlas
        yield texture

    monkeypatch.setattr(asset_identity, '_project_metas', scan)
    resolver = asset_identity.PublishedAssets(assets, {}, [])
    prefab = assets / 'Prefab/Screen.prefab'
    refs = [{'asset': 'Animation/Screen/Loop.anim'}]
    checked = clip_dependencies(prefab, refs, resolver=resolver)
    assert checked == {'ok': True, 'clips': 1, 'references': 2, 'missing': []}
    write_json(clip, {'frame': {'__type__': 'cc.SpriteFrame', 'content': {'texture': 'missing'}}})
    failed = clip_dependencies(prefab, refs, resolver=resolver)
    assert not failed['ok'] and failed['missing'][0]['uuid'] == 'missing'
    assert failed['missing'][0]['clip'] == str(clip)
    assert visits == [assets]
