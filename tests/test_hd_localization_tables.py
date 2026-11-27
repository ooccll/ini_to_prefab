import struct

from ini_to_prefab.hd_localization import localization_request, prepare_localization
from ini_to_prefab.publication import Publication
from ini_to_prefab.target_creator import HdCreator


PREFIX = 'Scheme/Case/'
HEADER = b'ID\tLength\tString\r\n'


def source_target(tmp_path, publication=None):
    product = tmp_path / 'JX3Client'
    project = product / 'Tools/CocosCreator/project_hd'
    client = tmp_path / 'client'
    manifest = {'inputs': [], 'hdCapabilities': {'localization': True}}
    hd = HdCreator(project, manifest, publication)
    for ui in [client / 'ui', hd.resources]:
        (ui / PREFIX).mkdir(parents=True)
    return hd, manifest, client


def text(key, table_type='0'):
    return {'._WndType': 'Text', '._Parent': 'Root', '$Text': key, 'TableType': table_type}


def test_same_key_in_multiple_private_tables_and_global_table(tmp_path):
    hd, manifest, client = source_target(tmp_path)
    for ui in [client / 'ui', hd.resources]:
        for name, value in [('string.txt', '全局'), ('string_First.txt', '甲'), ('string_Second.txt', '乙')]:
            rows = f'X\t0\t{value}\r\nX\t0\tshadowed\r\n'.encode('gb18030')
            (ui / PREFIX / name).write_bytes(HEADER + rows)
    result = []
    for name in ['First', 'Second']:
        result.append({'DuplicateNodeName': text('X', '1'), 'GlobalTitle': text('X'),
                       'Root': {'._WndType': 'WndFrame', '._Parent': 'Topmost',
                                'StringTable': 'ui\\scheme\\case\\string_' + name + '.txt'}})
    prepare_localization(hd, manifest, client, result)
    tables = manifest['localization']['tables']
    assert [tables[PREFIX + f]['entries']['X']['value'] for f in
            ['string.txt', 'string_First.txt', 'string_Second.txt']] == ['全局', '甲', '乙']
    assert len([item for item in manifest['inputs'] if not item.get('absent')]) == 6


def test_filename_policy_and_literal_text(tmp_path):
    _, _, client = source_target(tmp_path)
    assert localization_request({}, {**text('raw'), 'OrgText': '1'}, client) is None
    assert localization_request({}, {'._WndType': 'WndEdit', '$Text': 'X'}, client) is None
    assert 'reason' in localization_request({}, text('X', '2'), client)
    for value in [r'ui\Scheme\Case\..\string.txt', r'D:ui\Scheme\Case\string.txt',
                  r'\\server\share\Scheme\Case\string.txt', 'ui', 'ui/Scheme/Case/string.csv',
                  'ui/Scheme/Case/string_Name.with.dot.txt']:
        assert 'reason' in localization_request({'StringTable': value}, text('X', '1'), client)
    assert localization_request({'StringTable': r'\uI\scheme\case\String_测试.TxT'}, text('KEY', '1'), client) == {
        'tablePath': PREFIX + 'String_测试.TxT', 'key': 'KEY'}


def test_matching_escaped_value_and_ineligible_keys(tmp_path):
    hd, manifest, client = source_target(tmp_path)
    (client / 'ui' / PREFIX / 'string.txt').write_bytes(
        HEADER + b'NEWLINE\t1\tline\\nnext\r\nDIFF\t1\tbefore\r\nMISSING_IN_TARGET\t1\tmissing\r\n')
    (hd.resources / PREFIX / 'string.txt').write_bytes(
        b'\xef\xbb\xbf' + HEADER + b'NEWLINE\t1\tline\\nnext\r\nDIFF\t1\tafter\r\nNOT_IN_SOURCE\t1\ttarget\r\n')
    keys = ('NEWLINE', 'DIFF', 'NOT_IN_SOURCE', 'MISSING_IN_TARGET')
    prepare_localization(hd, manifest, client, [{key: text(key) for key in keys}])
    entries = manifest['localization']['tables'][PREFIX + 'string.txt']['entries']
    assert entries['NEWLINE']['value'] == 'line\nnext'
    assert entries['DIFF']['sourceValue'] == 'before'
    assert entries['MISSING_IN_TARGET']['sourceValue'] == 'missing'
    assert all('reason' in entries[key] for key in keys[1:])


def kbt(value):
    payload = b'K\0' + value + b'\0'
    return b'KBT ' + struct.pack('<7I3I', 1, 3, 44 + len(payload), 0, 115, 105, 83, 0, len(value), 2) + payload


def test_target_binary_raw_text_and_txt_priority_are_tracked(tmp_path):
    publication = Publication(tmp_path / 'work', tmp_path / 'journal', [])
    hd, manifest, client = source_target(tmp_path, publication)
    (client / 'ui' / PREFIX / 'string.txt').write_bytes(HEADER + b'K\t1\tliteral\\n\r\n')
    target = hd.resources / PREFIX / 'string.kbt'
    target.write_bytes(kbt(b'literal\\n'))
    prepare_localization(hd, manifest, client, [{'Title': text('K')}])
    assert manifest['localization']['tables'][PREFIX + 'string.txt']['entries']['K']['value'] == r'literal\n'
    absence = {'path': str(target.with_suffix('.txt')), 'absent': True, 'sha256': None}
    assert absence in manifest['inputs']
    assert publication.expected[target.with_suffix('.txt').resolve()] is None

    target.with_suffix('.txt').write_bytes(HEADER + b'broken row')
    hd, manifest, _ = source_target(tmp_path / 'other')
    hd.resources = target.parent.parent.parent
    prepare_localization(hd, manifest, client, [{'Title': text('K')}])
    assert 'reason' in manifest['localization']['tables'][PREFIX + 'string.txt']['entries']['K']


def test_nonstandard_global_source_does_not_reinterpret_default_text(tmp_path):
    hd, manifest, client = source_target(tmp_path)
    (client / 'ui' / 'filepath.txt').write_bytes(b'SchemeGlobalStringValuable\t\\UI\\Scheme\\Case\\string_Custom.txt\r\n')
    prepare_localization(hd, manifest, client, [{'Title': text('K')}])
    assert 'reason' in manifest['localization']['tables'][PREFIX + 'string.txt']['entries']['K']
    assert manifest['inputs'][0]['path'].endswith('filepath.txt')
