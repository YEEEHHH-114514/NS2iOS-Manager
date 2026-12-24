"""Assemble library IPAs exclusively from existing app and game bundles."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

APP = 'Payload/DmIOS.app/'
FW = APP+'Frameworks/'
BUNDLE = 'org.nxnative.ns2ios'
BRAND=Path(__file__).resolve().parent/'Brand'
OLD_ICON_CATALOG='292fca42ff7bdfe581e61052e47cfa1f674bb11ef43cb9d81cffc7d6cee5853e'


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def version(value):
    return tuple(map(int,re.findall(r'\d+',value)))


def checked(name):
    if ('\\' in name or ':' in name or any(s in ('','.','..') for s in name.rstrip('/').split('/'))):
        raise ValueError('异常文件路径：'+name)
    if name.lower().endswith(('.keys','.xci','.nsp','.ipa','.img','.mobileprovision')):
        raise ValueError('程序包中含有不应打包的文件：'+name)
    return name


def entries(source, prefix):
    """Yield a safe relative path, original metadata and readable stream."""
    if source.is_dir():
        def failed(e):
            raise e
        for base, dirs, names in os.walk(source,onerror=failed):
            dirs.sort()
            for n in dirs+names:
                path=Path(base)/n
                if path.is_symlink() or path.is_junction():
                    raise ValueError('游戏模块中含有链接：'+str(path))
            for n in sorted(names):
                path=Path(base)/n
                rel=checked(path.relative_to(source).as_posix())
                info=ZipInfo.from_file(path,rel)
                with path.open('rb') as f:
                    yield rel,info,f
        return
    with ZipFile(source) as z:
        seen=set()
        for info in sorted(z.infolist(),key=lambda x:x.filename):
            name=info.filename
            if info.is_dir() or not name.startswith(prefix):
                continue
            if not prefix and (not name.startswith(APP) or name.startswith(FW+'DmGame')):
                continue
            rel=checked(name[len(prefix):])
            if rel.casefold() in seen or (info.external_attr>>16)&0o170000 == 0o120000:
                raise ValueError('程序包中含有重复路径或链接：'+name)
            seen.add(rel.casefold())
            with z.open(info) as f:
                yield rel,info,f


def fingerprint(source,prefix):
    hashes={}
    for rel,_,stream in entries(source,prefix):
        hashes[rel]=hashlib.file_digest(stream,'sha256').hexdigest()
    if prefix:
        required={'Info.plist','game.json',prefix.rstrip('/').split('/')[-1][:-10]}
    else:
        required={APP+'Info.plist',APP+'DmIOS',APP+'dm/shell_info.txt'}
    if not required.issubset(hashes):
        raise ValueError('程序包结构不完整：'+str(source)+'  '+str(required-hashes.keys()))
    return hashes


def stamp(hashes):
    return hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()


def theme_resources(info, hashes):
    """Produce the bundle resources without editing a source IPA or any game executable."""
    if APP+'dm/default-background.jpg' not in hashes:
        return {}
    # The v59 shell catalog contains only the former app icon. Preserve unrelated catalogs.
    if hashes.get(APP+'Assets.car')==OLD_ICON_CATALOG:
        del hashes[APP+'Assets.car']
    gradient=(BRAND/'gradient.jpg').read_bytes()
    changes={n:gradient for n in hashes if n.endswith('/dm/default-background.jpg')}
    for name,size in [('20x20@2x',40),('20x20@3x',60),('29x29@2x',58),('29x29@3x',87),
                      ('40x40@2x',80),('40x40@3x',120),('60x60@2x',120),('60x60@3x',180),
                      ('76x76',76),('76x76@2x~ipad',152),('83.5x83.5@2x~ipad',167)]:
        changes[APP+'AppIcon'+name+'.png']=(BRAND/f'NS-{size}.png').read_bytes()
    for suffix in ('','~ipad'):
        files=['AppIcon20x20','AppIcon29x29','AppIcon40x40','AppIcon60x60']
        if suffix:
            files+=['AppIcon76x76','AppIcon83.5x83.5']
        icons=info.setdefault('CFBundleIcons'+suffix,{})
        icons['CFBundlePrimaryIcon']=dict(CFBundleIconFiles=files)
    return changes


def apply_theme(shell, hashes, selected):
    # Legacy shells without a default background still need the device manifest.
    with ZipFile(shell) as z:
        info=plistlib.loads(z.read(APP+'Info.plist'))
    changes=theme_resources(info, hashes)
    for name,data in changes.items():
        hashes[name]=hashlib.sha256(data).hexdigest()
    # A stable content-based build marker lets USB observation distinguish an
    # existing installation from the specific package awaiting installation.
    info.pop('CFBundleVersion',None)
    # Returned by InstallationProxy even if the user later removes a game's data.
    info['DMGameLibrary']=json.dumps({tid:item['stamp'] for tid,item in selected.items()},
                                     sort_keys=True,separators=(',',':'))
    hashes[APP+'Info.plist']=hashlib.sha256(plistlib.dumps(info)).hexdigest()
    marker=int(stamp(hashes)[:16],16)%90000000+10000000
    info['CFBundleVersion']=f'{marker//10000}.{marker//100%100}.{marker%100}'
    changes[APP+'Info.plist']=plistlib.dumps(info,sort_keys=False)
    hashes[APP+'Info.plist']=hashlib.sha256(changes[APP+'Info.plist']).hexdigest()
    return changes


def shell_for(roots, packages):
    local=[]
    for root in roots:
        versions=Path(root)/'ns2ios-packer-data'/'versions'
        local.extend(versions.glob('v*/ns2ios-*.zip'))
    if local:
        return max(local,key=lambda p:version(p.parent.name))
    ipas={Path(p['path']) for p in packages if p['path'].lower().endswith('.ipa')}
    if not ipas:
        raise ValueError('找不到应用壳，请添加包含 ns2ios-packer-data 或现有库模式 IPA 的目录。')
    return max(sorted(ipas),key=lambda p:p.stat().st_mtime_ns)


def bundled_shell():
    versions=Path(__file__).resolve().parent/'ns2ios-packer-data'/'versions'
    shells=list(versions.glob('v*/ns2ios-*.zip'))
    return max(shells,key=lambda p:version(p.parent.name)) if shells else None


def publish(dest, shell, selected, hashes):
    # Publish a complete directory in a single rename. Never replace old packages.
    changes=apply_theme(shell,hashes,selected)
    target=dest/('library-'+stamp(hashes)[:20])
    result=target/'ns2ios.ipa'
    if target.exists():
        record=json.loads((target/'manifest.json').read_bytes())
        if record['stamp']!=stamp(hashes) or digest(result)!=record['sha256']:
            raise ValueError('已有输出校验失败，请先将该目录移走：'+str(target))
        return result,True
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        stage=Path(temp)/'bundle'
        stage.mkdir()
        ipa=stage/'ns2ios.ipa'
        with ZipFile(ipa,'x',ZIP_DEFLATED,compresslevel=3) as z:
            for source,prefix in [(shell,'')]+[(x['source'],x['prefix']) for x in selected.values()]:
                for rel,old,stream in entries(source,prefix):
                    if prefix+rel in changes or prefix+rel not in hashes:
                        continue
                    info=ZipInfo(prefix+rel,old.date_time)
                    info.compress_type=ZIP_DEFLATED
                    info.external_attr=old.external_attr
                    if rel.split('/')[-1] in ('DmIOS',prefix.rstrip('/').split('/')[-1][:-10]):
                        info.external_attr=0o100755<<16
                    with z.open(info,'w') as dst:
                        shutil.copyfileobj(stream,dst,1024*1024)
            for name,data in changes.items():
                z.writestr(name,data)
        with ZipFile(ipa) as z:
            if set(z.namelist())!=hashes.keys():
                raise ValueError('打包期间文件列表发生变化，请重试。')
            for name,h in hashes.items():
                with z.open(name) as f:
                    if hashlib.file_digest(f,'sha256').hexdigest()!=h:
                        raise ValueError('输出内容校验失败：'+name)
        record=dict(stamp=stamp(hashes),sha256=digest(ipa),shell=str(shell),
                    games={tid:{k:str(v) for k,v in item.items() if k!='prefix'} for tid,item in selected.items()})
        (stage/'manifest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8')
        stage.rename(target)
    return result,False


def pack(scan,roots,output,backup_shell=None):
    if not roots or not Path(roots[0]).is_dir():
        raise ValueError('请先添加一个可写工作目录。')
    dest=Path(roots[0])/output
    if dest.is_symlink() or dest.is_junction():
        raise ValueError('输出目录不能为链接。')
    current=scan(roots)
    if current['errors']:
        raise ValueError('扫描有异常，为防漏打已停止：\n'+'\n'.join(current['errors'][:5]))
    games=current['games']
    packages=[p for g in games for p in g['packages']]
    if not packages:
        raise ValueError('未找到可复用的 IPA 或 DmGame 游戏模块。仅有 IMG、缓存或原始镜像无法生成游戏程序。')
    try:
        shell=shell_for(roots,packages)
    except ValueError:
        if backup_shell:
            shell=Path(backup_shell)
        else:
            shell=bundled_shell()
            if not shell:
                raise
    with ZipFile(shell) as z:
        plist=plistlib.loads(z.read(APP+'Info.plist'))
        if plist.get('CFBundleIdentifier')!=BUNDLE or plist.get('CFBundleExecutable')!='DmIOS':
            raise ValueError('应用壳标识不兼容：'+str(shell))
    hashes=fingerprint(shell,'')
    selected={}
    notes=[]
    for g in games:
        tid=g['id']
        if not g['packages']:
            notes.append('未加入：'+g['alias']+'（缺少已转换的游戏程序）')
            continue
        if g['state']!='程序与资源齐全':
            notes.append(g['alias']+'：'+g['state']+'，已保留程序')
        prefix=FW+'DmGame'+tid+'.framework/'
        candidates=g['packages']
        versions={p['version'] for p in candidates}
        if len(versions)>1 and not all(re.fullmatch(r'v?\d+(\.\d+)*',v) for v in versions):
            raise ValueError('无法判断版本先后，请只保留一个版本：'+g['alias'])
        newest=max(version(v) for v in versions)
        for p in candidates:
            if version(p['version'])!=newest:
                continue
            src=Path(p['path'])
            if src.is_file() and p['bundle']!=BUNDLE:
                raise ValueError('应用标识不一致：'+str(src))
            content=fingerprint(src,prefix)
            if 'dm/default-background.jpg' in content:
                content['dm/default-background.jpg']=digest(BRAND/'gradient.jpg')
            if p.get('archiveStamp') and stamp(content)!=p['archiveStamp']:
                raise ValueError('永久库模块校验失败：'+tid)
            if tid in selected:
                if selected[tid]['stamp']!=stamp(content):
                    raise ValueError('同版本模块内容冲突，请移出不需要的来源后重试：\n'+str(selected[tid]['source'])+'\n'+str(src))
                continue
            selected[tid]=dict(source=src,prefix=prefix,version=p['version'],chain=p['chain'],stamp=stamp(content))
            hashes.update({prefix+k:v for k,v in content.items()})
        if len(versions)>1:
            notes.append(g['alias']+'：已选择 '+selected[tid]['version']+'，请核对对应资源版本')
    if len({x['chain'] for x in selected.values() if x['chain']})>1:
        notes.append('游戏使用不同着色器版本，需在 iPad 上验证兼容性。')
    dest.mkdir(exist_ok=True)
    path,cached=publish(dest,shell,selected,hashes)
    return dict(path=str(path),cached=cached,count=len(selected),notes=notes,
                games=[g['alias']+'  '+selected[g['id']]['version'] for g in games if g['id'] in selected])
