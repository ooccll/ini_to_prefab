"""Official frame indices, TXT dependencies, and identity migration regressions."""
from pathlib import Path
import uuid

import pytest

from ini_to_prefab import official_resources as official, resource_identity, toolkit, visual
from ini_to_prefab.asset_identity import verify_project_identities
from ini_to_prefab.atlas import SUFFIXES, asset_file, check_texture_links
from ini_to_prefab.core import AtlasResolver, ConversionOptions
from ini_to_prefab.frame_mapping import frame_mapping
from ini_to_prefab.publication import Publication
from ini_to_prefab.reference_repair import reference_mapping
from ini_to_prefab.toolkit import read_json, write_json, sha256
from test_official_resources import installed, make_uitex


def write_table(source, rows):
    source.with_suffix('.txt').write_text('Farme\tLeft\tTop\tWidth\tHigh\tFile\n' +
        ''.join(f'{index}\t0\t0\t4\t4\t{name}\n' for index, name in rows), encoding='gbk')


def test_explicit_indices_override_suffix_and_preserve_alias_like_official_name():
    entries = [{'name': 'Panel_anniu_99.png', 'frame': 1},
               {'name': 'Panel_5__slice11.png', 'frame': 9}]
    assert frame_mapping([e['name'] for e in entries], entries) == {
        'Panel_anniu_99.png': (1, None), 'Panel_5__slice11.png': (9, None)}
    assert frame_mapping(['legacy_0001.png', 'legacy_0001__slice11.png']) == {
        'legacy_0001.png': (1, None), 'legacy_0001__slice11.png': (1, 11)}


@pytest.mark.parametrize('rows', [
    [{'name': 'a_0.png', 'frame': 0}, {'name': 'a_1.png'}],
    [{'name': 'a_0.png', 'frame': 0}, {'name': 'a_1.png', 'frame': 0}],
    [{'name': 'a_0.png', 'frame': True}, {'name': 'a_1.png', 'frame': 1}],
    [{'name': 'a_0.png', 'frame': -1}, {'name': 'a_1.png', 'frame': 1}],
    [{'name': 'a_0.png', 'frame': '0'}, {'name': 'a_1.png', 'frame': 1}],
    [{'name': 'a_0.png', 'frame': None}, {'name': 'a_1.png', 'frame': 1}],
    [{'name': 'a_0.png', 'frame': 0}, {'name': 'a_0.png', 'frame': 1}],
    [{'name': 'a_0.png', 'frame': 0}],
])
def test_invalid_json_mapping_never_falls_back(rows):
    with pytest.raises(ValueError):
        frame_mapping(['a_0.png', 'a_1.png'], rows)


def test_new_outputs_require_explicit_indices():
    with pytest.raises(ValueError, match='missing frame'):
        frame_mapping(['a_0.png'], [{'name': 'a_0.png'}], require_explicit=True)


def test_real_txt_names_collisions_empty_files_and_missing_rows(installed, tmp_path):
    source = make_uitex(installed, sizes=((4, 4),) * 6)
    write_table(source, [(0, '(new)背景条.tga'), (1, '按钮_99.tga'), (2, '(new)背景条.tga'),
                         (3, ''), (5, '原始_5__slice11.tga')])
    converted = official.convert_atlas(source, installed, tmp_path / 'work')
    names = {e['frame']: e['name'] for e in converted['entries'] if e['name'] != 'animates'}
    assert names == {0: 'Panel_Frames_(new)beijingtiao.png', 1: 'Panel_Frames_anniu_99.png',
                     2: 'Panel_Frames_(new)beijingtiao_2.png', 3: 'Panel_Frames_3.png',
                     4: 'Panel_Frames_4.png', 5: 'Panel_Frames_yuanshi_5__slice11.png'}
    assert '冲突' in converted['log']
    assert {p.name for p in converted['cuts']} == set(names.values())


def test_txt_read_failure_uses_official_numeric_fallback(installed, tmp_path):
    source = make_uitex(installed)
    # The official isfile check treats a non-file TXT path as no table.
    source.with_suffix('.txt').mkdir()
    converted = official.convert_atlas(source, installed, tmp_path / 'work')
    assert {e['frame'] for e in converted['entries'] if e['name'] != 'animates'} == {0, 2}
    assert set(converted['packed']['frames']) == {'Panel_Frames_0.png', 'Panel_Frames_2.png'}


def test_txt_changes_rebuild_named_atlas_preserving_uuid_and_cache(installed, tmp_path, monkeypatch):
    source = make_uitex(installed)
    monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
    destination = tmp_path / 'project/assets/UIAtlas2/dx'
    state = tmp_path / 'state/atlases'
    audit = {'sections': {'Image': {'._WndType': 'Image', 'Image': 'ui/Image/Panel/Frames.UITex', 'Frame': '2', 'ImageType': '11'}}, 'visual': {'nodes': {}}}
    base = destination / 'Panel/Frames'
    def prepare(label, *, fail=False):
        work = tmp_path / label
        pub = Publication(work, tmp_path / 'journals', [destination])
        manifest = visual.prepare_visual_assets([audit], installed, destination, work / 'project/assets',
            work_root=work, atlas_destination=destination, state_root=state, publication=pub)
        assert not manifest['unknowns'], manifest['unknowns']
        record = next(iter(manifest['images'].values()))
        for suffix in SUFFIXES:
            pub.add(asset_file(Path(record['target']), suffix), asset_file(base, suffix))
        records = verify_project_identities(pub.files, tmp_path / 'project/assets')
        def validate():
            check_texture_links(base)
            if fail: raise RuntimeError('injected rollback')
        pub.commit(validate)
        return manifest, records
    first, _ = prepare('first')
    old_uid = read_json(asset_file(base, '.plist.meta'))['subMetas']['Panel_Frames_2.png']['uuid']
    assert prepare('repeat')[0]['cacheSummary']['packedReused'] == 1
    # Migrate a pre-update numeric JSON with no explicit frame fields.
    legacy_entries = read_json(asset_file(base, '.json'))
    for entry in legacy_entries: entry.pop('frame', None)
    write_json(asset_file(base, '.json'), legacy_entries)
    write_table(source, [(0, '背景.tga'), (2, '按钮_99.tga')])
    changed, records = prepare('txt-added')
    assert changed['cacheSummary']['rebuilt'] == 1
    meta = read_json(asset_file(base, '.plist.meta'))
    assert meta['subMetas']['Panel_Frames_anniu_99.png']['uuid'] == old_uid
    assert next(r for r in records if r['uuid'] == old_uid)['frame'] == 2
    options = ConversionOptions(source, tmp_path / 'Prefab', installed, destination)
    resolved = AtlasResolver(options, {'warnings': []}).resolve('ui/Image/Panel/Frames.UITex', 2, 11)
    assert resolved['uuid'] == old_uid and 'embeddedFrame' not in resolved
    assert meta['subMetas']['Panel_Frames_anniu_99.png']['borderLeft'] == 2
    assert prepare('named-repeat')[0]['cacheSummary']['packedReused'] == 1
    # Named metadata refresh and missing cuts must not parse numeric suffixes.
    write_json(asset_file(base, '.png.meta'), dict(read_json(asset_file(base, '.png.meta')), width=999))
    assert prepare('metadata-refresh')[0]['cacheSummary']['metadataRefreshed'] == 1
    cuts = Path(next(iter(changed['images'].values()))['sourceDirectory'])
    (cuts / 'Panel_Frames_anniu_99.png').unlink()
    assert prepare('cuts-restored')[0]['cacheSummary']['packedReused'] == 1
    assert (cuts / 'Panel_Frames_anniu_99.png').is_file()
    write_table(source, [(0, '背景.tga'), (2, '新按钮.tga')])
    before = {p: p.read_bytes() for p in destination.rglob('*') if p.is_file()}
    with pytest.raises(RuntimeError, match='injected'):
        prepare('rollback', fail=True)
    assert {p: p.read_bytes() for p in before} == before
    assert prepare('txt-edited')[0]['cacheSummary']['rebuilt'] == 1
    assert read_json(asset_file(base, '.plist.meta'))['subMetas']['Panel_Frames_xinanniu.png']['uuid'] == old_uid
    write_table(source, [(0, '背景.tga'), (2, '5__slice11.tga')])
    assert prepare('alias-like-official-name')[0]['cacheSummary']['rebuilt'] == 1
    assert read_json(asset_file(base, '.plist.meta'))['subMetas']['Panel_Frames_5__slice11.png']['uuid'] == old_uid
    source.with_suffix('.txt').unlink()
    assert prepare('txt-deleted')[0]['cacheSummary']['rebuilt'] == 1
    assert read_json(asset_file(base, '.plist.meta'))['subMetas']['Panel_Frames_2.png']['uuid'] == old_uid


@pytest.mark.parametrize('preexisting', [False, True])
def test_txt_race_during_converter_is_rejected(installed, tmp_path, monkeypatch, preexisting):
    source = make_uitex(installed)
    from ini_to_prefab.atlas import frame_catalog
    catalog = frame_catalog(source)
    if preexisting: write_table(source, [(0, '背景.tga')])
    original = official.subprocess.Popen
    class Process:
        def __init__(self, *a, **k): self.inner = original(*a, **k)
        def communicate(self, **kwargs):
            result = self.inner.communicate(**kwargs)
            write_table(source, [(0, 'changed.tga')])
            return result
        @property
        def returncode(self): return self.inner.returncode
    monkeypatch.setattr(official.subprocess, 'Popen', Process)
    with pytest.raises(RuntimeError, match='TXT changed'):
        official.convert_atlas(source, installed, tmp_path / 'work', catalog=catalog)


@pytest.mark.parametrize('recorded', [True, False])
def test_reference_repair_follows_frame_when_name_changes(tmp_path, recorded):
    meta = tmp_path / 'project/assets/Panel.plist.meta'
    meta.parent.mkdir(parents=True)
    meta.with_suffix('').write_text('payload')
    uid = str(uuid.uuid4())
    write_json(meta, {'uuid': str(uuid.uuid4()), 'subMetas': {'Panel_anniu_99.png': {'uuid': uid}}})
    write_json(meta.parent / 'Panel.json', [{'name': 'Panel_anniu_99.png', 'frame': 2}])
    old_name = 'Panel_beijing.png' if recorded else 'Panel_0002.png'
    record = {'uuid': 'old-uuid', 'meta': str(meta), 'key': '/subMetas/' + old_name}
    if recorded: record['frame'] = 2
    pub = Publication(tmp_path / 'work', tmp_path / 'journal', [meta.parent])
    mapped = reference_mapping([{'uuid': 'old-uuid'}], [record], pub)
    assert mapped['old-uuid']['uuid'] == uid
    assert mapped['old-uuid']['key'] == '/subMetas/Panel_anniu_99.png'
    assert set(mapped) == {'old-uuid'}
    assert (meta.parent / 'Panel.json').resolve() in pub.expected


def test_missing_pypinyin_has_actionable_error(installed, monkeypatch):
    original = official.importlib.metadata.version
    def version(name):
        if name == 'pypinyin': raise official.importlib.metadata.PackageNotFoundError(name)
        return original(name)
    monkeypatch.setattr(official.importlib.metadata, 'version', version)
    with pytest.raises(RuntimeError, match='pypinyin'):
        official.tool_fingerprint(installed, True)


def test_txt_changed_after_staging_blocks_publication(installed, tmp_path, monkeypatch):
    source = make_uitex(installed)
    monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
    dest = tmp_path / 'live/UIAtlas2/dx'
    work = tmp_path / 'work'
    pub = Publication(work, tmp_path / 'journal', [dest])
    audit = {'sections': {'Image': {'._WndType': 'Image', 'Image': 'ui/Image/Panel/Frames.UITex', 'Frame': '2'}}, 'visual': {'nodes': {}}}
    manifest = visual.prepare_visual_assets([audit], installed, dest, work / 'project/assets',
        work_root=work, atlas_destination=dest, state_root=tmp_path / 'state', publication=pub)
    assert not manifest['unknowns']
    write_table(source, [(0, 'added.tga')])
    with pytest.raises(RuntimeError, match='changed'):
        pub.commit(lambda: None)
    assert not (dest / 'Panel/Frames.png').exists()


def test_actual_official_txt_open_error_falls_back(installed, tmp_path, monkeypatch):
    import builtins
    import importlib.util
    from test_official_resources import OFFICIAL
    monkeypatch.syspath_prepend(str(OFFICIAL))
    spec = importlib.util.spec_from_file_location('uitex_read_failure_probe', OFFICIAL / 'UITexToAtlas.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = make_uitex(installed)
    write_table(source, [(0, '背景.tga')])
    original = builtins.open
    def unavailable(path, *args, **kwargs):
        if Path(path) == source.with_suffix('.txt'):
            raise PermissionError('injected unreadable TXT')
        return original(path, *args, **kwargs)
    monkeypatch.setattr(builtins, 'open', unavailable)
    assert module.load_frame_names(str(source)) is None


def test_named_reference_without_frame_evidence_is_rejected(tmp_path):
    meta = tmp_path / 'Panel.plist.meta'
    meta.with_suffix('').write_text('payload')
    write_json(meta, {'uuid': 'atlas', 'subMetas': {'Panel_new.png': {'uuid': 'new-frame'}}})
    write_json(tmp_path / 'Panel.json', [{'name': 'Panel_new.png', 'frame': 2}])
    pub = Publication(tmp_path / 'work', tmp_path / 'journal', [meta])
    with pytest.raises(ValueError, match='缺少可靠'):
        reference_mapping([{'uuid': 'old-frame'}], [{'uuid': 'old-frame', 'meta': str(meta), 'key': '/subMetas/Panel_old.png'}], pub)


def test_full_repair_after_txt_rename_and_creator_uuid_change(installed, tmp_path, monkeypatch):
    import plistlib
    import ini_to_prefab.reference_repair as repair
    from ini_to_prefab.core import prepare_atlases
    source = make_uitex(installed)
    assets = tmp_path / 'project/assets'
    options = ConversionOptions(source, assets / 'Prefab', installed, assets / 'UIAtlas2/dx', work_root=tmp_path / 'work').resolve()
    prepare_report = {'warnings': [], 'errors': [], 'resources': []}
    prepare_atlases(options, {'Image': {'Image': 'ui/Image/Panel/Frames.UITex'}}, prepare_report)
    assert not prepare_report['warnings']
    base = options.atlas_root / 'Panel/Frames'
    files = {asset_file(base, s): asset_file(base, s) for s in SUFFIXES}
    records = verify_project_identities(files, assets)
    old_name, new_name = 'Panel_Frames_2.png', 'Panel_Frames_anniu_99.png'
    metadata = read_json(asset_file(base, '.plist.meta'))
    old_uid = metadata['subMetas'][old_name]['uuid']
    prefab = options.prefab_root / 'Panel.prefab'
    prefab.parent.mkdir(parents=True)
    toolkit.call_json('prefab_tool', 'create', prefab, '--plan', '-', '--force', '--allow-unknown', request={
        'kind': 'prefab-create-plan', 'root': 'root', 'assetUuid': str(uuid.uuid4()),
        'nodes': [{'key': 'root', 'name': 'Panel', 'parent': None, 'attrs': {}}],
        'components': [{'key': 'sprite', 'type': 'cc.Sprite', 'node': 'root',
                        'attrs': {'_spriteFrame': {'__uuid__': old_uid}}}]})
    monkeypatch.setattr(repair, 'PROJECT_ROOT', tmp_path / 'tool')
    report = repair.PROJECT_ROOT / 'reports/old/result.json'
    write_json(report, {'kind': 'ini-final-conversion', 'ok': True, 'output': str(prefab)})
    write_json(report.parent / 'resource-identities.json', records)
    frame = metadata['subMetas'].pop(old_name); frame['uuid'] = str(uuid.uuid4())
    metadata['subMetas'][new_name] = frame
    write_json(asset_file(base, '.plist.meta'), metadata)
    entries = read_json(asset_file(base, '.json'))
    for entry in entries:
        if entry['name'] == old_name: entry['name'] = new_name
    write_json(asset_file(base, '.json'), entries)
    packed = plistlib.loads(asset_file(base, '.plist').read_bytes())
    packed['frames'][new_name] = packed['frames'].pop(old_name)
    asset_file(base, '.plist').write_bytes(plistlib.dumps(packed))
    result = repair.repair_references(prefab)
    assert result.ok, result.report
    assert result.report['changedReferences'] == 1
    assert result.report['mapping'][old_uid]['uuid'] == frame['uuid']
    assert not repair.missing_references(prefab)
