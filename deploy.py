"""USB update verification and incremental resource delivery. No account credentials."""
import asyncio
import hashlib
import json
from pathlib import Path
import plistlib
import re
import sys
import tempfile
import time
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from usb_transfer import BASE, matches, send, emit
from library import scan


def package(ipa):
    ipa=Path(ipa)
    record=json.loads((ipa.parent/'manifest.json').read_bytes())
    with ipa.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=record['sha256']:
            raise ValueError('IPA 与生成记录不符，请重新打包。')
    with ZipFile(ipa) as z:
        info=plistlib.loads(z.read('Payload/DmIOS.app/Info.plist'))
        version=info.get('CFBundleVersion','')
        if info.get('CFBundleIdentifier')!='org.nxnative.ns2ios' or not re.fullmatch(r'\d{4}\.\d{1,2}\.\d{1,2}',version):
            raise ValueError('需使用新版管理器生成包含构建号的 ns2ios.ipa。')
        ids={}
        for name in z.namelist():
            match=re.fullmatch(r'Payload/DmIOS.app/Frameworks/DmGame([0-9A-F]{16})\.framework/game.json',name)
            if match:
                item=json.loads(z.read(name))
                if item['title_id'].upper()!=match[1]:
                    raise ValueError('游戏标识冲突。')
                identity=name[:-9]+'romfs.id'
                size=re.search(rb'\bsize=(\d+)',z.read(identity)) if identity in z.namelist() else None
                ids[match[1]]=(int(size[1]) if size else 0,item.get('chain',''))
        if not ids or set(ids)!=set(record['games']):
            raise ValueError('IPA 中的游戏和打包记录不一致。')
    return version,ids


def game_manifest(info):
    raw=info.get('DMGameLibrary')
    if raw is None:
        return {}
    items=json.loads(raw) if isinstance(raw,str) else raw
    if not isinstance(items,dict) or not all(re.fullmatch('[A-F0-9]{16}',k) and
            isinstance(v,str) and re.fullmatch('[a-f0-9]{64}',v) for k,v in items.items()):
        raise ValueError('设备游戏清单无效，禁止安装。')
    return items


class UnknownFolders(ValueError):
    """Non-standard folders that look like game data; the UI asks before ignoring them."""
    def __init__(self,names):
        self.unknown=list(names)
        super().__init__('设备 ns2ios/games 下发现非标准名称的游戏目录：'+'、'.join(self.unknown)+'。请确认是否忽略并继续。')


async def folder_resources(fs,path):
    """Return (has_game_resources, fields) for one ns2ios/games/<name> folder."""
    row={}
    found=False
    rom=path+'/romfs.img'
    if await fs.exists(rom):
        info=await fs.stat(rom)
        if info['st_ifmt']=='S_IFREG':
            row['size']=int(info['st_size'])
            found=True
    msl=path+'/msl'
    if await fs.exists(msl) and (await fs.stat(msl))['st_ifmt']=='S_IFDIR':
        chains=[n[2:-4] for n in await fs.listdir(msl) if re.fullmatch(r'b-[a-fA-F0-9]+\.img',n)]
        if chains:
            row['chains']=chains
            found=True
    aoc=path+'/aoc'
    if await fs.exists(aoc) and (await fs.stat(aoc))['st_ifmt']=='S_IFDIR':
        if any(not n.startswith('.') for n in await fs.listdir(aoc)):
            found=True
    return found,row


async def inventory_for(fs,app,ignore_unknown=()):
    ignore_unknown={n.casefold() for n in (ignore_unknown or ())}
    required={tid:dict(stamp=value) for tid,value in game_manifest(app).items()}
    if not await fs.isdir('/Documents'):
        raise ValueError('无法核对设备文稿，禁止覆盖安装。')
    # Legacy builds have no complete program manifest. A save folder can be
    # the only remaining evidence after the player removed a large RomFS.
    saves=BASE+'/saves'
    if 'DMGameLibrary' not in app and await fs.exists(saves):
        if (await fs.stat(saves))['st_ifmt']=='S_IFDIR':
            for name in await fs.listdir(saves):
                if not re.fullmatch('[0-9a-fA-F]{16}',name):
                    continue
                path=saves+'/'+name
                if (await fs.stat(path))['st_ifmt']!='S_IFDIR':
                    continue
                if any(not n.startswith('.') for n in await fs.listdir(path)):
                    required.setdefault(name.upper(),{})
    folder=BASE+'/games'
    unknown=[]
    if await fs.exists(folder):
        if (await fs.stat(folder))['st_ifmt']!='S_IFDIR':
            raise ValueError('设备游戏目录异常，禁止覆盖安装。')
        for name in await fs.listdir(folder):
            if name.startswith('.'):
                continue
            path=folder+'/'+name
            info=await fs.stat(path)
            if info['st_ifmt']!='S_IFDIR':
                continue
            found,row=await folder_resources(fs,path)
            if not found:
                continue
            if re.fullmatch('[0-9a-fA-F]{16}',name):
                target=required.setdefault(name.upper(),{})
                target.update(row)
            elif name.casefold() not in ignore_unknown:
                unknown.append(name)
    if unknown:
        raise UnknownFolders(sorted(unknown))
    return required


def verify_coverage(ipa,required):
    from pack import FW,stamp,fingerprint
    version,ids=package(ipa)
    with ZipFile(ipa) as z:
        manifest=game_manifest(plistlib.loads(z.read('Payload/DmIOS.app/Info.plist')))
    if not manifest or set(manifest)!=set(ids):
        raise ValueError('安装包缺少完整的保护清单，请重新打包。')
    for tid,row in required.items():
        if tid not in ids:
            raise ValueError('安装包缺少设备旧游戏，已阻止覆盖安装：'+tid)
        size,chain=ids[tid]
        if ((row.get('size') and row['size']!=size) or (row.get('chains') and chain not in row['chains'])
                or (row.get('stamp') and row['stamp']!=manifest[tid])):
            raise ValueError('设备游戏版本与安装包不匹配，禁止安装：'+tid)
        if stamp(fingerprint(Path(ipa),FW+'DmGame'+tid+'.framework/'))!=manifest[tid]:
            raise ValueError('安装包中的游戏程序校验失败：'+tid)
    return version


async def observe(cache,inventory=False,ignore_unknown=()):
    from pymobiledevice3.usbmux import list_devices
    from pymobiledevice3.lockdown import create_using_usbmux
    from pymobiledevice3.services.installation_proxy import InstallationProxyService
    devices=[d for d in await list_devices() if d.connection_type=='USB']
    if len(devices)!=1:
        raise ValueError('覆盖更新时请只连接一台已信任的 USB 设备。')
    serial=devices[0].serial
    async with await create_using_usbmux(serial=serial,connection_type='USB',autopair=False,pairing_records_cache_folder=cache) as client:
        if not client.paired:
            raise ValueError('请先解锁设备并信任电脑。')
        async with InstallationProxyService(client) as proxy:
            apps=await proxy.get_apps(application_type='User')
        found=[(b,a) for b,a in apps.items() if matches(b,a) and a.get('CFBundleExecutable')=='DmIOS']
        if not found:
            raise LookupError('未找到已安装的 ns2ios，自动更新需要先安装一次。')
        if len(found)!=1:
            raise ValueError('未找到唯一的已安装 ns2ios，已停止自动覆盖。')
        bundle,app=found[0]
        team=(app.get('Entitlements') or {}).get('com.apple.developer.team-identifier')
        if not team or not app.get('UIFileSharingEnabled'):
            raise ValueError('无法核实原应用的签名团队或文件共享状态。')
        token=hashlib.sha256(json.dumps([serial,bundle,team]).encode()).hexdigest()
        required={}
        if inventory:
            from pymobiledevice3.services.house_arrest import HouseArrestService
            async with await HouseArrestService.create(client,bundle,documents_only=True) as fs:
                required=await inventory_for(fs,app,ignore_unknown)
        return dict(token=token,serial=serial,bundle=bundle,build=app.get('CFBundleVersion',''),required=required,
                    device=client.all_values.get('DeviceName',''))


async def deliver(fs,ids,library,stop):
    sent=[]
    kept=[]
    missing=[]
    for tid,(size,chain) in ids.items():
        if stop.exists():
            raise ValueError('已停止自动传输。')
        if await fs.exists(BASE+'/games/'+tid):
            kept.append(tid)
            continue
        game=next((g for g in library['games'] if g['id']==tid),None)
        folders=[d for d in game['data'] if d['size'] and (not size or d['size']==size)
                 and (not chain or 'b-'+chain+'.img' in d['shaders'])] if game else []
        if len(folders)!=1:
            missing.append(tid)
            continue
        emit(status='正在发送新增资源 · '+game['alias'])
        await send(fs,folders[0]['path'],False,stop.exists)
        sent.append(tid)
    return f'已核实安装版本。新增资源 {len(sent)} 款，保留设备已有目录 {len(kept)} 个。'+(
        '\n资源缺失、版本不匹配或来源不唯一，已跳过：'+'、'.join(missing) if missing else '')


async def run(args,cache):
    mode,ipa,*rest=args
    ignore=[a.split('=',1)[1] for a in rest if a.startswith('--ignore-unknown=') and a.split('=',1)[1]]
    rest=[a for a in rest if not a.startswith('--ignore-unknown=')]
    version,ids=package(ipa)
    if mode=='check':
        state=await asyncio.wait_for(observe(cache,inventory=True,ignore_unknown=ignore),45)
        if not rest or not rest[0] or state['token']!=rest[0]:
            raise ValueError('保护检查失效，设备或应用身份已变化。未调用 AltServer。')
        verify_coverage(ipa,state['required'])
        return dict(device=state['device'],token=state['token'],installed=state['build']==version,build=version)
    if mode!='sync':
        raise ValueError('未知操作')
    from pymobiledevice3.lockdown import create_using_usbmux
    from pymobiledevice3.services.house_arrest import HouseArrestService
    token,flag,*roots=rest
    stop=Path(flag)
    deadline=time.monotonic()+480
    while not stop.exists():
        try:
            state=await asyncio.wait_for(observe(cache),30)
        except LookupError:
            # InstallationProxy may temporarily omit the app during an upgrade.
            if time.monotonic()>=deadline:
                raise
            await asyncio.sleep(4)
            continue
        if state['token']!=token:
            raise ValueError('设备、应用标识或签名团队发生变化，未发送资源。')
        if state['build']==version:
            break
        if time.monotonic()>deadline:
            raise ValueError('未检测到目标构建号，请核对 AltServer 安装结果后重试。')
        await asyncio.sleep(4)
    else:
        raise ValueError('已停止等待。')
    emit(status='已核实目标构建号，正在比对设备游戏目录…')
    library=scan(roots)
    if library['errors']:
        raise ValueError('扫描异常，未发送文件，请检查扫描记录。')
    async with await create_using_usbmux(serial=state['serial'],connection_type='USB',autopair=False,pairing_records_cache_folder=cache) as client:
        async with await HouseArrestService.create(client,state['bundle'],documents_only=True) as fs:
            if not await fs.isdir('/Documents'):
                raise ValueError('找不到应用文稿。')
            return dict(message=await deliver(fs,ids,library,stop))


if __name__=='__main__':
    try:
        with tempfile.TemporaryDirectory() as temp:
            emit(**asyncio.run(run(sys.argv[1:],Path(temp))))
    except Exception as e:
        emit(error=str(e) or type(e).__name__)
