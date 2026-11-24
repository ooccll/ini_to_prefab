import pytest

from ini_to_prefab import atlas_batch as batch
from ini_to_prefab.atlas import SUFFIXES, asset_file
from ini_to_prefab.publication import Publication, digest
from ini_to_prefab.toolkit import write_json


def test_batch_continues_and_mirrors_only_selected_tree(tmp_path, monkeypatch):
    source = tmp_path / '素材'
    output = source / '转换结果'
    for path in ['a/Item.uItEx', 'b/Item.UITex', 'bad.UITex', 'empty.uitex', '转换结果/other.UITex']:
        file = source / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()

    seen = []
    def convert(path, root, target, progress):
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
    for suffix in SUFFIXES:
        asset_file(base, suffix).write_bytes(b'old')

    def stage(path, root, work, existing, *, warn):
        staged = work / 'stage'
        for suffix in SUFFIXES:
            asset_file(staged, suffix).write_bytes(b'new')
        return staged

    real_replace = Publication._replace
    def fail_at_json(source, target):
        if target.suffix == '.json' and source.read_bytes() == b'new':
            raise OSError('locked')
        real_replace(source, target)

    monkeypatch.setattr(batch, 'build_atlas', stage)
    monkeypatch.setattr(batch, 'check_texture_links', lambda base: None)
    with monkeypatch.context() as patch:
        patch.setattr(Publication, '_replace', staticmethod(fail_at_json))
        assert batch.convert_directory(source, output).failed == 1
    assert all(asset_file(base, suffix).read_bytes() == b'old' for suffix in SUFFIXES)
    assert batch.convert_directory(source, output).succeeded == 1
    assert all(asset_file(base, suffix).read_bytes() == b'new' for suffix in SUFFIXES)


def test_recover_handles_interruption_between_replace_and_journal_update(tmp_path):
    base = tmp_path / 'test'
    target = asset_file(base, '.png')
    work = tmp_path / 'work'
    backup = work / 'backups/0'
    backup.parent.mkdir(parents=True)
    backup.write_bytes(b'old')
    target.write_bytes(b'new')
    write_json(work / 'publication.json', {'status': 'publishing', 'files': [
        {'target': str(target), 'backup': str(backup), 'before': digest(backup), 'after': digest(target),
         'written': False}]})
    batch._recover(work, [target])
    assert target.read_bytes() == b'old'
