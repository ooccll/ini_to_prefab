"""Resolve matched Creator annotations into concrete, transactional Widget outputs."""
from pathlib import Path, PureWindowsPath

from .toolkit import ini_section_names
from .widget_export import assign_widget_names
from .workspace import valid_windows_filename


class MoreWidgetSources(Exception):
    """Newly reached subtrees must join the shared resource preparation pass."""

    def __init__(self, rows):
        self.rows = rows


def _relative_file(root, value, suffix):
    path = PureWindowsPath(value.strip())
    if path.anchor or path.suffix.casefold() != suffix or not all(valid_windows_filename(p) for p in path.parts):
        return None
    target = root.joinpath(*path.parts).resolve()
    return target if target.is_relative_to(root.resolve()) else None


class WidgetSources:
    def __init__(self, main, ini, client, rows, audits, publication, generate_meta):
        self.main = main.resolve()
        self.assets = next(path for path in self.main.parents if path.name.casefold() == 'assets')
        self.ini = ini
        self.client = client
        self.publication = publication
        self.generate_meta = generate_meta
        self.sections = {path: audit['sections'].keys() for path, audit in audits.items()}
        self.targets = {}
        self.unavailable = {}
        self.pending = []
        self.default_names = {}
        for path, audit in audits.items():
            if publication.watch(path) != audit['sha256']:
                raise ValueError(f'INI 在转换期间发生变化：{path}')
            for item in audit['lua']['files']:
                if publication.watch(Path(item['path'])) != item['sha256']:
                    raise ValueError(f"Lua 在转换期间发生变化：{item['path']}")
        for row in rows:
            target = (self.assets / row['asset_path'] if 'asset_path' in row else
                      main.parent / (row['prefab_name'] + '.prefab'))
            identity = (row['source_path'], row['node'])
            self._claim(target, identity)
            if 'asset_path' not in row or row.get('assigned_path'):
                self.default_names[(row['ini'].casefold(), row['node'])] = target.stem

    def _claim(self, target, identity):
        if target == self.main or target in self.publication.removals:
            raise ValueError(f'动态预制输出与主预制或迁移路径冲突：{target}')
        if target in self.unavailable:
            raise ValueError(f'动态预制来源冲突：{target} 已有无法解析的来源 {self.unavailable[target]}')
        if target in self.targets and self.targets[target] != identity:
            old_file, old_section = self.targets[target]
            new_file, new_section = identity
            raise ValueError(f'动态预制来源冲突：{target} 同时指向 {old_file}#{old_section} 和 {new_file}#{new_section}')
        self.targets[target] = identity

    def resolve(self, ini_source, prefab_path, host, evidence, warnings):
        raw, _, node = ini_source.strip().partition('#')
        source = _relative_file(self.client, raw, '.ini')
        target = _relative_file(self.assets, prefab_path, '.prefab') if prefab_path else None
        identity = (source, node)
        if prefab_path and target is None:
            reason = 'invalid_prefab_path'
        elif source is None or not source.is_relative_to(self.client / 'ui/Config/Default') or not node:
            reason = 'invalid_ini_source'
        elif source.is_dir():
            reason = 'invalid_ini_source'
        elif not self.publication.watch(source):
            reason = 'ini_missing'
        else:
            if source not in self.sections:
                self.sections[source] = set(ini_section_names(source))
            reason = None if node in self.sections[source] else 'section_missing'
        if reason:
            if target:
                if target in self.targets:
                    raise ValueError(f'动态预制来源冲突：{target} 同时用于生成模板和无法解析的来源 {ini_source}')
                self.unavailable[target] = ini_source
            warnings.append(dict(code='node_load_prefab_' + reason, node=host, iniSource=ini_source,
                                 prefabPath=prefab_path, **evidence))
            return prefab_path

        relative = source.relative_to(self.client).as_posix()
        row = dict(ini=relative, node=node, source_path=source, resolution='existing_prefab', origins=[])
        if target is None:
            # Reserve explicit filenames belonging to other sources. A custom name
            # on a sibling host must not change this host's default filename.
            names = {path: path.stem for path, owner in self.targets.items()
                     if path.parent == self.main.parent and owner != identity}
            names.update({path: path.stem for path in self.unavailable if path.parent == self.main.parent})
            names.update(self.default_names)
            assign_widget_names([row], self.ini, self.client, names, self.main.parent)
            target = self.main.parent / (row['prefab_name'] + '.prefab')
            self.default_names[(relative.casefold(), node)] = row['prefab_name']
        if target not in self.targets:
            self.pending.append(dict(row, prefab_name=target.stem, asset_path=target.relative_to(self.assets).as_posix(),
                                     assigned_path=not prefab_path, sourcePrefab=evidence['sourcePrefab'], hostNode=host))
            self.publication.watch(target)
            if self.generate_meta:
                self.publication.watch(target.with_suffix('.prefab.meta'))
        self._claim(target, identity)
        return prefab_path or target.relative_to(self.assets).as_posix()
