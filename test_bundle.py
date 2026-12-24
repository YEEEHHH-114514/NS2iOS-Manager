"""Verify the runtime ships a clean conversion engine and uses its shell for packing."""
import json
import os
import plistlib
import runpy
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

app = Path(sys.argv[1])
engine = app / 'ns2ios-packer-data' / 'versions'
assert engine.is_dir(), 'bundled engine missing'
assert list(engine.glob('v*/src/*/scripts/nxn_pack.py')), 'bundled conversion scripts missing'
assert list(engine.glob('v*/tools/nx_extract.exe')), 'bundled nx_extract missing'
assert list(engine.glob('v*/ns2ios-*.zip')), 'bundled shell missing'

# Personal files must never be shipped inside the engine folder.
for p in (app / 'ns2ios-packer-data').rglob('*'):
    if p.is_file() and (p.name.lower() in ('prod.keys', 'title.keys', 'settings.ini')
                        or p.suffix.lower() in ('.keys', '.xci', '.nsp', '.nsz', '.nca')):
        raise AssertionError('unexpected personal file in bundled engine: %s' % p)

env = dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1')
runtime = Path(sys.executable).parent
if 'PYTHONHOME' not in env and (runtime / 'python314.dll').is_file():
    env['PYTHONHOME'] = str(runtime)

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    empty = tmp / 'empty'
    empty.mkdir()
    # A root with no ns2ios-packer-data still finds the engine bundled beside convert.py.
    r = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(app / 'convert.py'), '--engine', str(empty)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', env=env)
    assert r.returncode == 0, (r.returncode, r.stdout, r.stderr)
    info = json.loads(r.stdout)
    assert 'error' not in info, info
    assert Path(info['base']).resolve() == (app / 'ns2ios-packer-data').resolve(), info
    assert Path(info['source']).resolve().is_relative_to(engine.resolve()), info
    assert Path(info['shell']).is_file() and (Path(info['tools']) / 'nx_extract.exe').is_file(), info

    lib = runpy.run_path(str(app / 'library.py'))
    build = runpy.run_path(str(app / 'pack.py'))
    root = tmp / 'work'
    root.mkdir()
    tid = '0100AABBCCDDEEFF'
    fw = root / ('DmGame%s.framework' % tid)
    fw.mkdir()
    (fw / fw.stem).write_bytes(b'program')
    (fw / 'game.json').write_text(json.dumps(dict(title_id=tid, name='Bundled Test', display_version='1.0', chain='test')), encoding='utf-8')
    (fw / 'Info.plist').write_bytes(plistlib.dumps({}))
    built = build['pack'](lib['scan'], [root], lib['OUTPUT'])
    assert built['count'] == 1 and not built['cached'], built
    manifest = json.loads((Path(built['path']).parent / 'manifest.json').read_text(encoding='utf-8'))
    assert Path(manifest['shell']).resolve() == Path(info['shell']).resolve(), manifest
    with ZipFile(built['path']) as z:
        assert 'Payload/DmIOS.app/DmIOS' in z.namelist()
        assert 'Payload/DmIOS.app/Frameworks/DmGame%s.framework/DmGame%s' % (tid, tid) in z.namelist()

print('PASS: bundled engine discovery, clean engine contents, bundled shell fallback packaging')
