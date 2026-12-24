"""Integration tests with harmless mock modules and the user's existing library."""
import json
import plistlib
import runpy
import shutil
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

source=Path(sys.argv[1])
with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp)
    # Copy the scripts away from the runtime's bundled converter so shell lookup uses only the mock input.
    app=tmp/'runtime'
    app.mkdir()
    for name in ('library.py','pack.py'):
        shutil.copy2(source/name,app/name)
    if (source/'Brand').is_dir():
        shutil.copytree(source/'Brand',app/'Brand')
    lib=runpy.run_path(str(app/'library.py'))
    build=runpy.run_path(str(app/'pack.py'))
    pack=lambda root:build['pack'](lib['scan'],[root],lib['OUTPUT'])
    prefix=build['APP']

    def reject(root,reason):
        try:
            pack(root)
        except ValueError as exc:
            assert reason in str(exc),exc
        else:
            raise AssertionError(reason)

    root=tmp/'工作 区'
    root.mkdir()
    (root/'test.xci').write_bytes(b'empty')
    reject(root,'未找到可复用')
    with ZipFile(root/'one.ipa','w') as z:
        z.writestr(prefix+'DmIOS',b'host')
        z.writestr(prefix+'Info.plist',plistlib.dumps(dict(CFBundleIdentifier=build['BUNDLE'],CFBundleExecutable='DmIOS')))
        z.writestr(prefix+'dm/shell_info.txt',b'KIND=ios')
        tid='0100000000000001'
        base=prefix+'Frameworks/DmGame'+tid+'.framework/'
        z.writestr(base+'game.json',json.dumps(dict(title_id=tid,name='One',display_version='1.0')))
        z.writestr(base+'Info.plist',plistlib.dumps({}))
        z.writestr(base+'DmGame'+tid,b'first')
    first=pack(root)
    assert first['count']==1 and not first['cached']
    assert pack(root)['cached']
    tid2='0100000000000002'
    fw=root/('DmGame'+tid2+'.framework')
    fw.mkdir()
    (fw/fw.stem).write_bytes(b'next')
    (fw/'game.json').write_text(json.dumps(dict(title_id=tid2,name='Two',display_version='1.0')))
    (fw/'Info.plist').write_bytes(plistlib.dumps({}))
    second=pack(root)
    assert second['count']==2 and not second['cached'] and pack(root)['cached']
    with ZipFile(first['path']) as old,ZipFile(second['path']) as new:
        assert all(new.read(n)==old.read(n) for n in old.namelist() if n!=prefix+'Info.plist')
        before,after=[plistlib.loads(z.read(prefix+'Info.plist')) for z in (old,new)]
        assert before['CFBundleVersion']!=after['CFBundleVersion']
        assert set(json.loads(before['DMGameLibrary']))=={tid}
        assert set(json.loads(after['DMGameLibrary']))=={tid,tid2}
        assert new.read(prefix+'Frameworks/'+fw.name+'/'+fw.stem)==b'next'
    other=root/'new'/fw.name
    other.mkdir(parents=True)
    (other/other.stem).write_bytes(b'changed')
    (other/'Info.plist').write_bytes(plistlib.dumps({}))
    (other/'game.json').write_bytes((fw/'game.json').read_bytes())
    reject(root,'冲突')
    (other/'game.json').write_text(json.dumps(dict(title_id=tid2,name='Two',display_version='1.10')))
    newer=pack(root)
    with ZipFile(newer['path']) as z:
        assert z.read(prefix+'Frameworks/'+fw.name+'/'+fw.stem)==b'changed'
    Path(newer['path']).write_bytes(b'invalid')
    reject(root,'校验失败')
    assert Path(first['path']).is_file() and Path(second['path']).is_file()
    (root/'corrupt.ipa').write_bytes(b'invalid')
    reject(root,'扫描有异常')
    print('PASS: no program, cache, incremental add, unchanged entries, conflict, upgrade, corrupted output, malformed input')
    if len(sys.argv)>2:
        root=Path(sys.argv[2])
        real=pack(root)
        assert real['count']==2
        with ZipFile(real['path']) as z, ZipFile(root/'Tomodachi-Life-1.0.3'/'ns2ios.ipa') as existing:
            def themed(n):
                return n.startswith(prefix+'AppIcon') or n in {prefix+'Assets.car',prefix+'Info.plist'} or n.endswith('/dm/default-background.jpg')
            expected={n for n in existing.namelist() if not n.endswith('/') and not themed(n)}
            assert {n for n in z.namelist() if not themed(n)}==expected
            assert all(z.read(n)==existing.read(n) for n in expected)
            assert z.testzip() is None
            for n in z.namelist():
                if n.endswith('/dm/default-background.jpg'):
                    assert z.read(n)==(source/'Brand/gradient.jpg').read_bytes()
            for name,dim in [('60x60@2x',120),('60x60@3x',180),('76x76@2x~ipad',152),('83.5x83.5@2x~ipad',167)]:
                assert z.read(prefix+'AppIcon'+name+'.png')==(source/f'Brand/NS-{dim}.png').read_bytes()
            print('PASS: icons, gradient, all',len(expected),'unrelated files identical')
