"""Recognize the subset of legacy text runs faithfully exported by DX."""
from html import escape
import re


RUN = re.compile(r'<text>(.*?)</text>', re.S)
FIELD = re.compile(r'\s*(?:text\s*=\s*"((?:\\[\s\S]|[^"\\])*)"|font\s*=\s*(\d+))')


def rich_scheme_ids(manifest):
    ids = set()
    if manifest.get('hdCapabilities', {}).get('richLocalization'):
        for table in manifest.get('localization', {}).get('tables', {}).values():
            for entry in table['entries'].values():
                for run in RUN.finditer(entry.get('value', '')):
                    ids.update(m[2] for m in FIELD.finditer(run[1]) if m[2])
    return ids


def _fields(body):
    pos, fields = 0, {}
    body = body.strip()
    while pos < len(body):
        match = FIELD.match(body, pos)
        if not match:
            raise ValueError('富文本段包含 DX 不支持的属性')
        key = 'text' if match[1] is not None else 'font'
        if key in fields:
            raise ValueError('富文本段属性重复')
        fields[key] = match[1] if key == 'text' else match[2]
        pos = match.end()
    if 'text' not in fields:
        raise ValueError('富文本段缺少文字')
    dx_font = re.search(r'(?:^|[\s"])font\s*=\s*(\d+)', body)
    if ((dx_font[1] if dx_font else None) != fields.get('font') or
            not re.search(r'(?:^|\s)text\s*=\s*"', body)):
        raise ValueError('分段属性无法由 DX 无歧义读取')
    return fields


def preview_runs(raw, label, metadata, schemes):
    if metadata.get('stroke') or metadata.get('shadow') or metadata.get('vertical') or label['_spacingX']:
        raise ValueError('DX RichText 不能等价保留基础文字的描边、阴影、竖排或字间距')
    if not RUN.search(raw):
        raise ValueError('未识别的富文本标记')
    def plain(text):
        if re.search(r'<[^>]*>|</?text\b', text):
            raise ValueError('包含不可等价转换的标记')
        return escape(text, quote=False).replace('\n', '<br/>')
    result, pos = [], 0
    for match in RUN.finditer(raw):
        result.append(plain(raw[pos:match.start()]))
        fields = _fields(match[1])
        text = re.sub(r'\\(?:\r?\n|n)', '\n', fields['text']).replace(r'\"', '"')
        text = re.sub(r'<KEY\s+([^>]+)>', r'[\1]', text)
        run = plain(text)
        if 'font' in fields:
            style = schemes.get(fields['font'])
            if not style or style['stroke'] or style['shadow'] or label['_N$file'] != {'__uuid__': style['uuid']}:
                raise ValueError('分段字体未经核验或包含 RichText 无法复现的字形和效果')
            color = ''.join(f'{v:02x}' for v in style['color'])
            run = f"<color=#{color}><size={style['size']}>{run}</size></color>"
        result.append(run)
        pos = match.end()
    result.append(plain(raw[pos:]))
    return ''.join(result)


def rich_component(label, preview, width):
    return {'__type__': 'cc.RichText', '_name': '', '_objFlags': 0, '_enabled': True, '_id': '',
            'node': label['node'], '_N$string': preview, '_N$horizontalAlign': label['_N$horizontalAlign'],
            '_N$fontSize': label['_fontSize'], '_N$lineHeight': label['_lineHeight'],
            '_N$maxWidth': width, '_N$font': label['_N$file'],
            '_isSystemFontUsed': label['_isSystemFontUsed'], '_N$imageAtlas': None, '_N$handleTouchEvent': False}
