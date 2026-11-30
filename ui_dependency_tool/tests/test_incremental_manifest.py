import pytest

from ini_to_prefab.widget_export import load_manifest
from ui_dependency_tool.incremental import merge_scans
from ui_dependency_tool.manifest import build_manifest
from ui_dependency_tool.report import write_json
from ui_dependency_tool.scanner import scan


@pytest.fixture
def client(tmp_path):
    client = tmp_path / 'client'
    default = client / 'ui/Config/Default'
    default.mkdir(parents=True)
    for name in ('Main', 'Other', 'Shared'):
        (default / f'{name}.ini').write_text(
            f'[{name}]\n._WndType=WndFrame\n._Parent=Normal\n[Model]\n._WndType=Handle\n._Parent={name}\n',
            encoding='utf-8',
        )
    return client, default


def test_preserved_widget_uses_original_shared_template_hash(client, tmp_path):
    client, default = client
    main = default / 'Main.ini'
    other = default / 'Other.ini'
    shared = default / 'Shared.ini'
    lua = main.with_suffix('.lua')
    lua.write_text('Station.Lookup("Normal/Main"):AppendItemFromIni("Shared.ini", "Model")', encoding='utf-8')
    old, _ = scan(main)
    with shared.open('a', encoding='utf-8') as file:
        file.write('Width=200\n')
    latest, _ = scan(other)
    snapshots = {f['path']: f['sha256'] for f in old['files']}
    main_key, other_key, shared_key = (p.relative_to(client).as_posix() for p in (main, other, shared))
    data = build_manifest(merge_scans(old, latest))
    manifest = tmp_path / 'manifest.json'
    write_json(manifest, data)

    assert set(data['interfaces']) == {main_key, other_key}
    assert data['interfaces'][main_key]['templates'][0]['node'] == 'Model'
    assert data['interfaces'][main_key]['inputs'][shared_key] == snapshots[shared_key]
    assert load_manifest(manifest, other, client)['templates'] == []
    with pytest.raises(ValueError, match='input changed.*Shared.ini'):
        load_manifest(manifest, main, client)


def test_preserved_interface_without_calls_checks_its_original_script(client, tmp_path):
    client, default = client
    main = default / 'Main.ini'
    lua = main.with_suffix('.lua')
    lua.write_text('-- no calls', encoding='utf-8')
    old, _ = scan(main)
    lua.write_text('Station.Lookup("Normal/Main"):AppendItemFromIni("Shared.ini", "Model")', encoding='utf-8')
    latest, _ = scan(default / 'Other.ini')
    manifest = tmp_path / 'manifest.json'
    write_json(manifest, build_manifest(merge_scans(old, latest)))

    with pytest.raises(ValueError, match='input changed.*Main.lua'):
        load_manifest(manifest, main, client)
