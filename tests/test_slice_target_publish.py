import os
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from ini_to_prefab.atlas_publication import AtlasMutex
from ini_to_prefab.publication import Publication, digest
from ini_to_prefab.slice_target_publish import apply_slices, pending_recovery, recover_slices


@pytest.fixture
def resources(tmp_path):
    assets = tmp_path / 'assets'
    assets.mkdir()
    originals = {assets / 'Panel.plist.meta': b'old meta', assets / 'Panel.json': b'old json'}
    for path, content in originals.items():
        path.write_bytes(content)
    plan = SimpleNamespace(target_root=assets, allowed_roots=(assets,),
                           outputs={path: b'new ' + value for path, value in originals.items()},
                           expected={path: digest(path) for path in originals})
    return plan, originals, tmp_path / 'state'


def test_changed_competing_path_rejects_entire_plan(resources):
    plan, originals, state = resources
    competing = plan.target_root / 'other.png.meta'
    plan.expected[competing] = None
    competing.write_text('created since scan')
    assert not pending_recovery(plan.target_root, state_root=state)
    assert not state.exists()
    with pytest.raises(RuntimeError, match='changed'):
        apply_slices(plan, state_root=state)
    assert {p: p.read_bytes() for p in originals} == originals
    assert not pending_recovery(plan.target_root, state_root=state)


@pytest.mark.skipif(os.name != 'nt', reason='Cross-tool Windows named mutex')
def test_resource_mutex_blocks_overlapping_output_from_different_root(resources):
    plan, originals, state = resources
    locked, release = Event(), Event()
    def hold_resource():
        with AtlasMutex(next(iter(originals))):
            locked.set()
            release.wait(10)
    holder = Thread(target=hold_resource)
    holder.start()
    try:
        assert locked.wait(3)
        with pytest.raises(RuntimeError, match='Another tool'):
            apply_slices(plan, state_root=state)
        assert {p: p.read_bytes() for p in originals} == originals
        assert not pending_recovery(plan.target_root, state_root=state)
    finally:
        release.set()
        holder.join()


def test_publish_failure_rolls_back_prior_replacement(resources, monkeypatch):
    plan, originals, state = resources
    original_replace = Publication._replace
    def fail_on_json(source, target):
        if target.suffix == '.json':
            assert (target.parent / 'Panel.plist.meta').read_bytes() == b'new old meta'
            raise OSError('injected')
        original_replace(source, target)
    monkeypatch.setattr(Publication, '_replace', staticmethod(fail_on_json))
    with pytest.raises(OSError, match='injected'):
        apply_slices(plan, state_root=state)
    assert {p: p.read_bytes() for p in originals} == originals
    assert not list(state.iterdir())


@pytest.fixture
def interrupted(resources):
    plan, originals, state = resources
    program = """
import os, sys
from pathlib import Path
from types import SimpleNamespace
from ini_to_prefab.publication import Publication, digest
from ini_to_prefab.slice_target_publish import apply_slices
root, state = map(Path, sys.argv[1:])
paths = [root / 'Panel.plist.meta', root / 'Panel.json']
plan = SimpleNamespace(target_root=root, allowed_roots=(root,), expected={p: digest(p) for p in paths},
                       outputs={p: b'new ' + p.read_bytes() for p in paths})
replace = Publication._replace
def crash(source, target):
    replace(source, target)
    os._exit(73)
Publication._replace = staticmethod(crash)
apply_slices(plan, state_root=state)
"""
    child = subprocess.run([sys.executable, '-B', '-c', program, str(plan.target_root), str(state)],
                           cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=20)
    assert child.returncode == 73, child.stderr
    assert (plan.target_root / 'Panel.plist.meta').read_bytes() == b'new old meta'
    assert (plan.target_root / 'Panel.json').read_bytes() == b'old json'
    assert pending_recovery(plan.target_root, state_root=state)
    return plan, originals, state


def test_killed_process_recovers_and_can_publish_again(interrupted):
    plan, originals, state = interrupted
    unrelated = state / 'another-job'
    unrelated.mkdir()
    (unrelated / 'keep').touch()
    assert recover_slices(plan.target_root, plan.allowed_roots, state_root=state) == 1
    assert {p: p.read_bytes() for p in originals} == originals
    assert not pending_recovery(plan.target_root, state_root=state)
    assert all(row['changed'] for row in apply_slices(plan, state_root=state))
    assert {p: p.read_bytes() for p in originals} == plan.outputs
    assert (unrelated / 'keep').is_file()


def test_recovery_preserves_external_edits_and_rejects_unauthorized_targets(interrupted, tmp_path):
    plan, originals, state = interrupted
    meta = next(iter(originals))
    with pytest.raises(ValueError, match='授权目录'):
        recover_slices(plan.target_root, (tmp_path / 'other',), state_root=state)
    meta.write_bytes(b'external work')
    with pytest.raises(RuntimeError, match='其他程序修改'):
        recover_slices(plan.target_root, plan.allowed_roots, state_root=state)
    assert meta.read_bytes() == b'external work'
    assert pending_recovery(plan.target_root, state_root=state)
