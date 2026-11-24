import json
import os
import shutil
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

import ini_to_prefab.atlas_publication as atlas_publication
from ini_to_prefab.atlas_publication import AtlasMutex, AtlasPublication, atlas_mutex_name, validate_game_index
from ini_to_prefab.publication import Publication
from ini_to_prefab.toolkit import read_json, sha256


def fixture(tmp_path, *, hd=False):
    work = tmp_path / 'work'
    work.mkdir()
    client = tmp_path / '中文工程/client'
    project = tmp_path / '中文工程/tools/CocosCreator/project'
    game_root = tmp_path / 'HD/JX3Native/ui' if hd else client / 'mui'
    atlas_root = game_root / ('UIAtlas' if hd else 'UIAtlas2')
    directory = project / 'Tools/SpriteNameToFile'
    directory.mkdir(parents=True)
    (directory / 'SpriteNameToFile.exe').write_bytes(b'fake executable')
    scans = [game_root / name for name in ('UIAtlas', 'UIAtlas2', 'Resource')]
    for scan in scans:
        scan.mkdir(parents=True)
    output = game_root / 'Lua/Tab'
    output.mkdir(parents=True)
    config = directory / 'SpriteNameToFile.ini'
    config.write_text('\n'.join(os.path.relpath(p, directory) for p in [output, *scans]) + '\n', encoding='utf-8')
    pub = Publication(work, tmp_path / 'journals', [game_root, project / 'assets'])
    job = AtlasPublication(client, project, work, pub, game_atlas_root=atlas_root if hd else None)
    return pub, job, scans


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding='utf-8')
    return path


def stage_atlas(pub, job, frames=('UIAtlas2_dx_测试_0000.png',), *, relative='dx/测试'):
    base = job.game_atlas_root / relative
    source = write(job.work / 'atlas.json', json.dumps([{'name': name} for name in frames], ensure_ascii=False))
    pub.add(source, Path(str(base) + '.json'))
    job.register_atlas(base, source)
    job.stage_index()
    return base


def fake_generator(monkeypatch, job, *, malformed=False, wrong_mapping=False, absolute_paths=False):
    def run(args, *, cwd, capture_output, timeout, **kwargs):
        assert args == [str(job.executable)] and timeout == 120 and capture_output
        lines = (cwd / 'SpriteNameToFile.ini').read_text(encoding='utf-8').splitlines()
        assert lines[1:] == [p.as_posix() if p is not None else '' for p in job.scan_directories]
        assert all('\\' not in line for line in lines)
        files, sprites = [], []
        count = 0
        for scan in lines[1:]:
            if not scan:
                continue
            for path in sorted(Path(scan).rglob('*.json')):
                count += 1
                indexed_path = path if absolute_paths else path.relative_to(job.game_root)
                files.append(f'[{count}] = "{indexed_path.as_posix()}",')
                for frame in json.loads(path.read_text(encoding='utf-8')):
                    sprites.append(f'[{json.dumps(frame["name"], ensure_ascii=False)}] = {count},')
        text = 'UISpriteNameToFileTab = {\ntbFileList = {\n' + '\n'.join(files) + '\n},\ntbSpriteNameToFileMap = {\n' + '\n'.join(sprites) + '\n},\n}\n'
        if malformed:
            text = 'broken Lua'
        if wrong_mapping:
            text = text.replace('UIAtlas2/dx/测试.json', 'Resource/wrong.json')
        output = Path(lines[0]) / 'UISpriteNameToFileTab.lua'
        write(output, text)
        return SimpleNamespace(returncode=0, stdout=b'', stderr=b'')
    monkeypatch.setattr(atlas_publication.subprocess, 'run', run)


def test_generated_index_uses_installed_config_full_scan_and_runs_before_prefab(tmp_path, monkeypatch):
    pub, job, scans = fixture(tmp_path)
    original_config = job.config.read_bytes()
    write(scans[0] / 'old.json', '[{"name":"old-frame"}]')
    write(scans[2] / 'more.json', '[{"name":"unrelated-resource"}]')
    base = stage_atlas(pub, job)
    prefab = job.project / 'assets/Prefab/Panel.prefab'
    pub.add(write(job.work / 'Panel.prefab', 'prefab'), prefab)
    fake_generator(monkeypatch, job)
    replace = pub._replace
    order = []
    def observed(source, target):
        if target == job.index_output:
            assert Path(str(base) + '.json').is_file() and not prefab.exists()
        if target == prefab:
            assert job.index_output.is_file()
        order.append(target)
        replace(source, target)
    monkeypatch.setattr(pub, '_replace', observed)
    result = pub.commit(lambda: None)
    assert order[-1] == prefab
    text = job.index_output.read_text(encoding='utf-8')
    assert 'old-frame' in text and 'unrelated-resource' in text
    assert job.config.read_bytes() == original_config
    record = next(entry for entry in result if entry['target'] == str(job.index_output))
    assert record['after'] == sha256(job.index_output)
    assert read_json(pub.journal)['status'] == 'committed'
    assert next(e for e in read_json(pub.journal)['files'] if e['target'] == str(job.index_output))['written']


@pytest.mark.parametrize('absolute_paths', [False, True])
def test_hd_index_uses_game_root_independent_of_source_client(tmp_path, monkeypatch, absolute_paths):
    pub, job, scans = fixture(tmp_path, hd=True)
    config = job.config.read_bytes()
    write(scans[2] / 'Old.json', '[{"name":"old-resource"}]')
    stage_atlas(pub, job, ('legacy_0000.tga',), relative='Login/测试')
    fake_generator(monkeypatch, job, absolute_paths=absolute_paths)
    pub.commit(lambda: None)
    text = job.index_output.read_text(encoding='utf-8')
    assert 'UIAtlas/Login/测试.json' in text and 'old-resource' in text
    assert job.game_root.as_posix() not in text
    assert not (job.client / 'mui').exists() and job.config.read_bytes() == config


@pytest.mark.parametrize('failure', ['process', 'missing', 'malformed', 'mapping', 'validation', 'replace'])
def test_failed_index_generation_or_publication_rolls_back_complete_group(tmp_path, monkeypatch, failure):
    pub, job, _ = fixture(tmp_path)
    base = stage_atlas(pub, job)
    target = Path(str(base) + '.json')
    # add() captured absence; prepare an existing payload in a fresh registration.
    write(target, '[{"name":"old"}]')
    pub.expected[target.resolve()] = sha256(target)
    write(job.index_output, 'old index')
    pub.expected[job.index_output] = sha256(job.index_output)
    fake_generator(monkeypatch, job, malformed=failure == 'malformed', wrong_mapping=failure == 'mapping')
    if failure == 'process':
        monkeypatch.setattr(atlas_publication.subprocess, 'run', lambda *a, **k: SimpleNamespace(returncode=1, stdout=b'error', stderr=b''))
    if failure == 'missing':
        monkeypatch.setattr(atlas_publication.subprocess, 'run', lambda *a, **k: SimpleNamespace(returncode=0, stdout=b'', stderr=b''))
    if failure == 'replace':
        replace = pub._replace
        def broken(source, dest):
            replace(source, dest)
            if dest == job.index_output and source.parent.name == 'output':
                raise OSError('failure after atomic replace')
        monkeypatch.setattr(pub, '_replace', broken)
    prefab = job.project / 'assets/Prefab/Panel.prefab'
    pub.add(write(job.work / 'prefab', 'new prefab'), prefab)
    def validate():
        if failure == 'validation':
            raise ValueError('validation failed')
    with pytest.raises((RuntimeError, ValueError, FileNotFoundError, OSError)):
        pub.commit(validate)
    assert target.read_text(encoding='utf-8') == '[{"name":"old"}]'
    assert job.index_output.read_text(encoding='utf-8') == 'old index'
    assert not prefab.exists()
    assert read_json(pub.journal)['status'] == 'rolled_back'


def test_config_and_executable_changes_are_detected_before_resources_are_written(tmp_path):
    pub, job, _ = fixture(tmp_path)
    base = stage_atlas(pub, job)
    job.config.write_text('changed elsewhere', encoding='utf-8')
    with pytest.raises(RuntimeError, match='changed'):
        pub.commit(lambda: None)
    assert not Path(str(base) + '.json').exists()


def test_index_concurrent_edit_during_generator_is_not_overwritten(tmp_path, monkeypatch):
    pub, job, _ = fixture(tmp_path)
    base = stage_atlas(pub, job)
    fake_generator(monkeypatch, job)
    original = atlas_publication.subprocess.run
    def edit(*args, **kwargs):
        value = original(*args, **kwargs)
        write(job.index_output, 'edited elsewhere')
        return value
    monkeypatch.setattr(atlas_publication.subprocess, 'run', edit)
    with pytest.raises(RuntimeError, match='changed'):
        pub.commit(lambda: None)
    assert job.index_output.read_text(encoding='utf-8') == 'edited elsewhere'
    assert not Path(str(base) + '.json').exists()
    assert read_json(pub.journal)['status'] == 'rolled_back'


def test_preflight_rejects_missing_tool_bad_output_and_unscanned_atlas(tmp_path):
    pub, job, _ = fixture(tmp_path)
    with pytest.raises(ValueError, match='inside'):
        job.register_atlas(tmp_path / 'outside', tmp_path / 'stage.json')
    job.scan_directories = [job.client / 'mui/Resource']
    with pytest.raises(ValueError, match='not scanned'):
        job.register_atlas(job.client / 'mui/UIAtlas2/Atlas', tmp_path / 'stage.json')
    job.executable.unlink()
    with pytest.raises(FileNotFoundError):
        AtlasPublication(job.client, job.project, job.work, pub)
    job.executable.write_bytes(b'fake')
    job.config.write_text(str(tmp_path / 'outside') + '\n' + str(job.client / 'mui/UIAtlas2'), encoding='utf-8')
    with pytest.raises(ValueError, match='Game index output must be inside'):
        AtlasPublication(job.client, job.project, job.work, pub)


@pytest.mark.skipif(os.name != 'nt', reason='Windows named mutex interoperability')
def test_mutex_name_matches_reference_and_locks_cover_generated_producer(tmp_path):
    pub, job, _ = fixture(tmp_path)
    assert atlas_mutex_name(job.index_output).startswith('Local\\PrefabAtlas-')
    errors = []
    def competing():
        try:
            with AtlasMutex(job.index_output):
                errors.append('lock unexpectedly acquired')
        except RuntimeError:
            pass
    def produce():
        worker = threading.Thread(target=competing)
        worker.start()
        worker.join(5)
        assert not worker.is_alive()
        return write(job.work / 'generated', 'payload')
    pub.add_generated(job.index_output, produce)
    pub.commit(lambda: None)
    assert not errors
    with AtlasMutex(job.index_output):
        pass


def test_generated_unchanged_file_keeps_mtime_and_is_recorded(tmp_path):
    pub, job, _ = fixture(tmp_path)
    target = write(job.index_output, 'same')
    source = write(job.work / 'same', 'same')
    pub.add_generated(target, lambda: source)
    before = target.stat().st_mtime_ns
    result = pub.commit(lambda: None)
    assert target.stat().st_mtime_ns == before
    assert result == [{'target': str(target), 'before': sha256(target), 'after': sha256(target), 'changed': False}]


def test_shared_generated_target_blocks_interrupted_publication_across_atlas_roots(tmp_path):
    first = tmp_path / 'first'
    first.mkdir()
    pub = Publication(first, tmp_path / 'journals', [tmp_path / 'atlases/first'])
    index = tmp_path / 'shared/Index.lua'
    pub.add_generated(index, lambda: tmp_path / 'source')
    pub._record('publishing', [])
    second = tmp_path / 'second'
    second.mkdir()
    other = Publication(second, tmp_path / 'journals', [tmp_path / 'atlases/second'])
    with pytest.raises(RuntimeError, match='Interrupted'):
        other.add_generated(index, lambda: tmp_path / 'source')


def test_real_original_index_executable_in_isolated_chinese_project(tmp_path):
    real = Path('G:/HD/sword3-products/tools/CocosCreator/project/Tools/SpriteNameToFile/SpriteNameToFile.exe')
    if os.name != 'nt' or not real.is_file():
        pytest.skip('installed production index tool unavailable')
    pub, job, scans = fixture(tmp_path)
    shutil.copyfile(real, job.executable)
    pub.expected[job.executable] = sha256(job.executable)
    write(scans[0] / 'Old.json', '[{"name":"old-frame"}]')
    stage_atlas(pub, job)
    config = job.config.read_bytes()
    pub.commit(lambda: None)
    validate_game_index(job.index_output, job.atlases, job.game_root)
    assert 'old-frame' in job.index_output.read_text(encoding='utf-8')
    assert job.config.read_bytes() == config
