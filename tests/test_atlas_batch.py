import os
import plistlib
import struct

import pytest
from PIL import Image

from ini_to_prefab import atlas_batch as batch
from ini_to_prefab.atlas import SUFFIXES, asset_file
from ini_to_prefab.publication import Publication, digest
from ini_to_prefab.toolkit import write_json


def _make_atlas(source, widths):
    atlas = source / 'Frames.UITex'
    header = struct.pack('<6I32s32s', 0x14955, 4, 4, len(widths), 0, 0, b'Frames.Tga', b'')
    atlas.write_bytes(header + b''.join(struct.pack('<5i', 0, 0, 0, width, 2) for width in widths))
    Image.new('RGBA', (4, 4), (50, 100, 150, 190)).save(source / 'Frames.Tga')
    return atlas


def test_batch_continues_and_mirrors_only_selected_tree(tmp_path, monkeypatch):
    source = tmp_path / '素材'
    output = source / '转换结果'
    for path in ['a/Item.uItEx', 'b/Item.UITex', 'bad.UITex', 'empty.uitex', '转换结果/other.UITex']:
        file = source / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()

    seen = []
    def convert(path, root, target, progress, **_):
        seen.append((path.relative_to(root).as_posix(), target.relative_to(output).as_posix()))
        if path.stem == 'bad':
            raise ValueError('bad frame')
        return path.stem != 'empty'

    monkeypatch.setattr(batch, '_convert_one', convert)
    messages = []
    assert batch.convert_directory(source, output, progress=messages.append) == batch.BatchResult(2, 1, 1)
    assert sorted(seen) == [('a/Item.uItEx', 'a/Item'), ('b/Item.UITex', 'b/Item'),
                            ('bad.UITex', 'bad'), ('empty.uitex', 'empty')]
    assert any('bad.UITex' in message and 'bad frame' in message for message in messages)


def test_no_input_does_not_create_output(tmp_path):
    output = tmp_path / '输出'
    with pytest.raises(ValueError, match='没有 UITex'):
        batch.convert_directory(tmp_path, output)
    assert not output.exists()


def test_failed_replacement_rolls_back_and_batch_retries(tmp_path, monkeypatch):
    source = tmp_path / 'src'
    source.mkdir()
    (source / 'frames.UITex').touch()
    output = tmp_path / 'out'
    output.mkdir()
    base = output / 'frames'
    cut = output / 'Slices/frames/frames_0.png'
    cut.parent.mkdir(parents=True)
    cut.write_bytes(b'old cut')
    for suffix in SUFFIXES:
        asset_file(base, suffix).write_bytes(b'old')

    def stage(path, root, work, existing, *, warn):
        staged = work / 'stage'
        for suffix in SUFFIXES:
            asset_file(staged, suffix).write_bytes(b'new')
        frame = work / cut.name
        frame.write_bytes(b'new cut')
        return staged, [frame]

    real_replace = Publication._replace
    def fail_at_cut(source, target):
        if target == cut and source.read_bytes() == b'new cut':
            real_replace(source, target)
            raise OSError('locked')
        real_replace(source, target)

    monkeypatch.setattr(batch, 'build_atlas', stage)
    monkeypatch.setattr(batch, 'check_texture_links', lambda base: None)
    with monkeypatch.context() as patch:
        patch.setattr(Publication, '_replace', staticmethod(fail_at_cut))
        assert batch.convert_directory(source, output).failed == 1
    assert all(asset_file(base, suffix).read_bytes() == b'old' for suffix in SUFFIXES)
    assert cut.read_bytes() == b'old cut'
    assert batch.convert_directory(source, output).succeeded == 1
    assert all(asset_file(base, suffix).read_bytes() == b'new' for suffix in SUFFIXES)
    assert cut.read_bytes() == b'new cut'


def test_recover_handles_interruption_between_replace_and_journal_update(tmp_path):
    base = tmp_path / 'test'
    target = asset_file(base, '.png')
    work = tmp_path / 'work'
    cut = tmp_path / 'cuts/test/test_0.png'
    cut.parent.mkdir(parents=True)
    cut.write_bytes(b'new cut')
    backup = work / 'backups/0'
    backup.parent.mkdir(parents=True)
    backup.write_bytes(b'old')
    target.write_bytes(b'new')
    write_json(work / 'publication.json', {'status': 'publishing', 'files': [
        {'target': str(cut), 'backup': None, 'before': None, 'after': digest(cut), 'written': False},
        {'target': str(target), 'backup': str(backup), 'before': digest(backup), 'after': digest(target),
         'written': False}]})
    batch._recover(work, [target], cut.parent)
    assert target.read_bytes() == b'old'
    assert not cut.exists()


@pytest.mark.parametrize('atlas,texture,keep_image_root', [
    ('JX3Native/ui/UIAtlas/Event', 'JX3Native/ui/Texture/Event', True),
    ('assets/UIAtlas/Event', 'assets/Texture/Event', True),
    ('export/UIAtlas', 'export/Texture', True),
    ('client/mui/UIAtlas2/dx', 'client/mui/UIAtlas2/dx', False),
    ('export/out', 'export/out/Texture', False),
])
def test_selected_directory_routes_standalone_images(tmp_path, atlas, texture, keep_image_root):
    source = tmp_path / 'client/ui/Image/Login'
    source.mkdir(parents=True)
    Image.new('RGB', (3, 4), 'red').save(source / 'Background.v2.jpeg')
    assert batch.convert_directory(source, tmp_path / atlas) == batch.BatchResult(1, 0, 0)
    folder = tmp_path / texture / ('Login' if keep_image_root else '')
    assert {p.name for p in folder.iterdir()} == {'Background.v2.png', 'Background.v2.png.meta'}
    assert batch.single_image.validate(folder / 'Background.v2')['width'] == 3


def test_companions_are_excluded_before_routing_same_named_atlas_and_image(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    source.mkdir()
    atlas = source / 'Panel.UITex'
    atlas.write_bytes(struct.pack('<IiiiiI32s32s', 0x14955, 2, 2, 0, 0, 0, b'pixels.TGA', b''))
    for name in ('pixels.TGA', 'Panel.Tga', 'Panel.jpg'):
        (source / name).touch()
    seen = {}
    def record(path, root, target, progress, **_):
        seen[path.name] = target.relative_to(tmp_path).as_posix()
        return True
    monkeypatch.setattr(batch, '_convert_one', record)
    assert batch.convert_directory(source, tmp_path / 'UIAtlas/Event') == batch.BatchResult(2, 0, 0)
    assert seen == {'Panel.UITex': 'UIAtlas/Event/Panel', 'Panel.jpg': 'Texture/Event/Panel'}


def test_output_collisions_preserve_all_conflicting_resources_and_continue(tmp_path):
    source = tmp_path / 'input'
    source.mkdir()
    for filename in ['icon.tga', 'icon.png', 'valid.bmp', 'atlas.jpg']:
        Image.new('RGB', (2, 2), 'red').save(source / filename)
    target = tmp_path / 'UIAtlas2/dx'
    target.mkdir(parents=True)
    for name in ('icon.png', 'atlas.plist', 'atlas.png', 'atlas.png.meta'):
        (target / name).write_bytes(b'previous')
    log = []
    assert batch.convert_directory(source, target, progress=log.append) == batch.BatchResult(1, 0, 3)
    assert sum('输出文件名冲突' in line for line in log) == 2
    assert any('已有同名图集' in line for line in log)
    assert {p.read_bytes() for p in target.iterdir() if p.name.startswith(('icon', 'atlas'))} == {b'previous'}
    assert batch.single_image.validate(target / 'valid')['height'] == 2


def test_rescan_excludes_output_directories(tmp_path):
    Image.new('RGBA', (2, 2)).save(tmp_path / 'icon.png')
    target = tmp_path / 'UIAtlas'
    for output in (target, tmp_path / 'Texture', batch.slice_destination_for(target)):
        output.mkdir(exist_ok=True)
        (output / 'ignore.png').write_bytes(b'previous')
    for _ in range(2):
        assert batch.convert_directory(tmp_path, target) == batch.BatchResult(1, 0, 0)


@pytest.mark.parametrize('atlas_directory', [
    'JX3Native/ui/UIAtlas', 'Tools/CocosCreator/project_hd/assets/UIAtlas',
])
def test_hd_atlas_publishes_frames_alongside_creator_assets(tmp_path, atlas_directory):
    client = tmp_path / 'JX3Client'
    source = tmp_path / 'client/ui/Image/Panel'
    source.mkdir(parents=True)
    _make_atlas(source, (3, 0))
    Image.new('RGB', (2, 2), 'red').save(source / 'Standalone.jpg')
    target = client / atlas_directory / 'Event'
    cut_directory = client / 'Tools/CocosCreator/project_hd/UIAtlas/Event/Panel/Frames'
    cut_directory.mkdir(parents=True)
    unrelated_png = cut_directory / 'manual.png'
    Image.new('RGBA', (1, 1), 'blue').save(unrelated_png)
    manual_cut = unrelated_png.read_bytes()

    for _ in range(2):
        assert batch.convert_directory(source, target) == batch.BatchResult(2, 0, 0)
        base = target / 'Panel/Frames'
        assert all(asset_file(base, suffix).is_file() for suffix in SUFFIXES)
        frames = plistlib.loads(asset_file(base, '.plist').read_bytes())['frames']
        assert set(frames) == {'Panel_Frames_0.png'}
        assert {p.name for p in cut_directory.iterdir()} == set(frames) | {'manual.png'}
        with Image.open(cut_directory / 'Panel_Frames_0.png') as frame:
            assert frame.size == (3, 2)
            assert frame.getpixel((0, 0)) == (50, 100, 150, 190)
        assert unrelated_png.read_bytes() == manual_cut
        assert (target.parent.with_name('Texture') / 'Event/Panel/Standalone.png').is_file()


@pytest.mark.parametrize('first,second,error', [
    ('Icon', 'icon', "第 0 帧 'Frames_Icon.png' 和第 1 帧 'Frames_icon.png' 仅大小写不同"),
    ('X:icon', 'arrow', 'Windows 非法字符'),
    ('bad\x0bname', 'arrow', 'Windows 非法字符'),
])
def test_unrepresentable_frame_names_fail_without_renaming_or_modifying_outputs(tmp_path, first, second, error):
    source = tmp_path / 'source'
    source.mkdir()
    atlas = _make_atlas(source, (2, 3))
    target = tmp_path / 'out'
    assert batch.convert_directory(source, target) == batch.BatchResult(1, 0, 0)
    prior = {path: path.read_bytes() for path in target.rglob('*') if path.is_file()}

    atlas.with_suffix('.txt').write_text(f'0\t0\t0\t2\t2\t{first}.tga\n1\t0\t0\t3\t2\t{second}.tga\n', encoding='gbk')
    Image.new('RGBA', (2, 2)).save(source / 'image.png')
    log = []
    assert batch.convert_directory(source, target, progress=log.append) == batch.BatchResult(1, 0, 1)
    assert any(error in line for line in log)
    assert {path: path.read_bytes() for path in target.rglob('*') if path.is_file()
            and not path.is_relative_to(target / 'Texture')} == prior


@pytest.mark.skipif(os.name != 'nt', reason='requires case-insensitive Windows file replacement')
def test_overwrite_and_rollback_existing_cut_with_different_case(tmp_path, monkeypatch):
    source = tmp_path / 'source'
    source.mkdir()
    atlas = _make_atlas(source, (0, 2))
    atlas.with_suffix('.txt').write_text('0\t0\t0\t0\t2\tIcon.tga\n1\t0\t0\t2\t2\ticon.tga\n', encoding='gbk')
    target = tmp_path / 'out'
    cut_directory = target / 'Slices/Frames'
    assert batch.convert_directory(source, target) == batch.BatchResult(1, 0, 0)
    cut = cut_directory / 'Frames_icon.png'
    content = cut.read_bytes()
    assert [p.name for p in cut_directory.iterdir()] == [cut.name]
    previous = cut.with_name('Frames_ICON.png')
    cut.rename(cut.with_name('tmp.png')).rename(previous)

    def reject_after_replacement(_):
        assert [p.name for p in cut_directory.iterdir()] == [cut.name]
        raise ValueError('validation failed')

    with monkeypatch.context() as patch:
        patch.setattr(batch, 'check_texture_links', reject_after_replacement)
        log = []
        assert batch.convert_directory(source, target, progress=log.append) == batch.BatchResult(0, 0, 1)
        assert any('validation failed' in line for line in log)
    assert [p.name for p in cut_directory.iterdir()] == [previous.name]
    assert previous.read_bytes() == content
    assert batch.convert_directory(source, target) == batch.BatchResult(1, 0, 0)
    assert [p.name for p in cut_directory.iterdir()] == [cut.name]
    assert cut.read_bytes() == content


@pytest.mark.skipif(os.name != 'nt', reason='requires case-insensitive Windows file replacement')
def test_recover_restores_previous_cut_case_even_when_content_is_identical(tmp_path):
    cut = tmp_path / 'cuts/Frames_icon.png'
    cut.parent.mkdir()
    cut.write_bytes(b'unchanged')
    work = tmp_path / 'work'
    backup = work / 'backups/0'
    backup.parent.mkdir(parents=True)
    backup.write_bytes(cut.read_bytes())
    write_json(work / 'publication.json', {'status': 'publishing', 'files': [
        {'target': str(cut), 'previousFilename': 'Frames_ICON.png', 'backup': str(backup),
         'before': digest(backup), 'after': digest(cut), 'written': False},
    ]})

    batch._recover(work, [], cut.parent)
    assert [p.name for p in cut.parent.iterdir()] == ['Frames_ICON.png']
