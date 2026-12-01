from ui_dependency_tool.scanner import scan


def test_finite_open_paths_bind_alias_and_isolate_initialization(tmp_path):
    default = tmp_path / 'client/ui/Config/Default'
    default.mkdir(parents=True)
    for name in ('Compact', 'Full'):
        (default / (name + '.ini')).write_text(f'''[{name}]
._WndType=WndFrame
._Parent=Normal
[List_{name}]
._WndType=Handle
._Parent={name}
[Row]
._WndType=Handle
''', encoding='utf-8')
    (default / 'Compact.lua').write_text('''module("Shared", ExportExternalLib)
local current
function Open(large)
    local path = large and "Full.ini" or "Compact.ini"
    return Wnd.OpenWindow(path, "Shared")
end
function OnFrameCreate()
    current = this
end
function OnFrameShow()
    current:Lookup("", ""):AppendItemFromIni("Compact.ini", "Row")
end
''', encoding='utf-8')
    report, _ = scan(default)
    row, = report['records']
    assert row['status'] == 'resolved'
    assert {(r['host_ini'].rsplit('/', 1)[-1], r['host_path']) for r in row['relations']} == {
        ('Compact.ini', 'Shared/List_Compact'), ('Full.ini', 'Shared/List_Full'),
    }
    assert all(any(e['file'].endswith('.lua') and e['line'] == 5 for e in r['evidence'])
               for r in row['relations'])
