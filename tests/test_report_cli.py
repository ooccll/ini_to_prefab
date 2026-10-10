import json
import subprocess
import sys
from pathlib import Path

from ini_to_prefab.report_io import read_report
from ini_to_prefab.toolkit import read_json


ROOT = Path(__file__).resolve().parents[1]


def invoke(*args, ok=True):
    result = subprocess.run([sys.executable, '-X', 'utf8', '-m', 'ini_to_prefab.cli', *map(str, args)],
                            cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=30)
    assert result.returncode == (0 if ok else 1), result.stdout + result.stderr
    return json.loads(result.stdout)


def client_fixture(tmp_path):
    client = tmp_path / '客户端'
    ini = client / 'ui/Config/Default/Screen.ini'
    ini.parent.mkdir(parents=True)
    ini.write_bytes(b'[Screen]\r\n._WndType=WndFrame\r\nWidth=100\r\nHeight=100\r\n'
                    b'[Hidden]\r\n._WndType=WndWindow\r\n._Parent=Screen\r\n'
                    b'Width=30\r\nHeight=20\r\nLockShowAndHide=1\r\n')
    elem = client / 'ui/Scheme/Elem'
    elem.mkdir(parents=True)
    (elem / 'Font.ini').write_bytes(b'[0]\r\nFontID=0\r\n')
    (elem / 'fontlist.ini').write_bytes(b'[0]\r\nSize=12\r\n')
    return client, ini


def test_staged_cli_uses_portable_shared_evidence_and_small_stdout(tmp_path):
    client, ini = client_fixture(tmp_path)
    audit = tmp_path / '审计/audit.json'
    visual = tmp_path / '资源/visual-assets.json'
    plan = tmp_path / '计划/plan.json'
    report = tmp_path / '结果/generation.json'
    prefab = tmp_path / '结果/project/assets/Prefab/Screen.prefab'
    assert invoke('audit', '--ini', ini, '--probe-hidden-layout', '--out', audit)['ok']
    evidence = read_report(audit)['layout']
    assert evidence['probeHidden'] and len(evidence['snapshots']) > 1
    assert invoke('prepare-visual', '--audit', audit, '--client-root', client,
                  '--atlas-root', tmp_path / 'old-atlases', '--assets-root', tmp_path / 'assets',
                  '--out', visual)['ok']
    assert invoke('plan', '--audit', audit, '--client-root', client, '--visual-assets', visual,
                  '--out', plan)['ok']
    assert read_report(plan)['layoutContract'] == evidence
    assert read_json(audit)['layout'] == read_json(plan)['layoutContract']
    dry_report = tmp_path / 'dry/generation.json'
    dry_prefab = tmp_path / 'dry/Screen.prefab'
    dry = invoke('run', '--plan', plan, '--prefab', dry_prefab, '--report', dry_report, '--dry-run')
    assert dry['ok'] and dry['dryRun'] and 'report' not in dry
    assert 'layoutContract' not in dry and not dry_report.parent.exists()
    output = invoke('run', '--plan', plan, '--prefab', prefab, '--report', report)
    assert output['ok'] and not output['dryRun'] and output['report'] == str(report.resolve())
    assert 'layoutContract' not in output and 'adapterContract' not in output
    assert len(json.dumps(output)) < 10_000
    assert read_report(report)['layoutContract'] == evidence
    assert read_json(report)['layoutContract'] == read_json(plan)['layoutContract']
    assert len(list(report.parent.glob('layout-*.json.gz'))) == 1
    assert prefab.is_file()


def test_independent_convert_shares_plan_and_result_evidence(tmp_path):
    client, ini = client_fixture(tmp_path)
    report = tmp_path / '报告/conversion.json'
    output = invoke('convert', '--ini', ini, '--client-root', client,
                    '--prefab-root', tmp_path / 'project/assets/Prefab', '--report', report)
    assert output['ok'] and output['report'] == str(report.resolve())
    assert 'layoutContract' not in output
    plan = report.with_suffix('.plan.json')
    assert read_json(plan)['layoutContract'] == read_json(report)['layoutContract']
    assert read_report(plan)['layoutContract'] == read_report(report)['layoutContract']
    assert len(list(report.parent.glob('layout-*.json.gz'))) == 1


def test_broken_plan_evidence_stops_cli_before_creating_prefab(tmp_path):
    client, ini = client_fixture(tmp_path)
    audit = tmp_path / 'audit.json'
    plan = tmp_path / 'plan.json'
    invoke('audit', '--ini', ini, '--out', audit)
    invoke('plan', '--audit', audit, '--client-root', client, '--out', plan)
    (plan.parent / read_json(plan)['layoutContract']['path']).unlink()
    output = invoke('run', '--plan', plan, '--prefab', tmp_path / 'output.prefab',
                    '--report', tmp_path / 'result.json', ok=False)
    assert not output['ok'] and 'missing' in output['error']
    assert not (tmp_path / 'output.prefab').exists()
    assert not (tmp_path / 'result.json').exists()


def test_audit_cli_serial_and_parallel_layouts_are_identical(tmp_path):
    client,ini=client_fixture(tmp_path)
    with ini.open('ab') as stream:
        for i in range(3):
            stream.write(f'[Hidden{i}]\r\n._WndType=WndWindow\r\n._Parent=Screen\r\nWidth=30\r\nHeight=20\r\nLockShowAndHide=1\r\n'.encode('ascii'))
    before=ini.read_bytes()
    serial=tmp_path/'serial/audit.json';parallel=tmp_path/'parallel/audit.json'
    invoke('audit','--ini',ini,'--probe-hidden-layout','--layout-workers','1','--out',serial)
    invoke('audit','--ini',ini,'--probe-hidden-layout','--out',parallel)
    assert read_report(serial)==read_report(parallel)
    assert read_json(serial)['layout']==read_json(parallel)['layout']
    assert ini.read_bytes()==before
