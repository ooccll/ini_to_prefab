"""Map the initial rectangular rendering of a KGUI Shadow to a DX Sprite."""
from io import BytesIO
import json
from pathlib import Path
from uuid import UUID

from PIL import Image

from .hd_atlas_fill import verified_atlas_fill


WHITE_ATLAS = Path('UIAtlas/UItimate/UICommon/PanelBg')
WHITE_FRAME = 'UItimate_UICommon_PanelBg_maobolitongyong.png'
BLACK_TEXTURE = Path('Texture/UItimate/UIMask/Null_Black.png')


def prepare_shadow_fill(hd, manifest, section_sets):
    if not any(cfg.get('._WndType') == 'Shadow' for sections in section_sets for cfg in sections.values()):
        return
    white = verified_atlas_fill(hd, manifest, WHITE_ATLAS, WHITE_FRAME, transparent=False)
    if white:
        manifest['shadowWhiteFrame'] = white
        return
    project_asset = hd.project / 'assets' / BLACK_TEXTURE
    staged = Path(manifest['assetsRoot']) / BLACK_TEXTURE if manifest.get('assetsRoot') else None
    texture = staged if staged is not None and staged.is_file() else project_asset
    meta = texture.with_suffix('.png.meta')
    if not texture.is_file() or not meta.is_file():
        return
    try:
        files = hd.read_inputs((texture, meta))
        record = json.loads(files[meta.resolve()].decode('utf-8-sig'))
        frame = record['subMetas'][texture.stem]
        sprite_uuid = str(UUID(frame['uuid']))
        texture_uuid = str(UUID(record['uuid']))
        with Image.open(BytesIO(files[texture.resolve()])) as image:
            width, height = image.size
            if image.convert('RGBA').getextrema() != ((0, 0), (0, 0), (0, 0), (255, 255)):
                return
        if (record.get('type') != 'sprite' or (record.get('width'), record.get('height')) != (width, height)
                or frame.get('importer') != 'sprite-frame' or frame.get('rawTextureUuid') != texture_uuid
                or any(frame.get(key) != value for key, value in
                       dict(width=width, height=height, rawWidth=width, rawHeight=height, trimX=0, trimY=0,
                            offsetX=0, offsetY=0, rotated=False).items())):
            return
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        return
    manifest['shadowBlackFrame'] = {'uuid': sprite_uuid, 'asset': BLACK_TEXTURE.as_posix()}


def shadow_sprite(builder, name, node_id, cfg):
    from .core import _color, _int

    source = {key: cfg[key] for key in ('ShadowColor', 'Alpha') if key in cfg}
    color_name = cfg.get('ShadowColor', '').casefold()
    if color_name and color_name != 'black' and color_name not in builder.colors:
        builder.report['warnings'].append({
            'code': 'shadow_color_default_black', 'node': name, 'source': source,
            'reason': '未在源颜色表核实阴影色名，沿用旧端解码缺省黑色。',
        })
    color = builder.colors.get(color_name, (0, 0, 0))
    # KGUI replaces the alpha byte from the color table and defaults it to 128.
    opacity = _int(cfg.get('Alpha'), 128) & 255
    node = builder.objects[node_id]
    node['_opacity'] = opacity
    node['_color'] = _color(*color, opacity)
    frame = builder.visual_assets.get('shadowWhiteFrame')
    sprite_type = 1  # SLICED, with CUSTOM size from the source node.
    black_frame = builder.visual_assets.get('shadowBlackFrame')
    if frame is None and color == (0, 0, 0) and black_frame:
        frame = black_frame
        sprite_type = 0
        node['_color'] = _color(255, 255, 255, opacity)
        builder.report['warnings'].append({
            'code': 'hd_shadow_black_fallback', 'node': name, 'source': source,
            'reason': '示例白色图集帧缺失或校验失败，使用旧黑图保留初始黑色填充。',
        })
    if frame is None:
        builder.report['warnings'].append({
            'code': 'hd_shadow_unmapped', 'node': name, 'source': source, 'rgb': list(color),
            'reason': '目标工程缺少可用于该颜色的已验证填充帧。',
        })
        return None
    builder.visual_bindings.setdefault(name, {})['shadowFill'] = {
        'source': source, 'rgb': list(color), 'opacity': opacity, 'asset': frame['asset'],
    }
    builder.report['warnings'].append({
        'code': 'hd_shadow_runtime_partial', 'node': name, 'source': source,
        'reason': '初始纯色矩形已映射。旧 Lua 的改色、描线与多边形等绘图操作需由目标脚本承接。',
    })
    return builder.add(builder._sprite_object(node_id, frame, sprite_type))
