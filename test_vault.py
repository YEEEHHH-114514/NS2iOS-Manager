"""Run offline. All inputs and device responses below are fabricated fixtures."""
import asyncio
import json
import plistlib
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
import deploy
import vault
from pack import APP,FW,BUNDLE

A='01000000000000AA'
B='01000000000000BB'
C='01000000000000CC'
slot={B:dict(size=123,chains=['abc'])}


def fixture(file,tid,ver='1',size=123):
    file.parent.mkdir(parents=True,exist_ok=True)
    with ZipFile(file,'w') as z:
        z.writestr(APP+'Info.plist',plistlib.dumps(dict(CFBundleIdentifier=BUNDLE,CFBundleExecutable='DmIOS')))
        z.writestr(APP+'DmIOS',b'program')
        z.writestr(APP+'dm/shell_info.txt',b'KIND=ios')
        z.writestr(APP+'dm/default-background.jpg',b'preview')
        fw=FW+'DmGame'+tid+'.framework/'
        z.writestr(fw+'game.json',json.dumps(dict(title_id=tid,name=tid,chain='abc',display_version=ver)))
        z.writestr(fw+'Info.plist',plistlib.dumps(dict(CFBundleExecutable='DmGame'+tid)))
        z.writestr(fw+'DmGame'+tid,(tid+ver).encode())
        z.writestr(fw+'romfs.id',f'demo size={size}')


def rejected(fn,why):
    try:
        fn()
    except Exception as e:
        assert why in str(e),(why,e)
        return
    raise AssertionError('Expected rejection: '+why)


class EmptyDocs:
    async def isdir(self,path):return True
    async def exists(self,path):return False


class LegacyDocs(EmptyDocs):
    async def exists(self,path):return path in ('/Documents/ns2ios/saves','/Documents/ns2ios/saves/'+B)
    async def stat(self,path):
        if path in ('/Documents/ns2ios/saves','/Documents/ns2ios/saves/'+B):return dict(st_ifmt='S_IFDIR',st_size=0)
        raise FileNotFoundError(path)
    async def listdir(self,path):
        if path=='/Documents/ns2ios/saves':return [B]
        if path=='/Documents/ns2ios/saves/'+B:return ['save.bin']
        raise FileNotFoundError(path)


async def observe(cache,inventory=False,ignore_unknown=()):
    assert inventory
    return dict(required=slot,token='fixture',device='demo',build='1')


deploy.observe=observe
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    work=root/'Converted'
    archive=root/'Runtime'/'GameLibrary'
    history=work/'NS2iOS-Output'/'some-old-build'/'ns2ios.ipa'
    fixture(work/'new.ipa',A)
    def protected():
        return vault.command('--protected-pack',[work],archive)
    rejected(protected,'缺少匹配')
    assert not (work/'NS2iOS-Output').exists()
    fixture(history,B)
    built=protected()
    assert built['count']==2 and built['guard']=='fixture'
    first=Path(built['path'])
    deploy.verify_coverage(first,slot)
    with ZipFile(first) as z:
        app=plistlib.loads(z.read(APP+'Info.plist'))
        assert z.read(FW+'DmGame'+B+'.framework/DmGame'+B)==(B+'1').encode()
    manifest=asyncio.run(deploy.inventory_for(EmptyDocs(),app))
    assert set(manifest)=={A,B}
    assert asyncio.run(deploy.inventory_for(LegacyDocs(),{}))=={B:{}}
    assert asyncio.run(deploy.inventory_for(EmptyDocs(),{}))=={}
    rejected(lambda:deploy.verify_coverage(first,{C:{}}),'缺少')
    rejected(lambda:deploy.verify_coverage(first,{B:dict(size=456)}),'不匹配')
    rejected(lambda:deploy.verify_coverage(first,{B:dict(stamp='f'*64)}),'不匹配')
    rejected(lambda:asyncio.run(deploy.run(['check',first,'wrong'],root)),'身份')
    check=asyncio.run(deploy.run(['check',first,'fixture'],root))
    assert check['token']=='fixture'
    # A different input folder has no IPAs, frameworks or app shell.
    work=root/'empty'
    work.mkdir()
    assert protected()['count']==2
    assert len(list(archive.glob('*/*.module')))==2
    fixture(work/'other.ipa',B,'2')
    rejected(protected,'多个候选')
    slot=manifest
    exact=protected()
    with ZipFile(exact['path']) as z:
        assert z.read(FW+'DmGame'+B+'.framework/DmGame'+B)==(B+'1').encode()
    work=root/'corrupt'
    work.mkdir()
    (archive/B/(manifest[B]['stamp']+'.module')).write_bytes(b'corrupt')
    rejected(protected,'缺少匹配')
    assert not (work/'NS2iOS-Output').exists()
print('PASS: missing program blocked, historical recovery, archive-only restore, full manifest, mismatched device, version ambiguity, pinned version, corrupt archive')

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    archive=root/'Runtime'/'GameLibrary'
    work=root/'Converted'
    work.mkdir()
    history=root/'用户 备份'
    fixture(root/'unselected'/'elsewhere.ipa',C)
    fixture(history/'旧版'/'任意名称.IPA',B)
    fixture(history/'first.ipa',A)
    fixture(history/'duplicate.ipa',A)
    with ZipFile(history/'unrelated.ipa','w') as z:
        z.writestr('Payload/Other.app/Info.plist',b'no')
    (history/'bad.ipa').write_bytes(b'bad file')
    (history/'ignore.img').touch()
    slot={B:dict(size=123,chains=['abc'])}
    rejected(protected,'缺少匹配')
    outcome=vault.command('--import-history',[history],archive)
    assert (outcome['found'],outcome['accepted'],outcome['added'],outcome['duplicates'],outcome['skipped'])==(5,3,2,1,1),outcome
    assert len(outcome['issues'])==1 and 'bad.ipa' in outcome['issues'][0]
    repeated=vault.command('--import-history',[history],archive)
    assert repeated['added']==0 and repeated['duplicates']==3
    assert not (archive/C).exists()
    assert str(history) not in (archive/'library.json').read_text(encoding='utf8')
    history.rename(root/'offline')
    assert protected()['count']==2
    assert vault.command('--import-history',[root/'unselected'],archive)['added']==1
    assert protected()['count']==3
print('PASS: user-selected history only, nested Unicode, duplicate/non-game/broken IPA, backup offline, second import')
