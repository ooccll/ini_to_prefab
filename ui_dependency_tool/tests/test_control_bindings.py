import pytest

from ui_dependency_tool.tests.test_template_data_flow import scan_screen


def test_ordered_control_binding_table_survives_frame_initialization(tmp_path):
    rows = scan_screen(tmp_path, '''Screen = {}
local function Bind(root, names)
    local controls = {}
    for _, name in ipairs(names) do
        local item = root:Lookup(name)
        if not item then return end
        controls[name] = item
    end
    return controls
end
function Screen.OnFrameCreate()
    this.controls = Bind(this:Lookup("", ""), {"Left", "Right"})
    this.ini = "Screen.ini"
end
function Screen.OnFrameShow()
    this.controls.Left:AppendItemFromIni(this.ini, "Full")
    this.controls.Right:AppendItemFromIni(this.ini, "Short")
end
''')
    assert {row['status'] for row in rows.values()} == {'resolved'}
    assert {(r['host_node'], r['target_node']) for row in rows.values() for r in row['relations']} == {
        ('Left', 'Full'), ('Right', 'Short'),
    }


def test_binding_table_keeps_order_and_rejects_mutation_of_iterator_alias(tmp_path):
    rows = scan_screen(tmp_path, '''local root = Station.Lookup("Normal/Screen", "")
local names = {"Left", "Right"}
local controls = {}
for _, name in ipairs(names) do
    controls.latest = root:Lookup(name)
end
controls.latest:AppendItemFromIni("Screen.ini", "Full")
local alias = names
for index, name in ipairs(names) do
    alias[2] = "Left"
    root:Lookup(name):AppendItemFromIni("Screen.ini", "Short")
end
''')
    assert rows[7]['status'] == 'resolved'
    assert {r['host_node'] for r in rows[7]['relations']} == {'Right'}
    assert rows[11]['status'] == 'unresolved'


def test_unknown_field_write_does_not_reuse_initialized_control_table(tmp_path):
    rows = scan_screen(tmp_path, '''Screen = {}
function Screen.OnFrameCreate()
    this.controls = {list = this:Lookup("", "Left")}
end
function Screen.OnFrameShow()
    this.controls = RuntimeControls()
    this.controls.list:AppendItemFromIni("Screen.ini", "Full")
end
function Screen.OnFrameBreathe()
    this.controls.list:AppendItemFromIni("Screen.ini", "Short")
end
''')
    assert rows[7]['status'] == 'unresolved'
    assert rows[10]['status'] == 'resolved'


@pytest.mark.parametrize(('helper', 'call'), [
    ('local function change(t) t[2] = "Left" end', 'change(names)'),
    ('local function change() names[2] = "Left" end', 'change()'),
    ('local function inner() names[2] = "Left" end; local function change() inner() end', 'change()'),
    ('local helper = {}; function helper.change() names[2] = "Left" end', 'helper.change()'),
    ('local helper = {}; function helper.inner() names[2] = "Left" end; function helper.change() helper.inner() end', 'helper.change()'),
    ('local helper = {}; function helper:inner() names[2] = "Left" end; function helper:change() self:inner() end', 'helper:change()'),
    ('local helper = {}; function helper.inner() names[2] = "Left" end', 'ExternalHelper(helper)'),
    ('local function choose() return names end; local alias = {}', 'alias = choose(); alias[2] = "Left"'),
])
def test_iterator_mutation_through_helper_does_not_invent_controls(tmp_path, helper, call):
    rows = scan_screen(tmp_path, f'''local root = Station.Lookup("Normal/Screen", "")
local names = {{"Left", "Right"}}
local controls = {{}}
{helper}
for _, name in ipairs(names) do
    {call}
    controls[name] = root:Lookup(name)
end
controls.Right:AppendItemFromIni("Screen.ini", "Full")
''')
    assert rows[9]['status'] == 'unresolved'


def test_unrelated_sibling_method_does_not_expose_iterator(tmp_path):
    rows = scan_screen(tmp_path, '''local root = Station.Lookup("Normal/Screen", "")
local names = {"Left", "Right"}
local controls = {}
local helper = {}
function helper.unused() return names end
function helper.format(item) item:FormatAllItemPos() end
function helper.clear(item) helper.format(item) end
for _, name in ipairs(names) do
    local item = root:Lookup(name)
    helper.clear(item)
    controls.latest = item
end
controls.latest:AppendItemFromIni("Screen.ini", "Full")
''')
    row, = rows.values()
    assert row['status'] == 'resolved'
    assert {relation['host_node'] for relation in row['relations']} == {'Right'}


@pytest.mark.parametrize('prelude', [
    'local frame = Station.Lookup("Normal/Screen"); local list = frame and frame:Lookup("", "Left")',
    '''local function IsOpened()
        local frame = Station.Lookup("Normal/Screen")
        if frame then return frame end
        return false
    end
    local frame = IsOpened()
    if not frame then return end
    local list = frame:Lookup("", "Left")''',
    '''local frame = Station.Lookup("Normal/Screen")
    if not frame then frame = Wnd.OpenWindow("Screen") end
    local list = frame:Lookup("", "Left")''',
    '''local function GetFrame()
        return Station.Lookup("Normal/Screen") or Station.Lookup("Normal1/Screen")
    end
    local frame = GetFrame()
    if not frame then return end
    local list = frame:Lookup("", "Left")''',
])
def test_optional_frame_guard_preserves_usable_receiver(tmp_path, prelude):
    rows = scan_screen(tmp_path, prelude + '\nlist:AppendItemFromIni("Screen.ini", "Full")\n')
    row, = rows.values()
    assert row['status'] == 'resolved'
    assert {r['host_node'] for r in row['relations']} == {'Left'}
