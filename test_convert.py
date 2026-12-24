"""Conversion integration tests using a stub packer engine (no keys, no real XCI)."""
import json
import os
import plistlib
import runpy
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

source = Path(sys.argv[1])
TID = '0100AABBCCDDEEFF'

NXN = '''import sys
from pathlib import Path
args = sys.argv[1:]
folder = Path(args[1]).resolve()
keys = Path(args[args.index('-k') + 1])
work = folder / (TID + '_pack')
(work / 'logs').mkdir(parents=True, exist_ok=True)
(work / 'logs' / 'steps.log').write_text('stub steps\\n', encoding='utf-8')
print('[00:00:00] game: Stub Game (%s)' % TID, flush=True)
print('[00:00:00] work folder: %s' % work, flush=True)
print('[00:00:00] keys: %s' % keys, flush=True)
if (folder / 'FAIL').exists():
    print('[x] stub failure', flush=True)
    sys.exit(1)
(work / 'build' / 'patched').mkdir(parents=True, exist_ok=True)
(work / 'build' / 'patched' / 'main.patched.bin').write_bytes(b'MZ')
(work / 'stage' / 'Payload' / 'DmIOS.app').mkdir(parents=True, exist_ok=True)
(work / 'stage' / 'Payload' / 'DmIOS.app' / 'Info.plist').write_bytes(b'')
(work / 'big.bin').write_bytes(b'x' * (1024 * 1024))
print('[00:00:00] [stage] 1 extract', flush=True)
print('[00:00:00] [stage] 5 assemble', flush=True)
print('[00:00:00] stopped before packing', flush=True)
'''.replace('TID', repr(TID))

SHELL = '''import json, plistlib, sys
from pathlib import Path
args = sys.argv[1:]
work = Path(args[0]).resolve()
out = Path(args[1]).resolve()
lib = Path(args[args.index('--library') + 1]).resolve()
assert args[args.index('--shell') + 1]
tid = work.name.split('_')[0].upper()
fw = lib / ('DmGame%s.framework' % tid)
fw.mkdir(parents=True, exist_ok=True)
data = out / 'ns2ios' / 'games' / tid
(data / 'msl').mkdir(parents=True, exist_ok=True)
(data / 'romfs.img').write_bytes(b'partial')
if (work.parent / 'FAIL2').exists():
    print('[x] stage2 failed', flush=True)
    sys.exit(1)
(fw / ('DmGame%s' % tid)).write_bytes(b'fwk')
(fw / 'Info.plist').write_bytes(plistlib.dumps({}))
(fw / 'game.json').write_text(json.dumps(dict(title_id=tid, name='Stub Game', display_version='1.0', chain='abcd')), encoding='utf-8')
(data / 'romfs.img').write_bytes(b'romfs')
(data / 'msl' / 'b-abcd.img').write_bytes(b'shaders')
print('[.] data folder %s' % data, flush=True)
print('[.] done: the game is in the library', flush=True)
'''


def shell_zip(path):
    with ZipFile(path, 'w') as z:
        z.writestr('Payload/DmIOS.app/DmIOS', b'host')
        z.writestr('Payload/DmIOS.app/Info.plist', plistlib.dumps(
            dict(CFBundleIdentifier=build['BUNDLE'], CFBundleExecutable='DmIOS')))
        z.writestr('Payload/DmIOS.app/dm/shell_info.txt', b'KIND=ios')


def env():
    e = dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1')
    runtime = Path(sys.executable).parent
    if 'PYTHONHOME' not in e and (runtime / 'python314.dll').is_file():
        e['PYTHONHOME'] = str(runtime)
    return e


def convert(*extra, root=None):
    result = workspace / 'result.json'
    if result.exists():
        result.unlink()
    cmd = [sys.executable, '-B', '-X', 'utf8', str(app / 'convert.py'), '--convert', str(game / 'game.xci'),
           '--keys', str(keys), '--out', str(workspace), '--result', str(result)]
    for r in (roots if root is None else [root]):
        cmd += ['--root', str(r)]
    cmd += list(extra)
    p = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env())
    data = json.loads(result.read_text(encoding='utf-8')) if result.is_file() else None
    return p, data


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    # Isolate the scripts from the runtime's bundled converter so this test controls the engines it finds.
    app = tmp / 'runtime'
    app.mkdir()
    for name in ('library.py', 'pack.py', 'convert.py'):
        shutil.copy2(source / name, app / name)
    lib = runpy.run_path(str(app / 'library.py'))
    build = runpy.run_path(str(app / 'pack.py'))
    workspace = tmp / 'work area'
    workspace.mkdir()
    roots = [workspace]
    data_root = workspace / 'ns2ios-packer-data' / 'versions'
    # A newer, incomplete folder must be skipped in favour of the complete one.
    (data_root / 'v0.0.0100').mkdir(parents=True)
    v = data_root / 'v0.0.0099'
    shell = v / 'ns2ios-fake.zip'
    shell.parent.mkdir(parents=True)
    shell_zip(shell)
    (v / 'tools').mkdir()
    (v / 'tools' / 'nx_extract.exe').write_bytes(b'')
    (v / 'tools' / 'dmsh_xlate.exe').write_bytes(b'')
    src = v / 'src' / 'fake'
    (src / 'dm' / 'games').mkdir(parents=True)
    (src / 'scripts').mkdir()
    (src / 'scripts' / 'nxn_pack.py').write_text(NXN, encoding='utf-8')
    (src / 'scripts' / 'shell_game_pack.py').write_text(SHELL, encoding='utf-8')

    game = tmp / 'my game'
    game.mkdir()
    (game / 'game.xci').write_bytes(b'dummy xci')
    keys = tmp / 'prod.keys'
    secret = 'key=THIS_MUST_NOT_BE_LOGGED_OR_COPIED'
    keys.write_text(secret, encoding='utf-8')

    r = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(app / 'convert.py'), '--engine', str(workspace)],
                       capture_output=True, text=True, encoding='utf-8', env=env())
    info = json.loads(r.stdout)
    assert info['version'] == 'v0.0.0099' and Path(info['source']) == src, info

    # A root with no engine fails cleanly.
    p, data = convert(root=tmp / 'empty')
    assert p.returncode == 1 and data['ok'] == 'false' and '转换引擎' in data['error'], data

    # Step 1 succeeds, step 2 builds in staging and publishes.
    p, d = convert()
    assert p.returncode == 0 and d['ok'] == 'true', (p.returncode, p.stdout, p.stderr, d)
    assert d['title_id'] == TID and d['name'] == 'Stub Game' and d['kept'] == 'false', d
    fw = workspace / 'ns2ios-library' / ('DmGame%s.framework' % TID)
    data_dir = workspace / 'ns2ios' / 'games' / TID
    assert (fw / ('DmGame%s' % TID)).read_bytes() == b'fwk'
    assert (data_dir / 'romfs.img').read_bytes() == b'romfs'
    assert (data_dir / 'msl' / 'b-abcd.img').read_bytes() == b'shaders'
    assert not (game / (TID + '_pack') / 'big.bin').exists()
    assert (game / (TID + '_pack') / 'logs' / 'steps.log').is_file()
    assert not list(workspace.glob('.ns2ios-convert-*'))
    assert secret not in p.stdout and secret not in p.stderr and secret not in json.dumps(d)
    assert not list(workspace.rglob('*.keys')), 'keys must never be copied into the output'

    # The Manager index and incremental packer pick the converted game up.
    scanned = lib['scan'](roots)
    assert not scanned['errors'] and len(scanned['games']) == 1, scanned
    g = scanned['games'][0]
    assert g['id'] == TID and g['state'] == '程序与资源齐全' and len(g['packages']) == 1 and len(g['data']) == 1, g
    built = build['pack'](lib['scan'], roots, lib['OUTPUT'])
    assert built['count'] == 1 and built['cached'] is False, built
    with ZipFile(built['path']) as z:
        assert 'Payload/DmIOS.app/Frameworks/DmGame%s.framework/DmGame%s' % (TID, TID) in z.namelist()

    # Re-conversion replaces stale files in the framework and data folders.
    (fw / 'stale.txt').write_text('old')
    (data_dir / 'stale.txt').write_text('old')
    p, d = convert()
    assert p.returncode == 0 and d['ok'] == 'true', d
    assert not (fw / 'stale.txt').exists() and not (data_dir / 'stale.txt').exists()

    # A step 1 failure keeps the previous result and its work folder.
    (fw / 'keep.txt').write_text('old')
    (data_dir / 'keep.txt').write_text('old')
    (game / 'FAIL').write_text('x')
    p, d = convert()
    assert p.returncode == 1 and d['ok'] == 'false' and 'stub failure' in d['error'], d
    assert (fw / 'keep.txt').read_text() == 'old' and (data_dir / 'keep.txt').read_text() == 'old'
    assert [l for l in p.stdout.splitlines() if 'progress' not in l][0].startswith('[')
    assert any('extract' in l for l in p.stdout.splitlines()) is False

    # A step 2 failure also keeps the previous result and removes its staging folder.
    (game / 'FAIL').unlink()
    (game / 'FAIL2').write_text('x')
    p, d = convert()
    assert p.returncode == 1 and d['ok'] == 'false' and 'stage2 failed' in d['error'], d
    assert (fw / 'keep.txt').read_text() == 'old' and (data_dir / 'keep.txt').read_text() == 'old'
    assert not list(workspace.glob('.ns2ios-convert-*'))
    assert (data_dir / 'romfs.img').read_bytes() == b'romfs'

    # --keep-work leaves the intermediates for a faster rerun.
    (game / 'FAIL2').unlink()
    p, d = convert('--keep-work')
    assert p.returncode == 0 and d['ok'] == 'true' and d['kept'] == 'true', d
    assert (game / (TID + '_pack') / 'big.bin').is_file()
    p, d = convert()
    assert p.returncode == 0 and d['ok'] == 'true' and d['kept'] == 'false', d
    assert not (game / (TID + '_pack') / 'big.bin').exists()

print('PASS: engine discovery, stub conversion, staging publish, replace, failures keep old result, keep-work, index and pack')
