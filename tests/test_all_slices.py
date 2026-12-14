import json

import pytest

from ini_to_prefab import all_slices as tool


@pytest.fixture
def atlas(tmp_path, monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'state'))
    root = tmp_path / 'UIAtlas'
    folder = root / '子目录'
    folder.mkdir(parents=True)
    meta = folder / 'a.b.plist.meta'
    game = folder / 'a.b.json'
    sub = dict(width=10, height=2, rawWidth=30, rawHeight=9, uuid='keep', borderLeft=4)
    meta.write_bytes(json.dumps(dict(subMetas={'x.png': sub})).encode())
    rows = [dict(name='a', animates=[]), dict(name='x.png', rect=dict(w=10, h=2), frame=9,
                                              centerRect=dict(x=4, y=0, w=6, h=2, extra=True))]
    game.write_bytes(json.dumps(rows).encode())
    return root, meta, game


def test_all_frames_without_ini_and_safe_repeat(atlas):
    root, meta, game = atlas
    assert not tool.scan(root, recursive=False).files
    assert not tool.scan(root, overwrite=False).target.outputs
    original = meta.read_bytes(), game.read_bytes()
    plan = tool.scan(root)
    assert (meta.read_bytes(), game.read_bytes()) == original
    assert plan.target.changes[0]['after'] == [3, 3, 0, 0]
    assert tool.apply(plan) == 1
    assert tool.apply(plan) == 0
    sub = json.loads(meta.read_bytes())['subMetas']['x.png']
    assert sub['borderLeft'] == sub['borderRight'] == 3
    assert sub['rawWidth'] == 30 and sub['uuid'] == 'keep'
    rows = json.loads(game.read_bytes())
    assert rows[0] == dict(name='a', animates=[])
    assert rows[1]['centerRect'] == dict(x=3, y=0, w=4, h=2, extra=True)
    assert not tool.scan(root).target.outputs
    game.write_bytes(original[1])
    assert set(tool.scan(root).target.outputs) == {game}


def test_mismatch_and_concurrent_edit(atlas):
    root, meta, game = atlas
    plan = tool.scan(root)
    original = meta.read_bytes()
    game.write_bytes(b'[]')
    with pytest.raises(RuntimeError, match='已变化'):
        tool.apply(plan)
    assert meta.read_bytes() == original
    result = tool.scan(root).target
    assert result.warnings and not result.outputs and not result.changes


def test_independent_sprite_and_changed_inventory(atlas):
    root, meta, game = atlas
    plan = tool.scan(root)
    png = root / 'icon.png.meta'
    png.write_bytes(json.dumps(dict(type='sprite', subMetas={'icon': dict(width=11, height=14)})).encode())
    with pytest.raises(ValueError, match='清单'):
        tool.apply(plan)
    single = tool.scan(root, recursive=False)
    assert single.target.changes[0]['after'] == [3, 3, 4, 4]
    assert tool.apply(single) == 1
    assert not tool.scan(root, recursive=False).target.outputs


def test_no_backup_and_resume_partial_write(atlas, tmp_path, monkeypatch):
    root, meta, game = atlas
    plan = tool.scan(root)
    original_meta, original_game = meta.read_bytes(), game.read_bytes()
    replace = tool.os.replace

    def fail_second(source, destination):
        if destination == game:
            raise PermissionError('locked')
        return replace(source, destination)

    with monkeypatch.context() as patch:
        patch.setattr(tool.os, 'replace', fail_second)
        with pytest.raises(RuntimeError, match='已写入 1/2'):
            tool.apply(plan)
    assert meta.read_bytes() != original_meta and game.read_bytes() == original_game
    assert not list(root.rglob('.ui-slice-*'))
    assert not (tmp_path / 'state').exists()
    remaining = tool.scan(root)
    assert set(remaining.target.outputs) == {game}
    logs = []
    assert tool.apply(remaining, log=logs.append) == 1
    assert not any('备份' in line for line in logs)
    assert not (tmp_path / 'state').exists()
    assert not tool.scan(root).target.outputs


def test_multiple_roots_create_meta_once_without_backups(atlas, tmp_path):
    from PIL import Image

    root, meta, game = atlas
    textures = tmp_path / 'Texture'
    textures.mkdir()
    png = textures / 'a.b.png'
    Image.new('RGBA', (17, 20)).save(png)
    created = textures / 'a.b.png.meta'
    plan = tool.scan([textures, root, root, meta.parent])
    report = tool.report(plan)
    assert report['newMetaCount'] == report['singleCount'] == report['atlasCount'] == 1
    assert report['frameCount'] == 2 and not report['warnings']
    assert not created.exists()
    assert tool.apply(plan) == 2
    data = json.loads(created.read_bytes())
    sub = data['subMetas']['a.b']
    assert data['uuid'] == sub['rawTextureUuid']
    assert [sub[k] for k in tool.BORDERS] == [5, 5, 6, 6]
    assert not tool.scan([root, textures]).target.outputs


def test_missing_meta_race_and_bad_directory(atlas, tmp_path):
    from PIL import Image

    root, meta, game = atlas
    png = root / 'icon.png'
    Image.new('RGBA', (9, 6)).save(png)
    with pytest.raises(ValueError, match='不存在'):
        tool.scan([root, tmp_path / 'missing'])
    plan = tool.scan(root)
    original = meta.read_bytes()
    Image.new('RGBA', (30, 30)).save(png)
    with pytest.raises(RuntimeError, match='尺寸'):
        tool.apply(plan)
    created = root / 'icon.png.meta'
    assert not created.exists()
    created.write_bytes(b'other')
    with pytest.raises(ValueError, match='清单'):
        tool.apply(plan)
    assert created.read_bytes() == b'other' and meta.read_bytes() == original


def test_new_meta_created_during_write_is_preserved(atlas, monkeypatch):
    from PIL import Image

    root, meta, game = atlas
    png = root / 'icon.png'
    Image.new('RGBA', (9, 9)).save(png)
    created = root / 'icon.png.meta'
    plan = tool.scan(root, recursive=False)
    write = tool._write_one

    def compete(path, content, expected):
        created.write_bytes(b'external')
        write(path, content, expected)

    monkeypatch.setattr(tool, '_write_one', compete)
    with pytest.raises(RuntimeError, match='已写入 0/1'):
        tool.apply(plan)
    assert created.read_bytes() == b'external'
    assert not list(root.rglob('.ui-slice-*'))
