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
    mask, = root['children']
    scroll, = mask['children']
    assert mask['object_type'] == 'Mask' and mask['object']['node']['name'] == MATCH['handle']
    assert scroll['object_type'] == 'ScrollView'
    view = scroll['object']
    assert view['node']['name'] == 'Scroll_BulletinContent'
    assert view['node']['contentSize'] == view['innerContainerSize'] == {'w': 208, 'h': 153}
    assert view['showScrollBar'] and view['direction'] == 'Vertical' and not view.get('bounceEnabled', False)
    assert [child['object']['node']['name'] for child in scroll['children']] == ['Text_Bulletin_Content',
                                                                                'Text_Bulletin_Data']
    assert all(child['object_type'] == 'Label' for child in scroll['children'])
    bar = view['verticalScrollBar']
    track = bar['track']
    assert track['object']['name'] == MATCH['track']
    controls = {child['object']['node']['name']: child for child in track['children']}
    for field, role in [('handlePath', 'thumb'), ('decrementButtonPath', 'decrement'),
                        ('incrementButtonPath', 'increment')]:
        name = bar[field]
        assert name == MATCH[role] and controls[name]['object_type'] == 'Button'
        if role != 'thumb':
            assert controls[name]['object']['node']['contentSize'] == {'w': 0, 'h': 0}
    assert bar['fixedHandleLength'] and not bar['enableAutoHide']
    assert (bar['scrollStep'], bar['wheelScrollStep']) == (20, 10)
