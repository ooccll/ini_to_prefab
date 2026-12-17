from __future__ import annotations

import base64
import copy
import re
import uuid
from pathlib import Path

from .node_identity import logical_node_key, source_node_ids
from .toolkit import call_json, sha256, verify_tools
from .report_io import ReportStore, write_report
from .workspace import filesystem_path


# Only components already present in the target Cocos project may be generated.
# Extend this set only after checking the target engine, never by shipping a script.
EXISTING_COMPONENT_TYPES = {
    'cc.Sprite', 'cc.SpriteExt', 'cc.Label', 'cc.RichText', 'cc.LabelOutline', 'cc.LabelShadow', 'cc.LabelExt', 'cc.Localization', 'cc.Button',
    'cc.Toggle', 'cc.ToggleGroupIndex', 'cc.ToggleGroup', 'cc.ToggleObject', 'cc.ButtonExt',
    'cc.EditBox', 'cc.ScrollView', 'cc.Layout', 'cc.LayoutCellMargin', 'cc.Widget', 'cc.Mask',
    'cc.SFX', 'cc.MiniScene', 'cc.VideoPlayer', 'cc.WebView',
    'cc.Animation', 'cc.Scrollbar', 'cc.LuaBind',
    'cc.ButtonTargetDrag', 'cc.FollowGlobalUIAlpha', 'cc.NodeLoadPrefab-EditorOnly',
}


def _walk_refs(value):
    if isinstance(value, dict):
        if '__id__' in value: yield value['__id__']
        else:
            for child in value.values(): yield from _walk_refs(child)
    elif isinstance(value, list):
        for child in value: yield from _walk_refs(child)


def simplify(objects: list[dict], audit: dict, decisions: dict) -> tuple[list[dict], list[dict], dict]:
    objects = copy.deepcopy(objects)
    source_ids = source_node_ids(objects)
    removed, changes, bindings = set(), [], {}
    def protect(name, operation):
        if name not in audit['sections'] or name not in source_ids or source_ids[name] in removed:
            raise ValueError(f'unknown or previously removed section: {name}')
        if objects[source_ids[name]]['_migrationOrigin'].get('scriptScrollPosition'):
            raise ValueError(f'{name}: retained by the script-driven scroll binding')
        if name in audit.get('hdWidgetTargets', ()):
            raise ValueError(f'{name}: required by an HD Widget target')
        if name in audit.get('luaBindTargets', ()):
            raise ValueError(f'{name}: 已有 LuaBind 引用了此节点')
        if not operation.get('reason'):
            raise ValueError(f'{name}: explicit reason and luaReviewed=true are required')
        if operation.get('luaReviewed') is not True:
            from .automatic import automatic_lua_blockers
            if operation.get('staticReviewed') is not True or automatic_lua_blockers(audit, name):
                raise ValueError(f'{name}: explicit reason and luaReviewed=true are required')
        hits = [e for e in audit['lua']['evidence'] if name in e['sections']]
        if hits: raise ValueError(f'{name}: known Lua references require an implemented adapter; simplification refused')
        for section, cfg in audit['sections'].items():
            for key, value in cfg.items():
                if key in {'._Parent', '._WndType'}: continue
                if name in re.split(r'[/\\|,]', value):
                    raise ValueError(f'{name}: INI reference from {section}.{key}')
        return source_ids[name]
    def structural_only(node_id):
        for i, obj in enumerate(objects):
            if i in removed or obj.get('__type__') in {'cc.Node', 'cc.PrefabInfo'}: continue
            if node_id in set(_walk_refs(obj)):
                raise ValueError(f'{objects[node_id]["_name"]}: component reference prevents removal')
    def discard(node_id):
        removed.add(node_id)
        info = objects[node_id].get('_prefab')
        if info: removed.add(info['__id__'])
    for operation in decisions.get('collapseHandles', []):
        name = operation['section']; node_id = protect(name, operation)
        cfg = audit['sections'][name]; node = objects[node_id]
        allowed = {'._WndType', '._Parent', 'Left', 'Top', 'Width', 'Height', 'PosType',
                   'HandleType', 'FirstItemPosType', 'LockShowAndHide', 'Alpha'}
        if cfg.get('._WndType') != 'Handle' or set(cfg) - allowed:
            raise ValueError(f'{name}: handle has behavior or unclassified properties')
        for key in ('PosType', 'HandleType', 'FirstItemPosType', 'LockShowAndHide'):
            if float(cfg.get(key, '0')) != 0: raise ValueError(f'{name}: nontrivial {key}')
        if not node.get('_parent') or node['_components'] or not node['_active'] or node['_opacity'] != 255:
            raise ValueError(f'{name}: root, component, or visibility semantics prevent folding')
        structural_only(node_id)
        parent_id = node['_parent']['__id__']; parent = objects[parent_id]
        if any(objects[r['__id__']].get('__type__') == 'cc.Layout' for r in parent['_components']):
            raise ValueError(f'{name}: parent Layout requires the original child boundary')
        sibling_roles = {objects[r['__id__']].get('_migrationOrigin', {}).get('role') for r in parent['_children']}
        if 'wnd-container-layout' in sibling_roles:
            raise ValueError(f'{name}: 保留窗口排版层外的独立 Handle')
        if sibling_roles & {'scroll-view', 'handle-scroll-view'}:
            raise ValueError(f'{name}: 保留滚动视口外的固定 Handle')
        # A pure Handle may translate its children; folding preserves their world transforms.
        trs = node['_trs']['array']
        if trs[3:] != [0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0] or node.get('_skewX', 0) or node.get('_skewY', 0):
            raise ValueError(f'{name}: unsupported transform composition')
        children = node['_children']
        siblings = {objects[r['__id__']]['_name'] for r in parent['_children'] if r['__id__'] != node_id}
        if any(objects[r['__id__']]['_name'] in siblings for r in children):
            raise ValueError(f'{name}: folding would create an ambiguous exported child path')
        position = parent['_children'].index({'__id__': node_id})
        parent['_children'][position:position + 1] = children
        for ref in children:
            child = objects[ref['__id__']]; child['_parent'] = {'__id__': parent_id}
            for axis in range(3): child['_trs']['array'][axis] += trs[axis]
        discard(node_id)
        bindings[name] = {'kind': 'folded_container', 'target': parent['_name'], 'runtimeAlias': False}
        changes.append({'operation': 'collapse_handle', 'source': name, 'parent': parent['_name'],
                        'children': [objects[r['__id__']]['_name'] for r in children], 'reason': operation['reason']})
    for operation in decisions.get('buttonBackgrounds', []):
        button_name, image_name = operation['button'], operation['image']
        image_id = protect(image_name, operation); button_id = source_ids[button_name]
        image, button = objects[image_id], objects[button_id]
        if audit['sections'][button_name].get('._WndType') != 'WndButton' or audit['sections'][image_name].get('._WndType') != 'Image':
            raise ValueError('buttonBackgrounds requires WndButton and Image')
        if image.get('_parent') != {'__id__': button_id} or image['_children']:
            raise ValueError(f'{image_name}: background must be a direct leaf after Handle folding')
        controls = [objects[ref['__id__']] for ref in button['_components']
                    if objects[ref['__id__']]['__type__'] == 'cc.Button']
        target_ref = controls[0].get('_N$target') if len(controls) == 1 else None
        if target_ref not in button['_children']:
            raise ValueError(f'{button_name}: expected a dedicated Button Target')
        target_id = target_ref['__id__']
        target = objects[target_id]
        origin = target.get('_migrationOrigin', {})
        if origin.get('kind') != 'internal' or origin.get('owner') != button_name or target['_children']:
            raise ValueError(f'{button_name}: expected an internal leaf Button Target')
        if any(controls[0].get(field) for field in ('_N$normalSprite', '_N$pressedSprite', '_N$hoverSprite',
                                                   '_N$disabledSprite', 'pressedSprite', 'hoverSprite')):
            raise ValueError(f'{button_name}: already has state sprites')
        if any(image.get(attr) != target.get(attr) for attr in ('_trs', '_skewX', '_skewY', '_eulerAngles')):
            raise ValueError(f'{image_name}: background has a distinct transform')
        allowed_image = {'._WndType', '._Parent', 'Left', 'Top', 'Width', 'Height', 'Image', 'Frame', 'ImageType', 'Alpha', 'LockShowAndHide'}
        if set(audit['sections'][image_name]) - allowed_image:
            raise ValueError(f'{image_name}: unclassified image behavior prevents merging')
        for attr in ('_contentSize', '_anchorPoint', '_opacity', '_color', '_active'):
            if image[attr] != target[attr]: raise ValueError(f'{image_name}: distinct {attr}')
        sprites = [r['__id__'] for r in image['_components'] if objects[r['__id__']]['__type__'] == 'cc.Sprite']
        if len(sprites) != 1 or len(image['_components']) != 1:
            raise ValueError(f'{image_name}: expected exactly one Sprite')
        sprite_id = sprites[0]
        for ref in target['_components']:
            old_id = ref['__id__']; old = objects[old_id]
            if old['__type__'] != 'cc.Sprite' or old.get('_spriteFrame') is not None:
                raise ValueError(f'{button_name}: already has a background')
            if any(old_id in _walk_refs(o) for i, o in enumerate(objects) if i != target_id and i not in removed):
                raise ValueError(f'{button_name}: existing Sprite is referenced')
            removed.add(old_id)
        # The source Sprite keeps its settings and its drawing order on the Target.
        objects[sprite_id]['node'] = target_ref
        structural_only(image_id)
        target['_components'] = [{'__id__': sprite_id}]
        button['_children'].remove(target_ref)
        image_index = button['_children'].index({'__id__': image_id})
        button['_children'][image_index] = target_ref
        discard(image_id)
        bindings[image_name] = {'kind': 'button_background', 'target': button_name, 'renderNode': target['_name'],
                                'component': 'cc.Sprite', 'runtimeAlias': False}
        changes.append({'operation': 'merge_button_background', 'source': image_name, 'target': button_name,
                        'renderNode': target['_name'], 'reason': operation['reason']})
    for operation in decisions.get('buttonLabels', []):
        button_name, label_name = operation['button'], operation['label']
        if button_name not in source_ids or label_name not in source_ids: raise ValueError('unknown button label binding')
        button_id, label_id = source_ids[button_name], source_ids[label_name]
        if button_id in removed or label_id in removed: raise ValueError('button or label was removed')
        label = objects[label_id]
        if audit['sections'][button_name].get('._WndType') != 'WndButton' or audit['sections'][label_name].get('._WndType') != 'Text':
            raise ValueError('buttonLabels requires WndButton and Text')
        if label.get('_parent') != {'__id__': button_id}: raise ValueError('label must be a direct child after folding')
        # Creator 2.x keeps one render component per Node. A background and Label need separate render Nodes.
        bindings[label_name] = {'kind': 'button_label_property', 'target': button_name,
            'renderNode': label_name, 'renderNodeRequired': True,
            'properties': audit['sections'][label_name], 'runtimeAlias': False}
        changes.append({'operation': 'bind_button_label_property', 'source': label_name, 'target': button_name,
                        'nodeRetained': True, 'reason': operation.get('reason', 'separate text renderer required')})
    keep = [i for i in range(len(objects)) if i not in removed]
    remap = {old: new for new, old in enumerate(keep)}
    def rewrite(value):
        if isinstance(value, dict):
            if '__id__' in value:
                if value['__id__'] not in remap: raise ValueError('simplification left a reference to a removed object')
                return {'__id__': remap[value['__id__']]}
            return {k: rewrite(v) for k, v in value.items()}
        if isinstance(value, list): return [rewrite(v) for v in value]
        return value
    return [rewrite(objects[i]) for i in keep], changes, bindings


def logical_identity(namespace: str, source_ini: Path, client_root: Path) -> str:
    if not namespace.strip():raise ValueError('identity namespace must not be empty')
    return namespace+'/'+source_ini.resolve().relative_to(client_root.resolve()).as_posix().casefold()


def node_file_id(identity, key):
    return base64.b64encode(uuid.uuid5(uuid.NAMESPACE_URL, identity + '/' + key).bytes).decode().rstrip('=')


def symbolic_plan(objects: list[dict], identity: str) -> dict:
    from urllib.parse import quote
    keys = {0: 'prefab'}
    for i,obj in enumerate(objects):
        if obj.get('__type__')=='cc.Node':keys[i]=logical_node_key(objects, i)
    occurrences={}
    for i,obj in enumerate(objects):
        typ=obj.get('__type__')
        if typ not in {'cc.Node','cc.Prefab','cc.PrefabInfo'}:
            owner=keys[obj['node']['__id__']];pair=(owner,typ)
            ordinal=occurrences.get(pair,0);occurrences[pair]=ordinal+1
            keys[i]='c/'+owner+'/'+quote(typ,safe='')+'/'+str(ordinal)
    if len(set(keys.values()))!=len(keys):raise ValueError('duplicate logical node/component identity')
    def refs(value):
        if isinstance(value, dict):
            if '__id__' in value:
                if value['__id__'] not in keys: raise ValueError('unexpected reference to PrefabInfo')
                return {'$ref': keys[value['__id__']]}
            return {k: refs(v) for k, v in value.items()}
        if isinstance(value, list): return [refs(v) for v in value]
        return value
    nodes, components = [], []
    for i, obj in enumerate(objects):
        typ = obj.get('__type__')
        if typ == 'cc.Node':
            file_id = node_file_id(identity, keys[i])
            nodes.append({'key': keys[i], 'name': obj['_name'],
                'parent': keys[obj['_parent']['__id__']] if obj['_parent'] else None, 'fileId': file_id,
                'attrs': refs({k: v for k, v in obj.items() if k not in {'__type__', '_name', '_parent', '_children', '_components', '_prefab','_migrationOrigin'}})})
        elif typ not in {'cc.Prefab', 'cc.PrefabInfo'}:
            components.append({'key': keys[i], 'type': typ, 'node': keys[obj['node']['__id__']],
                               'attrs': refs({k: v for k, v in obj.items() if k not in {'__type__', 'node'}})})
    # Preserve explicit sibling order after folding, independent of original object indices.
    by_key = {n['key']: n for n in nodes}; ordered = []
    def visit(i):
        ordered.append(by_key[keys[i]])
        for ref in objects[i]['_children']: visit(ref['__id__'])
    root_id = objects[0]['data']['__id__']; visit(root_id)
    return {'kind': 'prefab-create-plan', 'root': keys[root_id], 'nodes': ordered, 'components': components,
            'assetUuid': str(uuid.uuid5(uuid.NAMESPACE_URL, identity + '/prefab'))}


def validate_localization_tables(graph):
    names = {node['key']: node['name'] for node in graph.get('nodes', [])}
    tables = {}
    for component in graph.get('components', []):
        attrs = component['attrs']
        if attrs.get('_enabled') is False:
            continue
        if component['type'] == 'cc.Localization' and attrs.get('key'):
            table = attrs.get('tablePath')
        elif (component['type'] in {'cc.Button', 'cc.Toggle'} and attrs.get('buttonTipsEnabled') and
              attrs.get('buttonTipsKey')):
            table = (attrs.get('buttonTipsTable') or '').strip()
        else:
            continue
        if table:
            tables.setdefault(table, []).append(names[component['node']])
    if len(tables) > 5:
        details = '；'.join(f'{table}（{", ".join(nodes)}）' for table, nodes in tables.items())
        raise ValueError(f'单个预制最多使用 5 张字符串表，当前 {len(tables)} 张：{details}')
    return tables


class InputChangedError(ValueError):
    def __init__(self, path: Path):
        self.path = path
        super().__init__(f'input changed since plan/audit: {path}')


def check_snapshot(snapshot: list[dict]) -> None:
    for record in snapshot:
        path = filesystem_path(Path(record['path']))
        if record.get('absent') is True:
            if path.exists() or path.is_symlink():
                raise ValueError(f'input appeared since plan/audit: {path}')
            continue
        if not path.is_file() or sha256(path) != record['sha256']:
            raise InputChangedError(Path(record['path']))


def execute_plan(plan: dict, output: Path, report_path: Path, *, dry_run=False,
                 report_store: ReportStore | None = None, progress=None) -> dict:
    if plan.get('kind') != 'ini-migration-plan': raise ValueError('invalid migration plan kind')
    if plan.get('runtimeAssets'):
        raise ValueError('Custom runtime components are disabled; regenerate this legacy script-bearing plan')
    if plan.get('animationAssets'):
        raise ValueError('旧计划包含生成的动画片段，请重新生成转换计划以绑定目标工程动画。')
    graph_plan = plan.get('graphPlan', {})
    unknown = sorted({str(c.get('type', '')) for c in graph_plan.get('components', [])
                      if c.get('type') not in EXISTING_COMPONENT_TYPES})
    if unknown:
        raise ValueError('Only existing target components are allowed; regenerate plan: ' + ', '.join(unknown))
    from .lua_bind import LUA_VALUE_TYPES
    if any(v.get('type') not in LUA_VALUE_TYPES for v in graph_plan.get('objects', [])):
        raise ValueError('Only native LuaBind value objects are allowed; regenerate plan')
    check_snapshot(plan['inputs'])
    check_snapshot(plan.get('resources', []))
    validate_localization_tables(plan['graphPlan'])
    checked_tools = verify_tools()
    if not checked_tools['ok']: raise ValueError('bundled tool hash mismatch')
    if plan['toolHashes'] != {r['path']: r['actual'] for r in checked_tools['files']}:
        raise ValueError('tool snapshot changed since plan')
    output = output.resolve()
    if output.exists() or output.with_suffix('.prefab.meta').exists(): raise FileExistsError(output)
    protected = {Path(r['path']).resolve() for r in plan['inputs'] + plan.get('resources', [])}
    if report_path.resolve() in protected | {output, output.with_suffix('.prefab.meta')}: raise ValueError('report path conflicts with output or source')
    if report_path.suffix.lower() != '.json': raise ValueError('report must use .json')
    if not dry_run and progress:
        for warning in plan['warnings']:
            if warning['code'] == 'animation_clip_missing':
                detail = warning.get('detail')
                if detail:
                    progress(f"节点 {warning['node']} 无法生成动画片段，保留静态画面。{detail}")
                else:
                    progress(f"节点 {warning['node']} 未找到可用的动画片段，保留静态画面。")
    if not dry_run: output.parent.mkdir(parents=True, exist_ok=True)
    args = ['create', str(output), '--plan', '-', '--force', '--allow-unknown']
    if dry_run: args.append('--dry-run')
    from .animation_generation import create_clip_files
    generated_clips = plan.get('generatedAnimationClips', {})
    with create_clip_files(generated_clips, output, dry_run):
        result = call_json('prefab_tool', *args, request=plan['graphPlan'])
    if not dry_run and progress:
        for name, spec in generated_clips.items():
            progress(f"节点 {name} 已生成动画片段 {spec['asset']}")
    validation_error = None
    try:
        validation = {'status': 'not_computed'} if dry_run else call_json('prefab_tool', 'validate', str(output), '--force')
    except RuntimeError as exc:
        validation_error = str(exc)
        validation = {'ok': False, 'error': validation_error}
    warnings = list(plan['warnings'])
    refresh = {'status': 'not_computed'}
    refresh_error = None
    if not dry_run and validation_error is None:
        from .validation import inspect_layout_refresh
        try:
            refresh = inspect_layout_refresh(output, plan['graphPlan'], layout=plan.get('layoutContract'),
                                             target_project=plan.get('targetProject'))
        except (RuntimeError, OSError, ValueError) as exc:
            refresh_error = str(exc)
            refresh = {'status': 'failed', 'error': refresh_error}
        for row in refresh.get('textRowGaps', []):
            if any(side and (side['bottomOverflow'] > 0 or side['textGap'] < 0)
                   for side in (row['source'], row['afterRefresh'])):
                warnings.append({'code': 'text_row_overflow', 'node': row['text'], **row})
                refresh['status'] = 'needs_review'
        if refresh.get('differences'):
            warnings.append({'code': 'layout_refresh_changes_geometry', 'count': len(refresh['differences']),
                             'reason': 'See layoutRefresh for node-level position and size changes'})
        if refresh.get('customComponentsNotExecuted'):
            warnings.append({'code': 'runtime_components_require_validation',
                'count': len(refresh['customComponentsNotExecuted']),
                'reason': 'prefab_render does not execute generated JavaScript components; Creator runtime verification is required'})
    report = {'ok': validation_error is None and refresh_error is None, 'kind': 'ini-migration-result', 'output': str(output), 'dryRun': dry_run,
        'layoutRefresh': refresh, 'localizationTables': plan.get('localizationTables', {}),
        'generation': result, 'validation': validation, 'simplifications': plan['simplifications'],
        'pageDefaults': plan.get('pageDefaults', []), 'bindings': plan['bindings'], 'positioning': plan.get('positioning', {}), 'layoutContract':plan.get('layoutContract'), 'visualBindings':plan.get('visualBindings',{}), 'controlProperties': plan.get('controlProperties', {}), 'warnings': warnings, 'adapterContract': plan['adapterContract'],
        'stages': {'generation': 'checked' if dry_run else 'success',
                   'structuralValidation': 'not_computed' if dry_run else ('failed' if validation_error else 'success'),
                   'layoutRefresh': refresh['status'],
                   'runtimeValidation': 'not_computed'},
        'status': 'failed' if validation_error or refresh_error else ('needs_review' if warnings or plan['adapterContract']['required'] else 'static_generated')}
    if refresh_error: report['error'] = 'Layout refresh validation failed: ' + refresh_error
    if not dry_run: write_report(report_path, report, store=report_store)
    return report
