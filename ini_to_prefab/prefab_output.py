"""Locate published Prefabs and their source ownership across directory layouts."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import shutil

from .toolkit import read_json, write_json


def default_directory(ini: Path) -> Path | None:
    path = ini.resolve()
    for parent in (path, *path.parents):
        if tuple(part.casefold() for part in parent.parts[-3:]) == ('ui', 'config', 'default'):
            return parent
    return None


@dataclass(frozen=True)
class PrefabPaths:
    flat: Path
    grouped: Path

    @classmethod
    def in_directory(cls, ini, directory):
        name = ini.stem + '.prefab'
        return cls(directory / name, directory / ini.stem / name)

    @classmethod
    def from_source(cls, ini, root):
        default = default_directory(ini)
        directory = root / ini.resolve().parent.relative_to(default) if default else root
        return cls.in_directory(ini, directory)

    def state_path(self, journal_root):
        key = hashlib.sha256(str(self.grouped.resolve()).casefold().encode()).hexdigest()
        return journal_root / 'widget-bundles' / (key + '.json')

    def read_record(self, journal_root, client, exists):
        state = self.state_path(journal_root)
        if exists(state):
            return read_json(state)
        sidecar = self.grouped.with_suffix('.widgets.json')
        if client and exists(sidecar):
            old = read_json(sidecar)
            return {'source': str(client / old['sourceIni']), 'grouped': True,
                    'names': [[row['sourceIni'].casefold(), row['sourceNode'], Path(row['prefab']).stem]
                              for row in old.get('widgets', [])]}
        return None

    def recorded_main(self, record):
        return self.grouped if record.get('grouped', True) else self.flat

    def recorded_assets(self, record):
        assets = {self.recorded_main(record)}
        for _, _, name in record['names']:
            if not name or Path(name).name != name or name in {'.', '..'}:
                raise ValueError(f'Widget 发布记录中的文件名无效：{name}')
            assets.add(self.grouped.parent / (name + '.prefab'))
        return assets | {path.with_suffix('.prefab.meta') for path in assets}

    def competing_owner(self, target, ini, journal_root, client, exists):
        # Screen/Screen.prefab could also be the ungrouped output of Screen/Screen.ini.
        if target.parent.name.casefold() != ini.stem.casefold():
            return None
        directory = target.parent if target == self.grouped else target.parent.parent
        other = self.in_directory(ini, directory)
        record = other.read_record(journal_root, client, exists)
        if record and Path(record['source']) != ini and other.recorded_main(record) == target:
            return Path(record['source'])
        return None


def successful_publications(reports):
    """Newest first, so a batch can look up all owners in one pass."""
    for path in sorted(reports.glob('publish_*/result.json'), key=lambda p: p.stat().st_mtime_ns, reverse=True):
        try:
            report = read_json(path)
        except (OSError, ValueError):
            continue
        if (isinstance(report, dict) and report.get('kind') == 'ini-final-conversion'
                and report.get('ok') is True and report.get('output')):
            yield report


def last_publication(prefab, reports):
    return next((report for report in successful_publications(reports) if Path(report['output']) == prefab), None)


def repair_paths(ini, root, project):
    """Prefer the mirrored location. A legacy fallback must belong to this INI."""
    ini = ini.resolve()
    root = root.absolute()
    paths = PrefabPaths.from_source(ini, root)
    default = default_directory(ini)
    client = default.parents[2] if default else None
    legacy = PrefabPaths.in_directory(ini, root)
    journal = project / 'state/publications'
    unrecorded = []
    for layout in dict.fromkeys((paths, legacy)):
        candidates = [p for p in (layout.flat, layout.grouped) if p.is_file()]
        if not candidates:
            continue
        record = layout.read_record(journal, client, Path.is_file)
        if record:
            main = layout.recorded_main(record)
            if main in candidates and Path(record['source']) == ini:
                return [main]
            continue
        if layout == paths:
            unrecorded = [p for p in candidates if not layout.competing_owner(p, ini, journal, client, Path.is_file)]
            if paths == legacy:
                unrecorded = [p for p in unrecorded if
                              Path((last_publication(p, project / 'reports') or {}).get('input', ini)) == ini]
        else:
            confirmed = []
            for path in candidates:
                report = last_publication(path, project / 'reports')
                if report and Path(report['input']) == ini:
                    confirmed.append(path)
                elif path in unrecorded:
                    unrecorded.remove(path)
            if confirmed:
                return confirmed
    return unrecorded


def _prior_report(publication, ini, candidates, reports, *, ignore_other_sources=False):
    previous = None
    for path in candidates:
        digest = publication.watch(path)
        if not digest:
            continue
        report = last_publication(path, reports)
        if report and Path(report['input']) != ini and ignore_other_sources:
            continue
        if (not report or Path(report['input']) != ini or
                not any(Path(f['target']) == path and f.get('after') == digest for f in report.get('files', []))):
            raise ValueError(f'无法确认同名预制的来源：{path}')
        if previous:
            raise ValueError(f'同一 INI 有两份旧预制：{previous["output"]}、{path}')
        previous = report
    return previous


def _relocate_widgets(publication, names, old_dir, new_dir, active_names):
    previous = {}
    for name in sorted(names):
        if not name or Path(name).name != name or name in {'.', '..'}:
            raise ValueError(f'Widget 发布记录中的文件名无效：{name}')
        old = old_dir / (name + '.prefab')
        new = new_dir / old.name
        if publication.watch(new) or new.with_suffix('.prefab.meta').exists():
            raise ValueError(f'Widget 迁移目标已被占用：{new}')
        if not publication.watch(old):
            if publication.watch(old.with_suffix('.prefab.meta')):
                raise ValueError(f'旧 Widget 缺少预制：{old}')
            continue
        previous[name] = old
        for source, target in ((old, new), (old.with_suffix('.prefab.meta'), new.with_suffix('.prefab.meta'))):
            if publication.watch(source):
                if publication.watch(target):
                    raise ValueError(f'Widget 迁移目标已被占用：{target}')
                publication.remove(source)
                # Active prefabs are regenerated with their old LuaBind. Assets omitted
                # by the current manifest and existing META files are moved verbatim.
                if source != old or name not in active_names:
                    staged = publication.work / 'relocated-widgets' / source.name
                    staged.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, staged)
                    publication.add(staged, target)
    return previous


def _retire_legacy_record(publication, layout, ini, client):
    state = layout.state_path(publication.journal_root)
    if publication.watch(state):
        publication.remove(state)
    sidecar = layout.grouped.with_suffix('.widgets.json')
    if publication.watch(sidecar):
        if client is None or Path(client / read_json(sidecar)['sourceIni']) != ini:
            raise ValueError(f'旧 Widget 清单的来源不匹配：{sidecar}')
        publication.remove(sidecar)
        meta = sidecar.with_suffix('.json.meta')
        if publication.watch(meta):
            publication.remove(meta)


def prepare_prefab_publication(publication, ini, client, paths, legacy, manifest, generate_meta, reports, *,
                               keep_grouped=False, shared=None):
    from .widget_export import assign_widget_names

    templates = manifest['templates'] if manifest else []
    flat, grouped = paths.flat, paths.grouped
    target, alternate = (grouped, flat) if templates or keep_grouped else (flat, grouped)
    state = paths.state_path(publication.journal_root)
    record = paths.read_record(publication.journal_root, client, publication.watch)
    if record and Path(record['source']) != ini:
        raise ValueError(f'INI 同名输出目录已属于另一个源界面：{paths.recorded_main(record)}')
    previous = paths.recorded_main(record) if record else None
    target_digest = publication.watch(target)
    if shared and target_digest and (owner := shared.owner_at(target)) and shared.owns(target, *owner):
        raise ValueError(f'主预制与已发布的公共控件路径冲突：{target}')
    if target_digest and paths.competing_owner(target, ini, publication.journal_root, client, publication.watch):
        raise ValueError(f'预制输出位置已属于另一个源界面：{target}')
    if target_digest and not record:
        report = last_publication(target, reports)
        if report and Path(report['input']) != ini:
            raise ValueError(f'预制输出位置已属于另一个源界面：{target}')
    relocating_bundle = False
    if paths != legacy:
        old = legacy.read_record(publication.journal_root, client, publication.watch)
        if old and Path(old['source']) == ini:
            # Users may already have published into the correct subfolder manually.
            # An abandoned ownership record alone must not block the next update.
            if record:
                current_assets = paths.recorded_assets(record)
                old_asset = next((p for p in legacy.recorded_assets(old) - current_assets if publication.watch(p)), None)
                current_asset = next((p for p in current_assets if p.is_file() and publication.watch(p)), None)
                if old_asset and current_asset:
                    raise ValueError(f'新旧位置都有当前 INI 的文件：{current_asset}、{old_asset}')
                relocating_bundle = old_asset is not None
            else:
                relocating_bundle = True
            if relocating_bundle:
                record = old
                previous = legacy.recorded_main(old)
            _retire_legacy_record(publication, legacy, ini, client)
        elif not old and not record and not target_digest:
            report = _prior_report(publication, ini, (legacy.flat, legacy.grouped), reports, ignore_other_sources=True)
            if report:
                previous = Path(report['output'])
                if report.get('widgets'):
                    source_client = client or default_directory(ini).parents[2]
                    record = {'names': [(Path(row['sourceIni']).relative_to(source_client).as_posix().casefold(),
                                         row['sourceNode'], Path(row['prefab']).stem) for row in report['widgets']
                                        if not row.get('assetPath')]}
                    relocating_bundle = True
        # Creator may already have moved the main into the shared folder. Only adopt
        # that destination when no old asset remains and its source identity matches.
        if (shared and previous == flat and target == grouped and target_digest and not relocating_bundle
                and not publication.watch(flat) and not publication.watch(flat.with_suffix('.prefab.meta'))
                and shared.confirmed_main(target, ini)):
            previous = target
        if previous is not None and previous != target and (target_digest or target.with_suffix('.prefab.meta').exists()):
            raise ValueError(f'预制迁移目标已被占用：{target}')
    if previous is None and not target_digest:
        report = _prior_report(publication, ini, [alternate], reports, ignore_other_sources=paths != legacy)
        previous = Path(report['output']) if report else None

    moved_prefab = None
    moved_meta = False
    if previous and previous != target and not publication.watch(previous) and previous.with_suffix('.prefab.meta').exists():
        raise ValueError(f'旧位置存在 META，但缺少预制：{previous}')
    if previous and previous != target and publication.watch(previous):
        meta = target.with_suffix('.prefab.meta')
        old_meta = previous.with_suffix('.prefab.meta')
        moved_meta = bool(publication.watch(old_meta))
        target_meta = publication.watch(meta) if generate_meta or moved_meta else meta.exists()
        if target_digest or target_meta:
            raise ValueError(f'预制迁移目标已被占用：{target}')
        publication.remove(previous)
        if moved_meta:
            publication.remove(old_meta)
        moved_prefab = previous

    names = {(source, node): name for source, node, name in record['names']} if record else {}
    if shared:
        old_dir = legacy.grouped.parent if relocating_bundle else grouped.parent
        for asset, source, node in (record or {}).get('legacyShared', []):
            old_path = (shared.assets / asset).resolve()
            old_source = (client / source).resolve()
            if old_path.is_relative_to(shared.prefabs.resolve()) and old_source.is_relative_to(shared.root):
                shared.legacy[old_path] = (old_source, node)
        for (source, node), name in names.items():
            if (client / source).is_relative_to(shared.root) and Path(name).name == name:
                shared.legacy[(old_dir / (name + '.prefab')).resolve()] = (client / source, node)
        names = {key: name for key, name in names.items() if not (client / key[0]).is_relative_to(shared.root)}
    existing_names = set(names.values())
    private = [row for row in templates if not row.get('shared')]
    if private:
        assign_widget_names(private, ini, client, names, grouped.parent,
                            reserved=shared.reserved_names(ini) if shared else ())
        for row in private:
            widget = grouped.parent / (row['prefab_name'] + '.prefab')
            if shared and shared.owner_at(widget):
                raise ValueError(f'私有模板与公共控件路径冲突：{widget}')
            publication.add_destination(widget)
            publication.watch(widget)
            if generate_meta:
                meta = widget.with_suffix('.prefab.meta')
                publication.add_destination(meta)
                publication.watch(meta)

    previous_widgets = {}
    if relocating_bundle:
        previous_widgets = _relocate_widgets(publication, existing_names, legacy.grouped.parent,
                                             grouped.parent, {row['prefab_name'] for row in private})
    staged = publication.work / 'widget-bundle.json'
    bundle = {'source': str(ini), 'grouped': target == grouped,
              'names': [[*identity, name] for identity, name in sorted(names.items())]}
    if shared and shared.legacy:
        bundle['legacyShared'] = [[asset.relative_to(shared.assets.resolve()).as_posix(),
                                   source.relative_to(client).as_posix(), node]
                                  for asset, (source, node) in sorted(shared.legacy.items())]
    write_json(staged, bundle)
    publication.add(staged, state)
    return moved_prefab, moved_meta, previous_widgets
