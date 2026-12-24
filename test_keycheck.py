"""Offline tests for the 0.65 Keys-Firmware structural check. No real keys are read."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

runtime = Path(sys.argv[1])
SCRIPT = runtime / 'keycheck.py'
SECRETS = ['a1' * 16, 'b2' * 16, 'c3' * 16, 'd4' * 16, 'e5' * 16]


def key_line(name, value):
    return '%s = %s' % (name, value)


def prod_text(extra=True):
    lines = [
        key_line('header_key', '11' * 32),
        key_line('aes_kek_generation_source', '22' * 16),
        key_line('aes_key_generation_source', '33' * 16),
        key_line('key_area_key_application_source', '44' * 16),
        key_line('titlekek_source', '55' * 16),
        key_line('master_key_00', SECRETS[0]),
        key_line('key_area_key_application_00', SECRETS[1]),
        key_line('titlekek_00', SECRETS[2]),
    ]
    if extra:
        lines += [
            key_line('master_key_01', SECRETS[3]),
            key_line('key_area_key_application_01', SECRETS[4]),
            key_line('titlekek_01', '66' * 16),
        ]
    return '\n'.join(lines) + '\n'


def nca_entry(folder, payload, cnmt=False):
    digest = hashlib.sha256(payload).hexdigest()[:32]
    name = digest + ('.cnmt.nca' if cnmt else '.nca')
    (folder / name).write_bytes(payload)
    return name


def run(base):
    p = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(SCRIPT), str(base)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    assert p.returncode == 0, (p.returncode, p.stdout, p.stderr)
    data = json.loads(p.stdout)
    for secret in SECRETS:
        assert secret not in p.stdout and secret not in p.stderr, 'key value leaked'
    return data


def valid_dir(tmp, name):
    base = tmp / name
    fw = base / 'Firmware.22.1.0'
    fw.mkdir(parents=True)
    (base / 'prod.keys').write_text(prod_text(), encoding='utf-8')
    (base / 'title.keys').write_text('01006a800016e8000000000000000007 = ' + 'ab' * 16 + '\n', encoding='utf-8')
    nca_entry(fw, b'program-bytes')
    nca_entry(fw, b'meta-bytes', cnmt=True)
    return base


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)

    # Everything present and structurally valid, in a folder firmware set.
    base = valid_dir(tmp, 'good')
    d = run(base)
    assert d['ok'] == 'true' and d['ready'] == 'true', d
    assert d['prod_state'] == 'ok' and '0x01' in d['prod_info'], d
    assert d['title_state'] == 'ok' and '1 条' in d['title_info'], d
    assert d['fw_state'] == 'ok' and d['fw_version'] == '22.1.0' and d['fw_count'] == '2', d
    assert 'Firmware 22.1.0' in d['fw_info'], d
    assert '校验通过' in d['summary'] and '密钥固件' in d['summary'], d
    assert 'prod.keys' in d['detail'] and 'title.keys' in d['detail'] and '固件' in d['detail'], d
    assert '不输出密钥内容' in d['detail'], d

    # Empty Keys-Firmware: all three reported missing.
    empty = tmp / 'empty'
    empty.mkdir()
    d = run(empty)
    assert d['ready'] == 'false' and d['prod_state'] == 'missing' and d['title_state'] == 'missing' and d['fw_state'] == 'missing', d
    assert d['summary'].count('缺失') == 3 and '缺失' in d['detail'], d

    # A missing directory is reported without crashing.
    d = run(tmp / 'does-not-exist')
    assert d['ready'] == 'false' and d['prod_state'] == 'missing', d

    # Required prod.keys entries missing.
    bad = valid_dir(tmp, 'missing-core')
    (bad / 'prod.keys').write_text(key_line('header_key', '11' * 32) + '\n', encoding='utf-8')
    d = run(bad)
    assert d['prod_state'] == 'invalid' and '缺少必需密钥' in d['prod_info'] and d['ready'] == 'false', d

    # Malformed prod.keys (bad hex and wrong length).
    bad = valid_dir(tmp, 'bad-prod')
    (bad / 'prod.keys').write_text(prod_text() + 'master_key_02 = zznothex\nmaster_key_03 = 1234\n', encoding='utf-8')
    d = run(bad)
    assert d['prod_state'] == 'invalid' and '格式问题' in d['prod_info'], d

    # Malformed title.keys.
    bad = valid_dir(tmp, 'bad-title')
    (bad / 'title.keys').write_text('not-a-valid-line\n01006a800016e8000000000000000007 = short\n', encoding='utf-8')
    d = run(bad)
    assert d['title_state'] == 'invalid' and '格式问题' in d['title_info'], d

    # Firmware with a corrupted file (file name and content disagree).
    bad = valid_dir(tmp, 'bad-fw')
    fw = bad / 'Firmware.22.1.0'
    victim = next(p for p in fw.iterdir() if p.name.endswith('.nca') and not p.name.endswith('.cnmt.nca'))
    victim.write_bytes(b'tampered-bytes')
    d = run(bad)
    assert d['fw_state'] == 'invalid' and 'SHA-256' in d['fw_info'], d

    # Firmware folder without .cnmt.nca is incomplete.
    bad = valid_dir(tmp, 'no-cnmt')
    for p in (bad / 'Firmware.22.1.0').glob('*.cnmt.nca'):
        p.unlink()
    d = run(bad)
    assert d['fw_state'] == 'invalid' and 'cnmt' in d['fw_info'], d

    # Zip firmware set works, including entries under a folder prefix.
    zbase = tmp / 'zipbase'
    zbase.mkdir()
    (zbase / 'prod.keys').write_text(prod_text(), encoding='utf-8')
    (zbase / 'title.keys').write_text('01006a800016e8000000000000000007 = ' + 'ab' * 16 + '\n', encoding='utf-8')
    zdir = tmp / 'zip-without-nca'
    zdir.mkdir()
    with ZipFile(zbase / 'Firmware.22.1.0.zip', 'w') as z:
        for payload, cnmt in ((b'program-payload', False), (b'cnmt-payload', True)):
            digest = hashlib.sha256(payload).hexdigest()[:32]
            z.writestr('Firmware.22.1.0/' + digest + ('.cnmt.nca' if cnmt else '.nca'), payload)
    d = run(zbase)
    assert d['ready'] == 'true' and d['fw_state'] == 'ok' and d['fw_kind'] == 'zip' and d['fw_version'] == '22.1.0', d
    assert d['fw_count'] == '2' and '全部匹配' in d['fw_info'], d

    # A zip without NCA files is ignored as firmware.
    with ZipFile(zdir / 'unrelated.zip', 'w') as z:
        z.writestr('readme.txt', b'hello')
    d = run(zdir)
    assert d['fw_state'] == 'missing', d

print('PASS: keycheck presence, prod/title/firmware format checks, folder and zip firmware, invalid cases, no key leakage')
