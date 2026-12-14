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
    with pytest.raises(RuntimeError, match='changed'):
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


def test_progress_failure_rolls_back_both_files(atlas):
    root, meta, game = atlas
    plan = tool.scan(root)
    originals = meta.read_bytes(), game.read_bytes()
    calls = []

    def interrupt(done, total):
        calls.append((done, total))
        if done == 2:
            raise RuntimeError('interrupted')

    with pytest.raises(RuntimeError, match='interrupted'):
        tool.apply_slices(plan.target, progress=interrupt)
    assert calls == [(1, 2), (2, 2)]
    assert (meta.read_bytes(), game.read_bytes()) == originals
    assert not tool.pending_recovery(root)


def test_multiple_roots_create_meta_once_and_rollback(atlas, tmp_path):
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
    original = meta.read_bytes(), game.read_bytes(), png.read_bytes()

    def interrupt(done, total):
        if done == total:
            raise RuntimeError('stop')

    with pytest.raises(RuntimeError, match='stop'):
        tool.apply_slices(plan.target, progress=interrupt)
    assert not created.exists()
    assert (meta.read_bytes(), game.read_bytes(), png.read_bytes()) == original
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


def test_recovery_deletes_only_new_meta_after_interruption(atlas, tmp_path):
    import os
    import subprocess
    import sys
    from PIL import Image

    root, meta, game = atlas
    texture = tmp_path / 'Texture'
    texture.mkdir()
    png = texture / 'test.png'
    Image.new('RGBA', (20, 21)).save(png)
    original = png.read_bytes(), meta.read_bytes(), game.read_bytes()
    code = """
import os, sys
from ini_to_prefab import all_slices as tool
plan = tool.scan(sys.argv[1:])
def stop(done, total):
    if done == total:
        os._exit(77)
tool.apply_slices(plan.target, progress=stop)
"""
    child = subprocess.run([sys.executable, '-c', code, str(texture), str(root)],
                           env=os.environ.copy(), timeout=30)
    assert child.returncode == 77
    created = texture / 'test.png.meta'
    assert created.exists()
    pending = tool.scan([root, texture])
    assert pending.recovery_pending
    assert tool.recover(pending) == 3
    assert not created.exists()
    assert (png.read_bytes(), meta.read_bytes(), game.read_bytes()) == original
