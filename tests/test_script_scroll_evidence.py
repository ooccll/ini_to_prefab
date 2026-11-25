import pytest

from ini_to_prefab.script_scroll_evidence import detect_script_scrolls


def sections():
    return {
        'Panel': {'._WndType': 'WndFrame'},
        'Page': {'._WndType': 'WndPage', '._Parent': 'Panel'},
        'Body': {'._WndType': 'Handle', '._Parent': 'Page', 'PixelScroll': '1'},
        'Rail': {'._WndType': 'WndNewScrollBar', '._Parent': 'Page', 'Type': '1', 'SlideBtn': 'Grip'},
        'Grip': {'._WndType': 'WndButton', '._Parent': 'Rail'},
        'Previous': {'._WndType': 'WndButton', '._Parent': 'Page'},
        'Following': {'._WndType': 'WndButton', '._Parent': 'Page'},
    }


WHEEL = '''function OnItemMouseWheel()
  local target = this:GetName()
  local delta = Station.GetMessageWheelDelta()
  if target == 'Body' then this:GetParent():Lookup('Rail'):ScrollNext(delta) end
  return 1
end'''
MOTION = '''function OnScrollBarPosChanged()
  local target=this:GetName() local offset=this:GetScrollPos()
  local prev,nxt,body
  if target=='Rail' then
    prev=this:GetParent():Lookup('Previous')
    nxt=this:GetParent():Lookup('Following')
    body=this:GetParent():Lookup('', '')
  end
  body:SetItemStartRelPos(0, -offset * 12)
end'''
RANGE = '''function SetLimits(item)
  item:FormatAllItemPos() local w,h=item:GetSize() local aw,ah=item:GetAllItemSize()
  local steps=(ah-h)/12 local name=item:GetName() local owner=item:GetParent()
  if name=='Body' then owner:Lookup('Rail'):SetStepCount(steps) end
end'''
ARROWS = '''function OnLButtonHold() local which=this:GetName()
  if which=='Previous' then this:GetParent():Lookup('Rail'):ScrollPrev(1)
  elseif which=='Following' then this:GetParent():Lookup('Rail'):ScrollNext(1) end
end'''
SOURCE = '\n'.join((WHEEL, MOTION, RANGE, ARROWS))


def detect(config=None, script=SOURCE):
    return detect_script_scrolls(config or sections(), [('Panel.lua', script)])


def test_scoped_callbacks_bind_user_named_sections_and_report_the_actual_pixel_step():
    matches, warnings = detect(script=SOURCE.replace('local steps=', '-- range\nlocal steps='))
    assert not warnings
    assert matches == [{'handle': 'Body', 'track': 'Rail', 'thumb': 'Grip',
                        'decrement': 'Previous', 'increment': 'Following', 'pixelStep': 12,
                        'evidence': {'file': 'Panel.lua', 'rangeFunction': 'SetLimits'}}]


@pytest.mark.parametrize(('before', 'after'), [
    ('OnItemMouseWheel()', 'FakeMouseWheel()'),
    (':ScrollNext(delta)', ':ScrollNext(-delta)'),
    ('Lookup(\'Rail\'):ScrollNext(delta)', 'Lookup(\'Another\'):ScrollNext(delta)'),
    (':GetScrollPos()', ':GetStepCount()'),
    ("this:GetParent():Lookup('', '')", "this:GetRoot():Lookup('', '')"),
    ('-offset * 12', 'offset * 12'),
    ('body:SetItemStartRelPos', 'another:SetItemStartRelPos'),
    ('local steps=(ah-h)/12', 'local steps=(ah-h)/11'),
    ('local steps=(ah-h)/12', 'local steps=(aw-w)/12'),
    ("if name=='Body'", "if name=='Other'"),
    ("if name=='Body'", "if false then end if other=='Body'"),
    ("owner:Lookup('Rail'):SetStepCount", "another:Lookup('Rail'):SetStepCount"),
    ("which=='Previous' then this:GetParent():Lookup('Rail'):ScrollPrev(1)",
     "which=='Previous' then this:GetParent():Lookup('Rail'):ScrollNext(1)"),
    ("if which=='Previous'", "if false then if which=='Previous'"),
    ("elseif which=='Following'", "end if true then elseif false then end if other=='Following'"),
    ('local target=this:GetName() local offset', 'local target=other:GetName() local offset'),
    ('function OnScrollBarPosChanged()', 'local function OnScrollBarPosChanged()'),
])
def test_inconsistent_direction_or_data_flow_stays_static(before, after):
    assert before in SOURCE
    matches, warnings = detect(script=SOURCE.replace(before, after))
    assert not matches and warnings[0]['node'] == 'Body'


@pytest.mark.parametrize('body', [f'--[=[{SOURCE}]=]', f'local text = [==[{SOURCE}]==]',
                                  'if false then\n' + SOURCE + '\nend', SOURCE + '\n' + WHEEL])
def test_commented_quoted_unreachable_or_duplicate_callbacks_do_not_bind(body):
    assert not detect(script=body)[0]


def test_facts_from_different_scripts_are_not_combined():
    candidates = [('Panel.lua', WHEEL + '\n' + ARROWS), ('Other.lua', MOTION + '\n' + RANGE)]
    assert not detect_script_scrolls(sections(), candidates)[0]


def test_unrelated_panels_cannot_supply_an_identical_callback_group():
    config = sections()
    assert not detect_script_scrolls(config, [('Foreign.lua', SOURCE)])[0]
    assert not detect_script_scrolls(config, [('Panel.lua', "module('Foreign')\n" + SOURCE)])[0]
    relevant = ('DifferentFile.lua', "module('Panel', ExportExternalLib)\n" + SOURCE)
    assert detect_script_scrolls(config, [('Foreign.lua', SOURCE), relevant])[0][0]['track'] == 'Rail'
    assert not detect_script_scrolls(config, [('Panel.lua', SOURCE), relevant])[0]


def test_stale_slide_button_is_reported_and_uses_the_only_direct_child():
    config = sections()
    config['Rail']['SlideBtn'] = 'OldName'
    matches, warnings = detect(config)
    assert matches[0]['thumb'] == 'Grip'
    assert warnings[0]['code'] == 'script_scroll_slidebtn_mismatch'
    assert 'OldName' in warnings[0]['reason'] and 'Grip' in warnings[0]['reason']


@pytest.mark.parametrize('extra', ['Body', 'Rail', 'Grip'])
def test_ambiguous_sibling_content_tracks_and_thumbs_do_not_bind(extra):
    config = sections()
    config['Other'] = config[extra].copy()
    matches, warnings = detect(config)
    assert not matches and 'Rail' in warnings[0]['candidateTracks']
    assert 'Body' in warnings[0]['candidateHandles']


def test_plain_clipping_and_explicit_scroll_owners_are_not_promoted():
    config = sections()
    del config['Rail']
    assert detect(config) == ([], [])
    config = sections()
    config['Page']['._WndType'] = 'WndScroll'
    assert detect(config) == ([], [])
    config = sections()
    config['Declared'] = {'._WndType': 'WndScroll', 'VerScrollBar': 'Rail'}
    assert detect(config) == ([], [])


def test_no_lua_files_are_opened_when_the_ini_has_no_candidate():
    def unopened():
        raise AssertionError('Lua sources must remain lazy')
        yield

    assert detect_script_scrolls({'Panel': {'._WndType': 'WndFrame'}}, unopened()) == ([], [])
