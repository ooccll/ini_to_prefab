import copy
import gzip
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from ini_to_prefab import report_io
from ini_to_prefab.report_io import ReportStore, read_report, write_report
from ini_to_prefab.toolkit import read_json, write_json


def layout():
    rect = {'x': 0, 'y': 0, 'w': 100.5, 'h': 0}
    return {'request': {'ini': 'J:/界面/角色.ini'}, 'probeHidden': True,
        'snapshots': [
            {'request': {}, 'coordinateSpace': {'origin': 'layout-world', 'root': '根'},
             'nodes': [{'name': '根', 'stableRect': rect,
                        'visibility': {'paintEligible': False, 'blockingAncestor': '根'}}], 'diagnostics': []},
            {'request': {'state': [{'section': '页', 'field': 'visible', 'value': '1'}]},
             'coordinateSpace': {'origin': 'layout-world', 'root': '根'},
             'nodes': [{'name': '页', 'text': '中文\n引号"及反斜线\\', 'stableRect': rect}],
             'diagnostics': [{'message': '保留全部证据'}]}],
        'nodes': {'根': {'status': 'final', 'rect': rect, 'parentRect': None, 'snapshot': 0}},
        'clipOwners': [], 'statusCounts': {'final': 1}, 'extra': [None, True, False, '']}


@pytest.mark.parametrize('kind,field', report_io.LAYOUT_FIELDS.items())
def test_report_roundtrip_preserves_every_field_and_input(kind, field, tmp_path):
    evidence = layout()
    data = {'kind': kind, field: evidence, 'warnings': [{'code': '待审查'}], 'ok': True}
    before = copy.deepcopy(data)
    path = tmp_path / '中文目录' / '报告.json'
    write_report(path, data)
    index = read_json(path)
    assert index[field]['format'] == report_io.FORMAT
    blob = path.parent / index[field]['path']
    assert blob.name == f'layout-{hashlib.sha256(blob.read_bytes()).hexdigest()}.json.gz'
    assert json.loads(gzip.decompress(blob.read_bytes())) == evidence
    assert read_report(path) == before
    assert data == before and data[field] is evidence


def test_three_reports_encode_layout_once_and_share_one_blob(tmp_path, monkeypatch):
    store = ReportStore()
    evidence = layout()
    calls = []
    original = report_io._write_layout
    def traced(path, value):
        calls.append(value)
        return original(path, value)
    monkeypatch.setattr(report_io, '_write_layout', traced)
    refs = []
    for (kind, field), name in zip(report_io.LAYOUT_FIELDS.items(), ('audit', 'plan', 'generation')):
        path = tmp_path / (name + '.json')
        write_report(path, {'kind': kind, field: evidence}, store=store)
        refs.append(read_json(path)[field])
        assert read_report(path)[field] == evidence
    assert calls == [evidence]
    assert refs[0] == refs[1] == refs[2]
    assert len(list(tmp_path.glob('layout-*.json.gz'))) == 1


def test_snapshot_encoder_never_serializes_the_whole_layout(tmp_path, monkeypatch):
    evidence = layout()
    snapshots = []
    original = json.dumps
    def traced(value, **kwargs):
        assert value is not evidence
        if any(value is snapshot for snapshot in evidence['snapshots']):
            snapshots.append(value)
        return original(value, **kwargs)
    monkeypatch.setattr(report_io.json, 'dumps', traced)
    write_report(tmp_path / 'audit.json', {'kind': 'ini-migration-audit', 'layout': evidence})
    assert snapshots == evidence['snapshots']


@pytest.mark.parametrize('kind,field', report_io.LAYOUT_FIELDS.items())
def test_legacy_inline_reports_are_read_without_side_effects(tmp_path, kind, field):
    path = tmp_path / 'old.json'
    data = {'kind': kind, field: layout()}
    write_json(path, data)
    before = path.read_bytes()
    assert read_report(path) == data
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]


def test_separate_stages_copy_blob_without_encoding_again_and_can_move(tmp_path, monkeypatch):
    source = tmp_path / '输入'
    path = source / 'audit.json'
    write_report(path, {'kind': 'ini-migration-audit', 'layout': layout()})
    store = ReportStore()
    evidence = read_report(path, store=store)['layout']
    def forbidden(*args):
        raise AssertionError('Loaded evidence must be copied, not serialized again')
    monkeypatch.setattr(report_io, '_write_layout', forbidden)
    target = tmp_path / '输出'
    write_report(target / 'plan.json', {'kind': 'ini-migration-plan', 'layoutContract': evidence}, store=store)
    assert next(source.glob('*.gz')).read_bytes() == next(target.glob('*.gz')).read_bytes()
    shutil.rmtree(source)
    moved = tmp_path / '已移动'
    target.rename(moved)
    assert read_report(moved / 'plan.json')['layoutContract'] == layout()


def test_archive_encoding_is_deterministic(tmp_path):
    for folder in ('one', 'two'):
        write_report(tmp_path / folder / 'audit.json', {'kind': 'ini-migration-audit', 'layout': layout()})
    first = next((tmp_path / 'one').glob('*.gz'))
    second = next((tmp_path / 'two').glob('*.gz'))
    assert first.name == second.name
    assert first.read_bytes() == second.read_bytes()


@pytest.mark.parametrize('failure,match', [
    ('missing', 'missing'), ('changed', 'SHA-256 mismatch'),
    ('format', 'Unsupported'), ('digest', 'Invalid.*SHA-256'), ('path', 'relative'),
    ('gzip', 'Invalid compressed'), ('json', 'Invalid compressed'), ('object', 'Invalid layout')])
def test_bad_layout_reference_is_rejected(tmp_path, failure, match):
    path = tmp_path / 'plan.json'
    write_report(path, {'kind': 'ini-migration-plan', 'layoutContract': layout()})
    index = read_json(path)
    ref = index['layoutContract']
    blob = tmp_path / ref['path']
    if failure == 'missing':
        blob.unlink()
    elif failure == 'changed':
        blob.write_bytes(b'changed')
    elif failure == 'format':
        ref['format'] = 'gzip-json-v2'
    elif failure == 'digest':
        ref['sha256'] = 'not-a-hash'
    elif failure == 'path':
        ref['path'] = '../' + ref['path']
    else:
        payload = b'not gzip' if failure == 'gzip' else gzip.compress(b'{' if failure == 'json' else b'[]')
        ref['sha256'] = hashlib.sha256(payload).hexdigest()
        ref['path'] = f'layout-{ref["sha256"]}.json.gz'
        (tmp_path / ref['path']).write_bytes(payload)
    write_json(path, index)
    with pytest.raises(ValueError, match=match):
        read_report(path)


def test_cached_blob_change_is_detected_before_replacing_index(tmp_path):
    store = ReportStore()
    evidence = layout()
    path = tmp_path / 'audit.json'
    write_report(path, {'kind': 'ini-migration-audit', 'layout': evidence}, store=store)
    before = path.read_bytes()
    next(tmp_path.glob('*.gz')).write_bytes(b'changed')
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        write_report(path, {'kind': 'ini-migration-audit', 'layout': evidence, 'changed': True}, store=store)
    assert path.read_bytes() == before


@pytest.mark.parametrize('failure', ['layout', 'index', 'replace'])
def test_failed_save_keeps_original_report_and_cleans_temporary_files(tmp_path, monkeypatch, failure):
    path = tmp_path / 'audit.json'
    original = {'kind': 'ini-migration-audit', 'layout': layout(), 'old': True}
    write_json(path, original)
    data = {'kind': 'ini-migration-audit', 'layout': layout()}
    if failure == 'layout':
        data['layout']['snapshots'][1]['bad'] = float('nan')
    elif failure == 'index':
        data['bad'] = float('nan')
    else:
        replace = report_io.os.replace
        def broken(src, dst):
            if Path(dst) == path:
                raise OSError('injected index failure')
            replace(src, dst)
        monkeypatch.setattr(report_io.os, 'replace', broken)
    with pytest.raises((ValueError, OSError)):
        write_report(path, data)
    assert read_report(path) == original
    assert not list(tmp_path.glob('*.tmp'))


def test_no_layout_and_unrelated_json_keep_their_structure(tmp_path):
    for data in ({'kind': 'ini-migration-result', 'layoutContract': None, 'ok': False},
                 {'uuid': 'asset', 'layout': {'format': 'custom', 'path': 'unrelated'}}):
        path = tmp_path / 'plain.json'
        write_report(path, data)
        assert read_json(path) == data == read_report(path)
    assert not list(tmp_path.glob('*.gz'))
