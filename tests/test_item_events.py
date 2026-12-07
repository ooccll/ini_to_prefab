import pytest

from test_existing_components_only import build
from ini_to_prefab.item_events import MOUSE_EVENTS, event_mask


@pytest.mark.parametrize('bit', range(24))
def test_mouse_event_bits_add_button_but_keyboard_does_not(bit):
    b, objects, report = build({'Item': {'._WndType': 'Handle', '._Parent': 'Root',
                                        'EventID': str(1 << bit), 'Width': '207', 'Height': '29'}})
    buttons = [o for o in objects if o.get('__type__') == 'cc.Button']
    assert bool(buttons) == (bit not in (12, 13))
    if buttons:
        assert len(buttons) == 1 and buttons[0]['transition'] == buttons[0]['_N$transition'] == 0
        assert buttons[0]['_N$target'] is None and buttons[0]['clickEvents'] == []
        assert b.visual_bindings['Item']['itemEvents']['sourceEventID'] == 1 << bit
        assert buttons[0]['node'] == {'__id__': b.node_ids['Item']}


@pytest.mark.parametrize('event', [None, '', '0', 'invalid', '4096', '8192', '16777216'])
def test_non_mouse_events_do_not_make_buttons(event):
    _, objects, _ = build({'Item': {'._WndType': 'Image', '._Parent': 'Root', 'EventID': event}})
    assert not any(o.get('__type__') == 'cc.Button' for o in objects)


@pytest.mark.parametrize('event', [None, '0', '16', '256', '512', '768', '0x311', '4096'])
@pytest.mark.parametrize('dummy', ['0', '1'])
@pytest.mark.parametrize('kind,component', [('WndButton', 'cc.Button'), ('WndCheckBox', 'cc.Toggle')])
def test_button_handle_does_not_get_an_independent_button(kind, component, event, dummy):
    handle = {'._WndType': 'Handle', '._Parent': 'Button', 'Width': '60', 'Height': '40'}
    if event is not None:
        handle['EventID'] = event
    b, objects, report = build({
        'Button': {'._WndType': kind, '._Parent': 'Root', 'DummyWnd': dummy,
                   'Width': '30', 'Height': '20'},
        'ButtonHandle': handle,
        'Item': {'._WndType': 'Handle', '._Parent': 'ButtonHandle', 'EventID': '16'},
    })

    assert [(o['node']['__id__'], o['__type__']) for o in objects
            if o['__type__'] in {'cc.Toggle', 'cc.Button'}] == [
        (b.node_ids['Button'], component), (b.node_ids['Item'], 'cc.Button')]
    if event_mask(event) & MOUSE_EVENTS:
        binding = b.visual_bindings['ButtonHandle']['itemEvents']
        assert binding['sourceEventID'] == event_mask(event)
        assert not binding['buttonAdded'] and not binding['businessCallbacksMigrated'] and binding['nativeEvents'] == []
        assert binding['unsupportedMask'] == (event_mask(event) & ~512 if dummy == '1' else event_mask(event))
        assert bool(binding['unsupportedMask']) == any(
            w['node'] == 'ButtonHandle' and w['code'] == 'item_events_partial' for w in report['warnings'])


@pytest.mark.parametrize('kind', ['WndButton', 'WndCheckBox', 'WndPage'])
def test_existing_interactive_component_is_not_duplicated(kind):
    b, objects, _ = build({'Item': {'._WndType': kind, '._Parent': 'Root', 'EventID': '273'}})
    assert len([o for o in objects if o.get('__type__') in {'cc.Button', 'cc.Toggle'}]) == 1
    assert b.visual_bindings['Item']['itemEvents']['buttonAdded'] is False


def test_event_text_keeps_label_effects_visibility_and_source_children():
    b, objects, report = build({
        'Text': {'._WndType': 'Text', '._Parent': 'Root', '$Text': 'Score', 'OrgText': '1',
                 'EventID': '256', 'Alpha': '128', 'LockShowAndHide': '1', 'Width': '80', 'Height': '24'},
        'Child': {'._WndType': 'Handle', '._Parent': 'Text'},
    }, visual_facts={'nodes': {'Text': {'text': {'resolved': 'Score', 'fontSize': 20, 'color': [240, 240, 240, 255], 'stroke': 1, 'strokeColor': [1, 2, 3, 255],
        'shadow': 2, 'shadowColor': [4, 5, 6, 255]}}}})
    node = objects[b.node_ids['Text']]
    assert node['_active'] is False and node['_opacity'] == 128
    assert objects[b.node_ids['Child']]['_parent'] == {'__id__': b.node_ids['Text']}
    child = next(o for o in objects if o.get('_name') == 'Text__text')
    comps = [objects[r['__id__']] for r in child['_components']]
    assert {c['__type__'] for c in comps} == {'cc.Label', 'cc.LabelOutline', 'cc.LabelShadow', 'cc.Widget'}
    assert next(c for c in comps if c['__type__'] == 'cc.Label')['_string'] == 'Score'
    assert child['_opacity'] == 255 and child['_active'] is True
    assert child['_contentSize'] == node['_contentSize']
    assert all(objects[r['__id__']]['__type__'] != 'cc.Label' for r in node['_components'])
    assert b.visual_bindings['Text']['itemEvents']['businessCallbacksMigrated'] is False


def test_complex_events_retain_mask_and_report_partial_behavior():
    b, _, report = build({'Item': {'._WndType': 'Handle', '._Parent': 'Root', 'EventID': '524661'}})
    warning = next(w for w in report['warnings'] if w['code'] == 'item_events_partial')
    assert warning['sourceEventID'] == 524661 and warning['unsupportedMask'] & 0x80000
    assert event_mask('0x111') == 273 and event_mask('-1') & MOUSE_EVENTS == MOUSE_EVENTS


def test_page_state_visual_refresh_keeps_item_event_facts():
    from test_page_defaults import sections, build as build_pages
    cfg = sections()
    cfg['TabFirst'].update(EventID='273', Image='a', Frame='0')
    b, _, _, _, _ = build_pages(cfg, visual_facts={'nodes': {}})
    assert b.visual_bindings['TabFirst']['itemEvents']['sourceEventID'] == 273
    assert b.visual_bindings['TabFirst']['targetState']['checked'] is True
