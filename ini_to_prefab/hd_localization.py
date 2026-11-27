"""Verify legacy string references against the HD exporter's base language tables."""
import re
import struct
from collections import defaultdict
from pathlib import Path

from .audit import EXTERNAL_LAYERS


TABLE_PREFIX = 'Scheme/Case/'
GLOBAL_TABLE = TABLE_PREFIX + 'string.txt'
TABLE_NAME = re.compile(r'string(?:_[^\\/:*?"<>|\x00-\x1f.]+)?\.txt', re.IGNORECASE)
ESCAPE = re.compile(r'\\([nrt\\"])')
REPLACEMENTS = {'n': '\n', 'r': '\r', 't': '\t', '\\': '\\', '"': '"'}
TEXT_ROW = re.compile(r'([^\t]+)\t[^\t]*\t([^\r\n\u2028\u2029]*)')


TIP_KEYS = ('$Tip', '$TipDisable', '$TipChecked')


def localization_request(root_cfg, cfg, client_root, field='$Text'):
    """Return the original table/key pair, or a reason it cannot be exported."""
    from .core import _literal_text_flag

    tip = field in TIP_KEYS
    key = cfg.get(field)
    if not key or _literal_text_flag(cfg.get('OrgTip' if tip else 'OrgText')):
        return None
    if (tip and key.casefold() == 'tip') or (not tip and cfg.get('._WndType') != 'Text'):
        return None
    type_field = 'TipTableType' if tip else 'TableType'
    try:
        table_type = int(cfg.get(type_field) or '0')
    except ValueError:
        table_type = -1
    if table_type == 0:
        return {'tablePath': GLOBAL_TABLE, 'key': key}
    if table_type != 1:
        return {'key': key, 'reason': type_field + ' 必须为 0 或 1'}

    configured = root_cfg.get('StringTable', '')
    if not configured.strip():
        return {'key': key, 'reason': '根节点缺少私有 StringTable'}
    try:
        table = _table_path(configured, Path(client_root) / 'ui')
    except ValueError as exc:
        return {'key': key, 'reason': str(exc)}
    return {'tablePath': table, 'key': key}


def _table_path(configured, ui):
    configured = configured.strip().strip('"\'').strip().replace('\\', '/')
    if configured.startswith('//') or any(part in {'.', '..'} for part in configured.split('/')):
        raise ValueError('字符串表路径位于源客户端 UI 目录之外')
    path = Path(configured)
    if path.drive:
        if not path.is_absolute() or not path.is_relative_to(ui.absolute()):
            raise ValueError('字符串表路径位于源客户端 UI 目录之外')
        path = path.relative_to(ui.absolute())
        parts = path.parts
    else:
        parts = tuple(configured.lstrip('/').split('/'))
        if parts[0].casefold() == 'ui':
            parts = parts[1:]
    if (len(parts) != 3 or tuple(part.casefold() for part in parts[:-1]) != ('scheme', 'case')
            or not TABLE_NAME.fullmatch(parts[-1])):
        raise ValueError('字符串表需要指向 Scheme/Case 下可导出的文件')
    return TABLE_PREFIX + parts[-1]


def _text(bytes_):
    try:
        return bytes_.decode('utf-8-sig')
    except UnicodeDecodeError:
        return bytes_.decode('gb18030')


def _source_rows(bytes_):
    # Keep the converter's legacy text table lookup behavior for fallback text.
    rows = {}
    for line in bytes_.decode('gb18030').splitlines()[1:]:
        fields = line.split('\t')
        if len(fields) >= 3 and fields[0].strip():
            key, raw = fields[0].strip(), fields[2].strip()
            rows.setdefault(key, (raw, ESCAPE.sub(lambda m: REPLACEMENTS[m[1]], raw)))
    return rows


def _target_text_rows(bytes_):
    header, *lines = re.split(r'\r?\n', _text(bytes_))
    if header != 'ID\tLength\tString':
        raise ValueError('目标字符串表缺少 ID / Length / String 表头')
    rows = {}
    for number, line in enumerate(lines, 2):
        if not line.strip():
            continue
        row = TEXT_ROW.fullmatch(line)
        if not row:
            raise ValueError(f'目标字符串表第 {number} 行格式无效')
        rows.setdefault(row[1], ESCAPE.sub(lambda m: REPLACEMENTS[m[1]], row[2]))
    return rows


def _target_binary_rows(bytes_):
    """Read the three-column DX KBT variant accepted by Creator tables.js."""
    if len(bytes_) < 32 or bytes_[:4] != b'KBT ':
        raise ValueError('目标文件不是 DX 字符串 KBT 表')
    count, columns, size, _, key_type, length_type, value_type = struct.unpack_from('<7I', bytes_, 4)
    if columns != 3 or size != len(bytes_) or (key_type, length_type) != (115, 105) or value_type not in (83, 115):
        raise ValueError('目标文件不是 DX 字符串 KBT 表')
    pool = 32 + count * 12
    if pool > size:
        raise ValueError('目标 KBT 行数越界')

    def string(offset):
        start = pool + offset
        end = bytes_.find(b'\0', start)
        if end == -1:
            raise ValueError('目标 KBT 字符串越界')
        return _text(bytes_[start:end])

    rows = {}
    for index in range(count):
        key, _, value = struct.unpack_from('<3I', bytes_, 32 + index * 12)
        rows.setdefault(string(key), string(value))
    return rows


def _root_cfg(sections):
    roots = [cfg for cfg in sections.values()
             if not cfg.get('._Parent') or
             (cfg.get('._Parent') in EXTERNAL_LAYERS and cfg['._Parent'] not in sections and
              cfg.get('._WndType') in {'WndFrame', 'WndWindow'})]
    return roots[0] if len(roots) == 1 else {}


def _normalize_case(path):
    # Preserve the spelling expected by editors and asset packs on case-sensitive hosts.
    if path.parent.is_dir():
        matches = sorted(p for p in path.parent.iterdir()
                         if p.name.casefold() == path.name.casefold() and p.is_file())
        for match in matches:
            if match.name == path.name:
                return match
        if len(matches) == 1:
            return matches[0]
    return path


def _global_source_table(hd, ui):
    filepath = ui / 'filepath.txt'
    if not filepath.is_file():
        hd.record_absence(filepath)
        return ui / GLOBAL_TABLE
    if not filepath.resolve().is_relative_to(ui.resolve()):
        raise ValueError('源 filepath.txt 位于客户端 UI 目录之外')
    for line in _text(hd.read_inputs([filepath])[filepath.resolve()]).splitlines():
        parts = line.split('\t')
        if parts[0].casefold() != 'schemeglobalstringvaluable':
            continue
        value = parts[1].strip() if len(parts) > 1 else ''
        if _table_path(value, ui).casefold() != GLOBAL_TABLE.casefold():
            raise ValueError('源全局表与当前 INI 读取器使用的 Scheme/Case/string.txt 不一致')
        return ui / GLOBAL_TABLE
    return ui / GLOBAL_TABLE


def prepare_localization(hd, manifest, client_root, sections_by_root):
    caps = manifest.get('hdCapabilities', {})
    if not (caps.get('localization') or caps.get('hoverTips')):
        return
    client = Path(client_root).resolve()
    ui = client / 'ui'
    result = {'clientRoot': str(client), 'tables': {}}
    manifest['localization'] = result
    requests = defaultdict(set)
    for sections in sections_by_root:
        root_cfg = _root_cfg(sections)
        for cfg in sections.values():
            kind = cfg.get('._WndType')
            fields = []
            if kind == 'Text' and caps.get('localization'):
                fields = ['$Text']
            if kind in {'WndButton', 'WndCheckBox', 'WndPage'} and caps.get('hoverTips'):
                fields = TIP_KEYS if kind != 'WndButton' else TIP_KEYS[:2]
            for field in fields:
                request = localization_request(root_cfg, cfg, client, field)
                if request and 'tablePath' in request:
                    requests[request['tablePath']].add(request['key'])
    for table, keys in sorted(requests.items()):
        entry = {'entries': {}}
        result['tables'][table] = entry
        source_rows = {}
        target_rows = {}
        try:
            source = _normalize_case(_global_source_table(hd, ui) if table.casefold() == GLOBAL_TABLE.casefold() else ui / table)
            txt = _normalize_case(hd.resources / table)
            # The engine honors TXT first, then tries a same-name binary table.
            target = txt if txt.is_file() else _normalize_case(txt.with_suffix('.kbt'))
            entry.update(source=str(source), target=str(target),
                         tablePath=TABLE_PREFIX + (target.stem + '.txt' if target.suffix.casefold() == '.kbt' else target.name))
            if not source.resolve().is_relative_to(ui.resolve()) or not target.resolve().is_relative_to(hd.resources.resolve()):
                raise ValueError('字符串表实际路径位于所属客户端 UI 目录之外')
            if not source.is_file():
                if not source.exists():
                    hd.record_absence(source)
                raise ValueError('缺少源 TXT 字符串表')
            source_rows = _source_rows(hd.read_inputs([source])[source.resolve()])
            if not target.is_file():
                for missing in dict.fromkeys((txt, target)):
                    if not missing.exists():
                        hd.record_absence(missing)
                raise ValueError('缺少目标基准字符串表')
            # A TXT created after reading a KBT would change exporter precedence.
            if target != txt:
                hd.record_absence(target.with_suffix('.txt'))
            binary = target.suffix.casefold() == '.kbt'
            target_rows = (_target_binary_rows if binary else _target_text_rows)(hd.read_inputs([target])[target.resolve()])
        except (OSError, ValueError) as exc:
            entry['reason'] = str(exc)
        for key in sorted(keys):
            if 'reason' in entry:
                record = {'reason': entry['reason']}
            elif key not in source_rows:
                record = {'reason': '源字符串表缺少此键'}
            elif key not in target_rows:
                record = {'reason': '目标字符串表缺少此键'}
            elif target_rows[key] not in source_rows[key]:
                record = {'reason': '源和目标字符串表文案不同'}
            else:
                record = {'value': target_rows[key]}
            if 'reason' in record and key in source_rows:
                record['sourceValue'] = source_rows[key][0]
            entry['entries'][key] = record
