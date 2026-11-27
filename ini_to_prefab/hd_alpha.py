"""Apply KItemImage global opacity only to an isolated drawing node."""
from .node_identity import source_node_ids


def bind_global_alpha(objects, builder, capabilities):
    from .core import _literal_text_flag
    nodes = source_node_ids(objects)
    for name, cfg in builder.sections.items():
        if cfg.get('._WndType') != 'Image' or not _literal_text_flag(cfg.get('CommonAlpha')):
            continue
        binding = {'source': {k: cfg[k] for k in ('CommonAlpha', 'Alpha') if k in cfg}, 'mapped': False}
        builder.visual_bindings.setdefault(name, {})['globalAlpha'] = binding
        try:
            if not capabilities.get('globalAlpha'):
                raise ValueError('目标 Widget 缺少全局透明度导出能力')
            owner = objects[nodes[name]]
            render_id = next((r['__id__'] for r in owner['_children']
                              if objects[r['__id__']].get('_migrationOrigin') ==
                              {'kind': 'internal', 'owner': name, 'role': 'background'}), nodes[name])
            render = objects[render_id]
            types = {objects[r['__id__']]['__type__']: objects[r['__id__']] for r in render['_components']}
            if render['_children'] or 'cc.Sprite' not in types or 'cc.Button' in types:
                raise ValueError('绘图节点未隔离，全局透明度会影响其他控件')
            if not types['cc.Sprite'].get('_spriteFrame'):
                raise ValueError('没有已解析的绘图帧')
            if owner['_opacity'] != 255 and builder.children.get(name):
                raise ValueError('局部透明度还影响其他子节点，无法等价替换')
            # CommonAlpha replaces the image's own Alpha. Keep ancestor opacity intact.
            owner['_opacity'] = owner['_color']['a'] = 255
            widget = types.get('cc.Widget')
            if widget is None:
                widget = {'__type__': 'cc.Widget', 'node': {'__id__': render_id}, '_enabled': True,
                          '_name': '', '_id': '', '_objFlags': 0, '_alignFlags': 0, '_target': None,
                          'alignMode': 1}
                render['_components'].append({'__id__': len(objects)})
                objects.append(widget)
            widget['followGlobalUIAlpha'] = True
            binding.update(mapped=True, targetNode=render['_name'])
        except ValueError as exc:
            binding['reason'] = str(exc)
            builder.report['warnings'].append({'code': 'hd_common_alpha_static', 'node': name, **binding})
