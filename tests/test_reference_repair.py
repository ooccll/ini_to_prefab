import uuid
from pathlib import Path

from PIL import Image
import pytest

from ini_to_prefab.asset_identity import definitions
from ini_to_prefab.toolkit import call_json, read_json, write_json, sha256
import ini_to_prefab.reference_repair as repair


def imported_fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(repair, 'PROJECT_ROOT', tmp_path / 'tool')
    assets = tmp_path / 'project/assets'
    texture = assets / 'UIAtlas2/dx/Test.png'
    texture.parent.mkdir(parents=True)
    Image.new('RGBA', (8, 8), (255, 0, 0, 255)).save(texture)
    old, new, texture_uuid = [str(uuid.uuid4()) for _ in range(3)]
    meta = Path(str(texture) + '.meta')
    original = {'uuid': texture_uuid, 'importer': 'texture', 'subMetas': {'frame': {'uuid': old, 'importer': 'sprite-frame'}}}
    write_json(meta, original)
    records = [{'uuid': uid, 'meta': str(meta), 'key': key} for uid, key in definitions(original)]
    prefab = assets / 'Prefab/dx/Test.prefab'
    prefab.parent.mkdir(parents=True)
    plan = {'kind': 'prefab-create-plan', 'root': 'root', 'assetUuid': str(uuid.uuid4()), 'nodes': [
        {'key': 'root', 'name': 'Test', 'parent': None, 'attrs': {}}],
        'components': [{'key': 'sprite', 'type': 'cc.Sprite', 'node': 'root',
                        'attrs': {'_spriteFrame': {'__uuid__': old}}},
                       {'key': 'button', 'type': 'cc.Button', 'node': 'root',
                        'attrs': {'_N$disabledSprite': {'__uuid__': old}}}]}
    call_json('prefab_tool', 'create', prefab, '--plan', '-', '--force', '--allow-unknown', request=plan)
    report = repair.PROJECT_ROOT / 'reports/conversion/result.json'
    write_json(report, {'kind': 'ini-final-conversion', 'ok': True, 'output': str(prefab)})
    write_json(report.parent / 'resource-identities.json', records)
    original['subMetas']['frame']['uuid'] = new
    write_json(meta, original)
    return prefab, meta, old, new, report


def test_repairs_uuid_drift_without_rewriting_assets_or_prefab_meta(tmp_path, monkeypatch):
    prefab, meta, old, new, conversion = imported_fixture(tmp_path, monkeypatch)
    before_meta = meta.read_bytes()
    prefab_meta = Path(str(prefab)+'.meta').read_bytes()
    assert len(repair.missing_references(prefab)) == 2
    result = repair.repair_references(prefab)
    assert result.ok, result.report
    assert result.report['changedReferences'] == 2
    assert result.report['missingAfter'] == 0
    assert repair.missing_references(prefab) == []
    assert meta.read_bytes() == before_meta
    assert Path(str(prefab)+'.meta').read_bytes() == prefab_meta
    assert result.report['mapping'][old]['uuid'] == new
    assert not list((repair.PROJECT_ROOT/'temp').iterdir())
    # A second check must not rewrite an already repaired prefab.
    before = (sha256(prefab), prefab.stat().st_mtime_ns)
    again = repair.repair_references(prefab)
    assert again.ok and again.report['changedReferences'] == 0
    assert before == (sha256(prefab), prefab.stat().st_mtime_ns)


def test_repairs_embedded_native_spriteframe_texture_uuid(tmp_path, monkeypatch):
    prefab, meta, _, _, conversion = imported_fixture(tmp_path, monkeypatch)
    data = read_json(meta)
    old_texture = data['uuid']
    objects = read_json(prefab)
    for obj in objects:
        for field in ('_spriteFrame', '_N$disabledSprite'):
            if field in obj:
                obj[field] = {'__type__': 'cc.SpriteFrame', 'content': {
                    'name': 'sliced', 'texture': old_texture, 'rect': [0, 0, 8, 8],
                    'originalSize': [8, 8], 'offset': [0, 0], 'capInsets': [2, 2, 2, 2]}}
    write_json(prefab, objects)
    data['uuid'] = str(uuid.uuid4())
    write_json(meta, data)
    missing = repair.missing_references(prefab)
    assert len(missing) == 2 and all(r.get('literal') for r in missing)
    original_meta = meta.read_bytes()
    result = repair.repair_references(prefab)
    assert result.ok, result.report
    assert result.report['changedReferences'] == 2
    assert not repair.missing_references(prefab)
    assert meta.read_bytes() == original_meta


@pytest.mark.parametrize('problem', ['missing_frame', 'missing_report', 'missing_payload', 'ambiguous_record'])
def test_uncertain_mapping_leaves_original_untouched(tmp_path, monkeypatch, problem):
    prefab, meta, old, new, conversion = imported_fixture(tmp_path, monkeypatch)
    if problem == 'missing_frame':
        m=read_json(meta);m['subMetas']={};write_json(meta,m)
    elif problem == 'missing_report':
        (conversion.parent/'resource-identities.json').unlink()
    elif problem == 'missing_payload':
        Path(str(meta)[:-5]).unlink()
    else:
        path=conversion.parent/'resource-identities.json'
        records=read_json(path)
        records.append({'uuid':old,'meta':str(meta),'key':'/subMetas/other'})
        write_json(path,records)
    before=prefab.read_bytes()
    result=repair.repair_references(prefab)
    assert not result.ok
    assert prefab.read_bytes()==before
    assert Path(result.report['workDirectory']).exists()


def test_wrong_conversion_report_is_rejected(tmp_path,monkeypatch):
    prefab,meta,old,new,conversion=imported_fixture(tmp_path,monkeypatch)
    write_json(conversion,{'kind':'ini-final-conversion','ok':True,'output':str(tmp_path/'Other.prefab')})
    before=prefab.read_bytes()
    result=repair.repair_references(prefab,report_path=conversion)
    assert not result.ok and prefab.read_bytes()==before


def test_repair_rolls_back_on_final_validation_failure(tmp_path,monkeypatch):
    prefab,meta,old,new,conversion=imported_fixture(tmp_path,monkeypatch)
    before=prefab.read_bytes()
    real=repair.call_json
    def fail(name,*args,**kwargs):
        if args[0]=='validate' and Path(args[1])==prefab:
            raise RuntimeError('injected final validation failure')
        return real(name,*args,**kwargs)
    monkeypatch.setattr(repair,'call_json',fail)
    result=repair.repair_references(prefab)
    assert not result.ok and prefab.read_bytes()==before
    assert 'injected' in result.report['error']
