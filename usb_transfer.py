"""Send only prepared game resources to a trusted USB device via Apple File Sharing."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
import uuid
import tempfile
import site

vendor=str(Path(__file__).resolve().parent/'Transfer')
sys.path.insert(0,vendor)
site.addsitedir(vendor)
BASE='/Documents/ns2ios'
BLOCK=1024*1024


def emit(**data):
    print(json.dumps(data,ensure_ascii=True),flush=True)


def resources(root):
    root=Path(root)
    if not re.fullmatch('[0-9a-fA-F]{16}',root.name) or root.is_symlink() or root.is_junction():
        raise ValueError('请选择游戏 ID 对应的本地资源目录。')
    rom=root/'romfs.img'
    if not rom.is_file() or not rom.stat().st_size:
        raise ValueError('未找到非空 romfs.img。')
    items=[rom]
    def fail(e):
        raise e
    for name in ('msl','aoc'):
        parent=root/name
        if parent.is_symlink() or parent.is_junction():
            raise ValueError('不传输链接目录。')
        if not parent.is_dir():
            continue
        for folder,dirs,files in os.walk(parent,onerror=fail):
            for entry in dirs:
                d=Path(folder)/entry
                if d.is_junction() or d.is_symlink():
                    raise ValueError('不传输链接目录。')
            items.extend(Path(folder)/f for f in sorted(files) if not f.startswith('.'))
    result=[]
    for p in items:
        rel=p.relative_to(root).as_posix()
        if (not p.is_file() or p.is_symlink() or p.suffix.lower() in
                ('.ipa','.exe','.keys','.nsp','.xci','.pem','.p12','.sav','.dll','.key')
                or 'save' in rel.lower().split('/') or ':' in rel or not p.resolve().is_relative_to(root.resolve())):
            raise ValueError('资源中包含非游戏数据或链接，已停止：'+rel)
        st=p.stat()
        result.append((rel,p,st.st_size,st.st_mtime_ns))
    return result


async def ensure_dir(fs,path):
    if not await fs.exists(path):
        await fs.makedirs(path)
    if (await fs.stat(path))['st_ifmt']!='S_IFDIR':
        raise ValueError('设备目标不是普通目录：'+path)


async def same(fs,remote,path,length):
    if not await fs.exists(remote):
        return False
    st=await fs.stat(remote)
    if st['st_ifmt']!='S_IFREG':
        raise ValueError('目标文件类型异常：'+remote)
    if st['st_size']!=length:
        return False
    # AFC exposes a native checksum. This is for transfer errors only.
    with path.open('rb') as f:
        local=hashlib.sha1()
        left=length
        while left:
            b=f.read(min(4*BLOCK,left))
            if not b:
                return False
            local.update(b)
            left-=len(b)
    return local.digest()==await fs.get_file_hash(remote)


async def send(fs,source,replace=False,cancel=lambda:False):
    source=Path(source)
    entries=resources(source)
    tid=source.name.upper()
    total=sum(x[2] for x in entries)
    plan=hashlib.sha256(json.dumps([(r,s,m) for r,p,s,m in entries]).encode()).hexdigest()[:16]
    for folder in (BASE,BASE+'/games',BASE+'/.transfer'):
        await ensure_dir(fs,folder)
    target=BASE+'/games/'+tid
    stage=BASE+'/.transfer/'+tid+'-'+plan
    backup=''
    exists=await fs.exists(target)
    if exists:
        await ensure_dir(fs,target)
        emit(status='正在比对设备上已有的资源…')
        for rel,path,size,_ in entries:
            if cancel():
                raise ValueError('已取消，原有游戏未改变。')
            if not await same(fs,target+'/'+rel,path,size):
                if not replace:
                    raise ValueError('设备上已有不同的游戏数据。确认需要更新后，勾选保留备份并替换。')
                break
        else:
            return '资源已存在且校验一致，无需重复传输。'
    await ensure_dir(fs,stage)
    done=0
    for number,(rel,path,size,mtime) in enumerate(entries,1):
        if cancel():
            raise ValueError('已暂停。再次发送该目录可继续。')
        remote=stage+'/'+rel
        d=stage
        for part in rel.split('/')[:-1]:
            d+='/'+part
            await ensure_dir(fs,d)
        pos=0
        if await fs.exists(remote):
            st=await fs.stat(remote)
            if st['st_ifmt']!='S_IFREG':
                raise ValueError('暂存文件类型异常。')
            if 0 < st['st_size'] <= size:
                emit(status='核对已传部分 · '+rel)
                if await same(fs,remote,path,st['st_size']):
                    pos=st['st_size']
        done+=pos
        previous=pos
        last=time.monotonic()
        label=f'{number}/{len(entries)}  ·  {rel}'
        emit(done=done,total=total,current=pos,length=size,status=label)
        if pos<size or not size:
            handle=await fs.fopen(remote,'a' if pos else 'w')
            try:
                with path.open('rb') as f:
                    f.seek(pos)
                    while pos<size:
                        if cancel():
                            raise ValueError('已暂停，进度保留在设备上。再次发送同一目录即可继续。')
                        chunk=f.read(min(BLOCK,size-pos))
                        if not chunk:
                            raise ValueError('传输期间源文件发生变化。')
                        await asyncio.wait_for(fs.fwrite(handle,chunk),90)
                        pos+=len(chunk)
                        done+=len(chunk)
                        now=time.monotonic()
                        if now-last>.35 or pos==size:
                            speed=(pos-previous)/max(now-last,.001)
                            emit(done=done,total=total,current=pos,length=size,status=label,
                                 speed=round(speed/BLOCK,2),eta=round((total-done)/speed))
                            previous=pos
                            last=now
            finally:
                await fs.fclose(handle)
            emit(status='正在校验 · '+label,verifying=True)
            if not await same(fs,remote,path,size):
                raise ValueError('文件校验未通过，将在下次发送时重新传输：'+rel)
        if path.stat().st_mtime_ns!=mtime or path.stat().st_size!=size:
            raise ValueError('传输期间资源发生变化，未发布。')
    if cancel():
        raise ValueError('已暂停，稍后可继续。')
    emit(status='正在将已校验的资源放入游戏目录…',verifying=True)
    if exists:
        backup=BASE+'/.transfer/backup-'+tid+'-'+uuid.uuid4().hex[:8]
        await fs.rename(target,backup)
    try:
        if await fs.exists(target):
            raise ValueError('目标目录发生变化，已停止。')
        await fs.rename(stage,target)
    except Exception:
        if backup:
            try:
                if not await fs.exists(target):
                    await fs.rename(backup,target)
            except Exception as e:
                raise ValueError('连接中断，旧资源保留在 '+backup) from e
        raise
    return '传输和校验完成。重新打开 ns2ios 查看游戏。'+(('\n旧资源备份：'+backup) if backup else '')


def matches(bundle,info):
    return ('ns2ios' in bundle.lower().split('.') or
            (info.get('CFBundleExecutable')=='DmIOS' and
             'ns2ios' in str(info.get('CFBundleDisplayName','')).lower()))


async def main(args):
    with tempfile.TemporaryDirectory(prefix='ns2ios-usb-') as cache:
        return await connect(args,Path(cache))


async def connect(args,cache):
    from pymobiledevice3.usbmux import list_devices
    from pymobiledevice3.lockdown import create_using_usbmux
    from pymobiledevice3.services.installation_proxy import InstallationProxyService
    from pymobiledevice3.services.house_arrest import HouseArrestService
    devs=[d for d in await list_devices() if d.connection_type=='USB']
    if not devs:
        raise ValueError('未发现 USB 设备。请用数据线连接 iPhone 或 iPad，解锁后信任电脑，并确认 Apple 设备或 iTunes 能看到它。')
    if args[0]=='list':
        results=[]
        issues=[]
        for dev in devs:
            try:
                async with await create_using_usbmux(serial=dev.serial,connection_type='USB',autopair=False,pairing_records_cache_folder=cache) as client:
                    if not client.paired:
                        issues.append('请在设备上确认信任这台电脑。')
                        continue
                    async with InstallationProxyService(client) as proxy:
                        apps=await proxy.get_apps(application_type='User')
                    for bundle,app in apps.items():
                        if not matches(bundle,app):
                            continue
                        async with await HouseArrestService.create(client,bundle,documents_only=True) as fs:
                            if not await fs.isdir('/Documents'):
                                raise ValueError('无法读取此应用的共享文稿。')
                        results.append(dict(serial=dev.serial,bundle=bundle,
                            name=str(client.all_values.get('DeviceName') or client.product_type or 'Apple 设备')+'  ·  USB  ·  '+bundle))
            except Exception as e:
                issues.append(str(e) or type(e).__name__)
        if not results:
            raise ValueError('没有找到可共享文件的 ns2ios，请检查设备信任和客户端安装状态。\n'+'\n'.join(issues))
        return dict(devices=results)
    _,serial,bundle,source,replace,stop=args
    if serial not in {d.serial for d in devs}:
        raise ValueError('设备已断开，请重新检测。')
    async with await create_using_usbmux(serial=serial,connection_type='USB',autopair=False,pairing_records_cache_folder=cache) as client:
        if not client.paired:
            raise ValueError('请先在 iPad 上信任这台电脑。')
        async with InstallationProxyService(client) as proxy:
            apps=await proxy.get_apps(application_type='User')
        if bundle not in apps or not matches(bundle,apps[bundle]):
            raise ValueError('目标应用已改变，请重新检测。')
        async with await HouseArrestService.create(client,bundle,documents_only=True) as fs:
            if not await fs.isdir('/Documents'):
                raise ValueError('无法打开共享文稿。')
            return dict(message=await send(fs,source,replace=='1',Path(stop).exists))


if __name__=='__main__':
    try:
        task=main(sys.argv[1:])
        emit(**asyncio.run(asyncio.wait_for(task,35) if sys.argv[1]=='list' else task))
    except TimeoutError:
        emit(error='设备响应超时，请检查数据线并保持设备解锁。')
    except ConnectionRefusedError:
        emit(error='无法连接 Apple Mobile Device Service。请先安装或启动 Apple 设备或 iTunes。')
    except Exception as exc:
        emit(error=str(exc) or type(exc).__name__)
