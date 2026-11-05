"""Resolve existing Creator fonts only; stage selected assets for validation."""
from pathlib import Path
import shutil
import uuid

from .toolkit import read_json, sha256

FALLBACK_RELATIVE = Path('Base/fzht_GBK.TTF')


def font_meta(path):
    if not path.is_file():
        raise FileNotFoundError(f'字体资源不存在: {path}')
    meta_path = Path(str(path) + '.meta')
    if not meta_path.is_file():
        raise FileNotFoundError(f'字体元数据不存在: {meta_path}')
    meta = read_json(meta_path)
    try:
        if not isinstance(meta, dict) or not isinstance(meta.get('uuid'), str):
            raise ValueError()
        uuid.UUID(meta['uuid'])
        if meta.get('importer') != 'ttf-font':
            raise ValueError()
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError(f'字体元数据 UUID 或 importer 无效: {meta_path}') from exc
    return meta


class ExistingFonts:
    def __init__(self, root, assets, manifest, publication=None):
        self.root = Path(root).resolve()
        self.assets = Path(assets).resolve()
        self.manifest = manifest
        self.publication = publication
        self.by_hash = {}
        self.selected = {}
        for path in sorted(self.root.rglob('*')):
            if path.is_file() and path.suffix.lower() in {'.ttf', '.otf'}:
                try:
                    meta = font_meta(path)
                except (OSError, ValueError):
                    continue  # Invalid candidates are not valid existing fonts.
                self.by_hash.setdefault(sha256(path), (path, meta))

    def select(self, path, meta):
        key = str(path.resolve()).casefold()
        if key in self.selected:
            return self.selected[key]
        meta_path = Path(str(path) + '.meta')
        for input_path in (path, meta_path):
            digest = sha256(input_path)
            if self.publication and self.publication.watch(input_path) != digest:
                raise RuntimeError(f'字体准备期间发生变化: {input_path}')
            self.manifest['inputs'].append({'path': str(input_path), 'sha256': digest})
        target = self.assets / 'Fonts' / path.relative_to(self.root)
        # Copy only the chosen existing font, never the unmatched source font.
        # These files are validation artifacts, excluded from final publication.
        if target.resolve() != path.resolve():
            target.parent.mkdir(parents=True, exist_ok=True)
            for source, staged in ((path, target), (meta_path, Path(str(target) + '.meta'))):
                if staged.exists():
                    raise FileExistsError(staged)
                shutil.copy2(source, staged)
                if sha256(source) != sha256(staged):
                    raise RuntimeError(f'字体校验副本不一致: {source}')
                self.manifest['outputs'].append({'path': str(staged), 'sha256': sha256(staged)})
        record = {'uuid': meta['uuid'], 'path': str(path), 'existingPath': str(path),
                  'stagedPath': str(target), 'publish': False}
        self.selected[key] = record
        return record

    def fallback(self):
        if 'fallbackFont' not in self.manifest:
            path = self.root / FALLBACK_RELATIVE
            record = self.select(path, font_meta(path))
            self.manifest['fallbackFont'] = dict(record, fallback=True)
        return self.manifest['fallbackFont']

    def resolve(self, source, client):
        from .visual import path_key
        source = source.resolve()
        key = path_key(source)
        if key in self.manifest['fonts']:
            return self.manifest['fonts'][key]
        digest = sha256(source) if source.is_file() else None
        matched = self.by_hash.get(digest)
        # Keep the established canonical Base binding for FZHT.
        if source.name.casefold() == FALLBACK_RELATIVE.name.casefold():
            chosen = self.fallback()
            is_fallback = False
        elif matched:
            chosen = self.select(*matched)
            is_fallback = False
        else:
            chosen = self.fallback()
            is_fallback = True
        reason = ('missing_matching_cocos_font' if digest else 'source_font_missing') if is_fallback else None
        record = dict(chosen, source=str(source), sourceIdentity=source.relative_to(client.resolve()).as_posix().casefold(),
                      sourceSha256=digest, reusedImportedUuid=not is_fallback, fallback=is_fallback,
                      fallbackReason=reason)
        self.manifest['fonts'][key] = record
        if digest:
            self.manifest['inputs'].append({'path': str(source), 'sha256': digest})
        if is_fallback:
            self.manifest['warnings'].append({'code': 'font_fallback_to_fzht', 'source': str(source),
                'reason': reason, 'fallback': chosen['path'], 'uuid': chosen['uuid']})
        return record
