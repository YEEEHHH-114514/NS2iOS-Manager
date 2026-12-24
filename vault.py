"""Local, versioned game modules. Never persist a resource image or a signing credential."""
import asyncio
import json
import os
import plistlib
from pathlib import Path
import re
import shutil
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

from library import scan, OUTPUT, ALIASES, ID, FRAME, read_small
from pack import APP, FW, BRAND, BUNDLE, entries, digest, stamp, fingerprint, pack

HOME=Path(__file__).resolve().parent/'GameLibrary'


def save_json(path,obj):
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        staged=Path(temp)/'index.json'
        staged.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
        os.replace(staged,path)


def signature(path,prefix):
    files=fingerprint(path,prefix)
    if prefix and 'dm/default-background.jpg' in files:
        files['dm/default-background.jpg']=digest(BRAND/'gradient.jpg')
    return stamp(files)


def keep(source,folder,prefix,suffix):
    if folder.is_symlink() or folder.is_junction():
        raise ValueError('永久库不能使用重定向目录。')
    folder.mkdir(parents=True,exist_ok=True)
    key=signature(source,prefix)
    dst=folder/(key+suffix)
    if dst.is_symlink() or dst.is_junction():
        raise ValueError('永久库中存在链接。')
    if dst.is_file():
        try:
            if signature(dst,prefix)==key:
                return dst
        except Exception:
            pass  # Rebuild from the verified external source, never trust broken data.
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        stage=Path(temp)/'archive'
        with ZipFile(stage,'x',ZIP_DEFLATED,compresslevel=3) as z:
            for rel,meta,f in entries(source,prefix):
                entry=ZipInfo(prefix+rel,meta.date_time)
                entry.compress_type=ZIP_DEFLATED
                entry.external_attr=meta.external_attr
                with z.open(entry,'w') as out:
                    shutil.copyfileobj(f,out,1024*1024)
        if signature(stage,prefix)!=key:
            raise ValueError('归档过程中源文件发生变化：'+str(source))
        os.replace(stage,dst)
    return dst


def details(path,tid):
    prefix=FW+'DmGame'+tid+'.framework/'
    if path.is_symlink() or path.parent.is_symlink() or path.parent.is_junction():
        raise ValueError('拒绝链接文件。')
    with ZipFile(path) as z:
        meta=json.loads(read_small(z,prefix+'game.json'))
        if meta['title_id'].upper()!=tid or not z.getinfo(prefix+'DmGame'+tid).file_size:
            raise ValueError('游戏清单与程序不一致。')
        identity=prefix+'romfs.id'
        size=None
        if identity in z.namelist():
            found=re.search(rb'\bsize=(\d+)',read_small(z,identity))
            size=int(found[1]) if found else None
    return dict(path=str(path),bundle=BUNDLE,version=meta.get('display_version') or '?',
                chain=meta.get('chain') or '',name=meta.get('name') or tid,
                archiveStamp=path.stem,size=size)


def import_history(root,home):
    """Import the chosen folder once, without registering it as a scan root."""
    root=Path(root)
    if not root.is_dir() or root.is_junction() or root.is_symlink():
        raise ValueError('请选择可读取的实际文件夹。')
    if home.is_symlink() or home.is_junction():
        raise ValueError('永久库不能是链接目录。')
    home.mkdir(exist_ok=True,parents=True)
    report=dict(found=0,accepted=0,added=0,duplicates=0,skipped=0,issues=[],titles=[])
    seen=set()
    def warn(e):
        report['issues'].append(str(e))
    for base,dirs,files in os.walk(root,onerror=warn):
        folder=Path(base)
        dirs[:]=sorted(d for d in dirs if d.casefold() not in ('gamelibrary','keys-firmware')
                       and not (folder/d).is_symlink() and not (folder/d).is_junction())
        for name in sorted(files):
            src=folder/name
            if src.suffix.lower()!='.ipa' or src.is_symlink():
                continue
            report['found']+=1
            try:
                with ZipFile(src) as z:
                    if APP+'Info.plist' not in z.namelist():
                        report['skipped']+=1
                        continue
                    info=plistlib.loads(read_small(z,APP+'Info.plist'))
                    if info.get('CFBundleIdentifier')!=BUNDLE or info.get('CFBundleExecutable')!='DmIOS':
                        report['skipped']+=1
                        continue
                    modules={}
                    for path in z.namelist():
                        match=FRAME.fullmatch(path)
                        if not match or not path.startswith(FW):
                            continue
                        tid=match[2].upper()
                        meta=json.loads(read_small(z,path))
                        prefix=FW+'DmGame'+tid+'.framework/'
                        if tid in modules or meta['title_id'].upper()!=tid or not z.getinfo(prefix+'DmGame'+tid).file_size:
                            raise ValueError('游戏程序或清单不匹配：'+tid)
                        modules[tid]=(prefix,ALIASES.get(tid) or meta.get('name') or tid)
                    if not modules:
                        report['skipped']+=1
                        continue
                # Validate the entire candidate before it can contribute any modules.
                for prefix,_ in modules.values():
                    signature(src,prefix)
                keep(src,home/'Shells','','.shell')
                for tid,(prefix,title) in modules.items():
                    before=set((home/tid).glob('*.module'))
                    saved=keep(src,home/tid,prefix,'.module')
                    report['duplicates' if saved in before else 'added']+=1
                    if tid not in seen:
                        seen.add(tid)
                        report['titles'].append(str(title))
                report['accepted']+=1
            except Exception as exc:
                warn(f'{src} · {exc}')
    if report['accepted'] or report['added']:
        report['issues'].extend(catalogue([],home)['errors'])
    return report


def catalogue(roots,home):
    if home.is_symlink() or home.is_junction():
        raise ValueError('永久库不能是链接目录。')
    home.mkdir(exist_ok=True,parents=True)
    result=scan(roots,include_history=True)
    games={g['id']:g for g in result['games']}
    issues=result['errors']
    index_path=home/'library.json'
    try:
        old=json.loads(index_path.read_text(encoding='utf8'))
    except (OSError,ValueError):
        old={}
    sources={}
    donors=[]
    for tid,g in games.items():
        for p in g['packages']:
            path=Path(p['path'])
            if path.is_file() and p['bundle']!=BUNDLE:
                issues.append('非 ns2ios 应用：'+str(path))
                continue
            sources.setdefault(tid,set()).add(path)
            if path.is_file():
                donors.append(path)
    records={}
    prior=old.get('sources',{})
    def store(path,folder,prefix,suffix):
        # A stat cache only avoids redundant imports. The module digest is
        # independently checked on every build, including cached IPA reuse.
        source=str(path)+'|'+prefix
        if path.is_file():
            stat=path.stat()
            tag=[stat.st_size,stat.st_mtime_ns]
            hit=prior.get(source,{})
            if hit.get('tag')==tag and re.fullmatch('[0-9a-f]{64}',hit.get('stamp','')):
                candidate=folder/(hit['stamp']+suffix)
                if candidate.is_file() and candidate.stat().st_mtime_ns==hit.get('saved'):
                    records[source]=hit
                    return candidate
        else:
            tag=None
        saved=keep(path,folder,prefix,suffix)
        records[source]=dict(tag=tag,stamp=saved.stem,saved=saved.stat().st_mtime_ns)
        return saved
    for tid,paths in sources.items():
        for path in sorted(paths):
            try:
                store(path,home/tid,FW+'DmGame'+tid+'.framework/','.module')
            except Exception as exc:
                target=result['warnings'] if OUTPUT in path.parts else issues
                target.append(f'{tid} 归档失败：{path} · {exc}')
    shell=None
    if donors:
        donor=max(donors,key=lambda p:p.stat().st_mtime_ns)
        shell=store(donor,home/'Shells','','.shell')
    else:
        shell=max((home/'Shells').glob('*.shell'),key=lambda p:p.stat().st_mtime_ns,default=None)
    if shell and (shell.is_symlink() or signature(shell,'')!=shell.stem):
        raise ValueError('备用应用壳校验失败，请重新导入原 IPA。')
    archived={}
    for folder in sorted(home.iterdir()):
        if not ID.fullmatch(folder.name) or not folder.is_dir():
            continue
        tid=folder.name.upper()
        for path in sorted(folder.glob('*.module')):
            try:
                if not re.fullmatch('[0-9a-f]{64}',path.stem):
                    raise ValueError('意外的归档文件名')
                archived.setdefault(tid,[]).append(details(path,tid))
            except Exception as exc:
                issues.append('归档损坏：'+str(path)+' · '+str(exc))
    for tid in set(old.get('games',{}))-set(archived):
        issues.append('永久库缺少程序，请重新添加旧 IPA：'+tid)
    if not issues:
        save_json(index_path,dict(format=1,games=archived,sources=records))
    for tid,items in archived.items():
        if not items:
            continue
        if tid not in games:
            name=items[0]['name']
            games[tid]=dict(id=tid,name=name,alias=ALIASES.get(tid,name),packages=[],
                            inputs=[],data=[],caches=[],state='永久库 · 缺本地资源')
        g=games[tid]
        if not g['packages'] and g['data']:
            g['state']='永久库 · 已找到资源'
        g['packages'].extend(items)
    result.update(games=list(games.values()),archived=len(archived),shell=str(shell) if shell else None)
    return result


def protect(index,required):
    by_id={g['id']:g for g in index['games']}
    problems=[]
    notes=[]
    for tid,req in required.items():
        game=by_id.get(tid)
        label=ALIASES.get(tid,tid)
        choices=[p for p in (game or {}).get('packages',[]) if p.get('archiveStamp')]
        if req.get('stamp'):
            choices=[p for p in choices if p['archiveStamp']==req['stamp']]
        if req.get('size'):
            choices=[p for p in choices if p['size']==req['size']]
        if req.get('chains'):
            choices=[p for p in choices if p['chain'] in req['chains']]
        if len(choices)!=1:
            reason='缺少匹配的旧程序' if not choices else '有多个候选版本，无法确定原程序'
            problems.append(f'{label}（{tid}）{reason}')
            continue
        game['packages']=choices
        notes.append(f"已保护 {label}  {choices[0]['version']} · 永久程序库")
    if problems:
        raise ValueError('已阻止覆盖安装。请点击「导入历史 IPA」，选择包含对应版本的备份文件夹后重试。\n'+'\n'.join(problems))
    return notes


def command(mode,roots,home=HOME):
    ignore=[]
    clean=[]
    for value in roots:
        if isinstance(value,str) and value.startswith('--ignore-unknown='):
            name=value.split('=',1)[1]
            if name:
                ignore.append(name)
        else:
            clean.append(value)
    roots=clean
    if mode=='--import-history':
        if len(roots)!=1:
            raise ValueError('请选择一个历史 IPA 文件夹。')
        return import_history(roots[0],home)
    required={}
    state=None
    if mode=='--protected-pack':
        import deploy
        with tempfile.TemporaryDirectory() as temp:
            state=asyncio.run(asyncio.wait_for(deploy.observe(Path(temp),inventory=True,ignore_unknown=ignore),45))
            required=state['required']
    index=catalogue(roots,home)
    if mode=='--archive':
        return index
    notes=protect(index,required)
    result=pack(lambda _:index,roots,OUTPUT,index['shell'])
    result['notes']=notes+result['notes']+['跳过不可用历史来源：'+w for w in index['warnings']]
    if state:
        deploy.verify_coverage(result['path'],required)
        result['guard']=state['token']
    return result
