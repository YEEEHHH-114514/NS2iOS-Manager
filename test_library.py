import sys
import tempfile
import runpy
from pathlib import Path

lib = runpy.run_path(sys.argv[1])
scan, export = lib['scan'], lib['export']
root = Path(sys.argv[2])
items = scan([root,root/'Tomodachi-Life-1.0.3'])
assert items['count']==2 and not items['errors'], items
games = {g['id']:g for g in items['games']}
assert len(games['010062B01525C000']['packages'])==2
assert games['010062B01525C000']['state']=='缺本地资源'
assert games['010051F0207B2000']['state']=='程序与资源齐全'
assert games['01006F8002326000']['state']=='仅有原文件'
with tempfile.TemporaryDirectory() as t:
    d=Path(t)
    p=Path(export(root/'ns2ios.ipa',d))
    assert p.read_bytes()==(root/'ns2ios.ipa').read_bytes()
    (d/'bad.ipa').write_bytes(b'bad')
    r=scan([d])
    assert len(r['errors'])==1 and r['count']==1
    src=d/'旧目录'/'0100000000000000'
    src.mkdir(parents=True)
    for name in ['msl/shader.img','romfs.img','aoc/1.img','save/user.sav']:
        f=src/name
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(b'original')
    out=Path(export(src,d))
    assert not (out/'save').exists() and (src/'save/user.sav').read_bytes()==b'original'
    assert (out/'aoc/1.img').read_bytes()==b'original' and (out/'msl/shader.img').exists()
    (out/'romfs.img').write_bytes(b'keep')
    for source in [src,root/'ns2ios.ipa']:
        try:
            export(source,d)
        except ValueError:
            pass
        else:
            raise AssertionError('overwrote an existing file')
    assert (out/'romfs.img').read_bytes()==b'keep'
print('PASS: duplicate roots, two IPAs, cache, manifests, XCI, corrupt IPA, export, DLC, saves, no overwrite')
