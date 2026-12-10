import pytest

from ini_to_prefab.text_row_gaps import measure_text_row_gaps


@pytest.mark.parametrize(('source_height', 'after_height', 'source_gap', 'after_gap'), [
    (92, 92, -17, -17), (60, 92, 15, -17), (92, 60, -17, 15),
])
def test_gap_uses_text_bottom_and_the_next_visible_row(source_height, after_height, source_gap, after_gap):
    hierarchy = {'Flow': None, 'Block': 'Flow', 'Text': 'Block', 'Hidden': 'Flow',
                 'OtherColumn': 'Flow', 'Comment': 'Flow'}
    keys = {name: 'n/source/' + name for name in hierarchy}
    graph = {'nodes': [{'key': keys[name], 'name': name, 'parent': keys.get(parent)}
                       for name, parent in hierarchy.items()],
             'components': [{'node': keys['Flow'], 'type': 'cc.Layout', 'attrs': {'_N$layoutType': 3}},
                            {'node': keys['Text'], 'type': 'cc.Label', 'attrs': {'_N$overflow': 3}}]}
    source, preview = {}, {}
    for name, (x, y, width, height) in {
        'Flow': (0, 0, 200, 100), 'Block': (0, 0, 100, 70), 'Text': (0, 0, 100, source_height),
        'Hidden': (0, 72, 90, 12), 'OtherColumn': (100, 0, 100, 70), 'Comment': (0, 75, 100, 16),
    }.items():
        source[name] = {'status': 'final', 'snapshot': 0, 'rect': dict(x=x, y=y, w=width, h=height)}
        target_height = after_height if name == 'Text' else height
        preview[keys[name]] = {'activeInHierarchy': name != 'Hidden', 'world': {'selfBoundingBox':
            dict(x=x+40, y=800-y-target_height, width=width, height=target_height)}}
    row, = measure_text_row_gaps(graph, preview, source)
    assert row['nextRow'] == 'Comment'
    assert row['negativeGapOrigin'] == ('afterRefreshOnly' if source_gap >= 0 else
                                        'sourceOnly' if after_gap >= 0 else 'both')
    for side, height, gap in [('source', source_height, source_gap), ('afterRefresh', after_height, after_gap)]:
        assert row[side] == dict(containerHeight=70, textHeight=height, bottomOverflow=max(0, height-70),
                                 containerGap=5, textGap=gap)
    unknown, = measure_text_row_gaps(graph, preview, source, unverified_layouts={keys['Flow']})
    assert unknown['afterRefresh'] is None and unknown['negativeGapOrigin'] == 'unknown'
    source['Text']['snapshot'] = 1
    assert measure_text_row_gaps(graph, preview, source)[0]['source'] is None
    graph['components'].append({'node': keys['Block'], 'type': 'cc.Widget', 'attrs': {'sizeAnchorHeight': True}})
    assert measure_text_row_gaps(graph, preview, source) == []
