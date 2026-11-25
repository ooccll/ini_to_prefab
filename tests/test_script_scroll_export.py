import json
from pathlib import Path
import shutil
import subprocess

import pytest

from ini_to_prefab.core import ConversionOptions, convert_ini
from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT
from ini_to_prefab.target_creator import load_hd_project
from test_script_scroll_evidence import SOURCE
from test_script_scroll_graph import MATCH, sections


@pytest.mark.skipif(not DEFAULT_ASSETS_ROOT.is_dir() or not shutil.which('node'),
                    reason='requires the installed HD Creator project and Node.js')
def test_script_scroll_survives_the_hd_exporter_and_flatbuffers(tmp_path):
    project = DEFAULT_ASSETS_ROOT.parent
    assets = {'images': {}, 'fonts': {}, 'inputs': [], 'unknowns': []}
    if not load_hd_project(project, assets) or not assets['hdCapabilities']['interactiveScrollbar']:
        pytest.skip('installed project does not support interactive HD scrollbars')

    source = {'LoginPassword': {'._WndType': 'WndFrame', 'Width': '208', 'Height': '153'}, **sections()}
    for cfg in source.values():
        if cfg.get('._Parent') == 'Root':
            cfg['._Parent'] = 'LoginPassword'
    source[MATCH['handle']]['PixelScroll'] = '1'
    source[MATCH['track']]['SlideBtn'] = MATCH['thumb']
    source['Scroll_BulletinContent'] = {'._WndType': 'WndWindow', '._Parent': 'LoginPassword'}
    source['MashView'] = {'._WndType': 'WndWindow', '._Parent': 'Scroll_BulletinContent'}
    client = tmp_path / 'client'
    ini = client / 'ui/Config/Default/LoginPassword.ini'
    ini.parent.mkdir(parents=True)
    ini.write_text(''.join(f'[{name}]\n' + ''.join(f'{k}={v}\n' for k, v in cfg.items())
                           for name, cfg in source.items()), encoding='ascii')
    script = SOURCE.replace('12', '10')
    for token, field in [('Body', 'handle'), ('Rail', 'track'), ('Previous', 'decrement'), ('Following', 'increment')]:
        script = script.replace(f"'{token}'", f"'{MATCH[field]}'")
    ini.with_suffix('.lua').write_text(script, encoding='ascii')
    result = convert_ini(ConversionOptions(ini, tmp_path / 'assets/Candidate', client, visual_assets=assets))
    assert result.ok, result.report.get('error')
    decoded = subprocess.run(['node', str(Path(__file__).with_name('verify_hd_export.js')),
                              str(result.prefab_path), str(project)], check=True, capture_output=True,
                             encoding='utf-8', timeout=60)
    root = json.loads(decoded.stdout)['root']
    handle, other = root['children']
    assert other['object']['name'] == 'Scroll_BulletinContent'
    assert other['children'][0]['object']['name'] == 'MashView'
    scroll, = handle['children']
    assert handle['object_type'] == 'Node' and handle['object']['name'] == MATCH['handle']
    assert scroll['object_type'] == 'ScrollView'
    view = scroll['object']
    assert view['node']['name'] == 'Scroll_BulletinContent'
    assert view['node']['contentSize'] == view['innerContainerSize'] == {'w': 208, 'h': 153}
    # UILoginView reads the logical width to wrap text. The native stencil uses
    # the transformed bounds of this ScrollView and must include the entire track.
    scale_x = view['node']['scaleX']
    assert scale_x == pytest.approx(232 / 208)
    physical_width = view['node']['contentSize']['w'] * scale_x
    assert physical_width == pytest.approx(232)
    assert view['showScrollBar'] and view['direction'] == 'Vertical' and not view.get('bounceEnabled', False)
    # HD projects the masked content's children into its native inner container.
    assert [child['object']['node']['name'] for child in scroll['children']] == ['Text_Bulletin_Content',
                                                                                'Text_Bulletin_Data']
    assert [child['object']['node']['position'] for child in scroll['children']] == [
        {'x': 0, 'y': 153}, {'x': 0, 'y': 63}]
    assert all(child['object_type'] == 'Label' for child in scroll['children'])
    for child in scroll['children']:
        node = child['object']['node']
        assert node['contentSize']['w'] == 208
        assert scale_x * node['scaleX'] == pytest.approx(1)
        assert scale_x * node['scaleX'] * node['contentSize']['w'] == pytest.approx(208)
    bar = view['verticalScrollBar']
    track = bar['track']
    assert track['object']['name'] == MATCH['track']
    assert track['object']['position']['x'] * scale_x == pytest.approx(224.5)
    assert track['object']['position']['y'] == 81
    assert track['object']['contentSize'] == {'w': 15, 'h': 134}
    assert track['object']['anchorPoint'] == {'x': 0.5, 'y': 0.5}
    assert view['node']['anchorPoint'] == {'x': 0, 'y': 0}
    width = track['object']['contentSize']['w'] * track['object']['scaleX'] * scale_x
    assert width == pytest.approx(15)
    track_left = track['object']['position']['x'] * scale_x - width / 2
    assert track_left - view['node']['contentSize']['w'] == pytest.approx(9, abs=0.001)
    assert track_left + width == pytest.approx(physical_width)
    controls = {child['object']['node']['name']: child for child in track['children']}
    for field, role, position in [('handlePath', 'thumb', {'x': -0.5, 'y': 22.5}),
                                  ('decrementButtonPath', 'decrement', {'x': -10.5, 'y': 79}),
                                  ('incrementButtonPath', 'increment', {'x': -10.5, 'y': -61})]:
        name = bar[field]
        assert name == MATCH[role] and controls[name]['object_type'] == 'Button'
        assert controls[name]['object']['node']['position'] == position
        if role != 'thumb':
            assert controls[name]['object']['node']['contentSize'] == {'w': 0, 'h': 0}
    assert bar['fixedHandleLength'] and not bar['enableAutoHide']
    assert (bar['scrollStep'], bar['wheelScrollStep']) == (20, 10)
