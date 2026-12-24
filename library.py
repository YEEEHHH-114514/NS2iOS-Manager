"""Index existing artifacts. Game images and executable modules are never extracted."""
import json
import os
from pathlib import Path
import plistlib
import re
import sys
from zipfile import ZipFile

ID = re.compile(r'[0-9A-Fa-f]{16}')
ALIASES = {'010062B01525C000':'女神异闻录4 黄金版', '010051F0207B2000':'朋友收集：梦想生活',
           '01006F8002326000':'集合啦！动物森友会'}
FRAME = re.compile(r'Payload/([^/]+\.app)/Frameworks/DmGame([0-9a-fA-F]{16})\.framework/game.json')
LOOSE = re.compile(r'DmGame([0-9a-fA-F]{16})\.framework')
OUTPUT = 'NS2iOS-Output'


def read_small(z, name):
    info = z.getinfo(name)
    if info.file_size > 2**20:
        raise ValueError('清单过大')
    return z.read(info)


def scan(roots,include_history=False):
    games, errors, ipas, seen = {}, [], set(), set()
    warnings=[]

    def get(tid):
        return games.setdefault(tid, dict(id=tid, name='', packages=[], data=[], inputs=[], caches=[]))

    def issue(path, error):
        optional=include_history and OUTPUT.casefold() in {p.casefold() for p in Path(str(path)).parts}
        (warnings if optional else errors).append(f'{path}  ·  {error}')

    def add_input(path):
        match=re.search(r'(?<![a-fA-F0-9])[a-fA-F0-9]{16}(?![a-fA-F0-9])',path.name)
        get(match[0].upper() if match else str(path))['inputs'].append(str(path))

    def ipa(path):
        with ZipFile(path) as z:
            for name in z.namelist():
                match = FRAME.fullmatch(name)
                if not match:
                    continue
                app, tid = match.groups()
                tid = tid.upper()
                try:
                    meta = json.loads(read_small(z, name))
                    if meta['title_id'].upper() != tid:
                        raise ValueError('清单和程序 ID 不一致')
                    if not z.getinfo(name[:-9] + 'DmGame' + match[2]).file_size:
                        raise ValueError('程序为空')
                    info = plistlib.loads(read_small(z, f'Payload/{app}/Info.plist'))
                    g = get(tid)
                    names = meta.get('names') or {}
                    g['name'] = names.get('zh-Hans') or names.get('zh-CN') or meta.get('name') or tid
                    g['packages'].append(dict(path=str(path), version=meta.get('display_version') or '?',
                        chain=meta.get('chain') or '', bundle=info.get('CFBundleIdentifier','')))
                    ipas.add(path)
                except Exception as e:
                    issue(f'{path} / {tid}', e)

    def data(folder, tid):
        rom = folder / 'romfs.img'
        shaders = [p for p in (folder / 'msl').glob('*.img') if p.stat().st_size]
        get(tid)['data'].append(dict(path=str(folder), size=rom.stat().st_size if rom.is_file() else 0,
            shaders=[p.name for p in shaders], dlc=(folder / 'aoc').is_dir()))

    for root in roots:
        # Only the two managed roots have fixed roles. Explicit legacy imports
        # can still contain both kinds of files in the same tree.
        here=Path(root)
        mode=here.name.lower() if (here.parent/'Games').is_dir() and (here.parent/'Converted').is_dir() else ''
        if not Path(root).is_dir():
            issue(root, '找不到目录')
            continue
        for base, dirs, files in os.walk(root, onerror=lambda e: issue(e.filename, e.strerror)):
            folder = Path(base)
            if folder in seen:
                dirs.clear()
                continue
            seen.add(folder)
            dirs[:] = [d for d in dirs if not d.startswith('.') and d.lower() not in
                       {'ns2ios-packer-data', '' if include_history else OUTPUT.lower(), 'save', 'runtime', 'gamelibrary', 'keys-firmware', '$recycle.bin', 'system volume information'}
                       and not (folder/d).is_junction() and not (folder/d).is_symlink()]
            if mode=='games':
                for f in files:
                    path=folder/f
                    if not path.is_symlink() and path.suffix.lower() in {'.xci','.nsp'}:
                        add_input(path)
                continue
            tid = folder.name.upper()
            try:
                match = LOOSE.fullmatch(folder.name)
                if match:
                    dirs.clear()
                    try:
                        tid = match[1].upper()
                        manifest = folder/'game.json'
                        if manifest.stat().st_size > 2**20:
                            raise ValueError('游戏清单过大')
                        meta = json.loads(manifest.read_bytes())
                        if meta['title_id'].upper()!=tid or not (folder/folder.stem).stat().st_size:
                            raise ValueError('模块 ID 不符或程序为空')
                        g=get(tid)
                        g['name']=meta.get('name') or tid
                        g['packages'].append(dict(path=str(folder), version=meta.get('display_version') or '?',
                            chain=meta.get('chain') or '', bundle='独立游戏模块'))
                    except Exception as e:
                        issue(folder,e)
                    continue
                if ID.fullmatch(tid):
                    if folder.parent.name.lower() == 'ns2ios-shader-cache':
                        if any(folder.glob('*.img')):
                            get(tid)['caches'].append(str(folder))
                        dirs.clear()
                        continue
                    if folder.parent.name.lower() == 'games' or (folder/'romfs.img').exists():
                        data(folder, tid)
                        dirs.clear()
                        continue
                if (folder/'romfs.img').is_file() and folder.name.lower().endswith('_data'):
                    issue(folder, '单游戏数据，请人工确认所属游戏')
                    dirs.clear()
            except OSError as e:
                issue(folder, e)
            for f in files:
                path = folder/f
                try:
                    if path.is_symlink():
                        continue
                    if path.suffix.lower() == '.ipa':
                        ipa(path)
                    elif mode!='converted' and path.suffix.lower() in {'.xci','.nsp'}:
                        add_input(path)
                except Exception as e:
                    issue(path, e)

    for g in games.values():
        g['data'].sort(key=lambda d:(not Path(d['path']).is_relative_to(Path(roots[0])),d['path']))
        g['packages'].sort(key=lambda p: p['path'])
        g['name'] = g['name'] or (Path(g['inputs'][0]).stem if g['inputs'] else g['id'])
        g['alias'] = ALIASES.get(g['id'], g['name'])
        valid = [d for d in g['data'] if d['size']]
        if g['packages'] and valid:
            chains = {'b-'+p['chain']+'.img' for p in g['packages'] if p['chain']}
            g['state'] = '程序与资源齐全' if any(chains.intersection(d['shaders']) for d in valid) else '需核对着色器'
        elif g['packages']:
            g['state'] = '缺本地资源'
        elif valid:
            g['state'] = '缺游戏程序'
        elif g['inputs']:
            g['state'] = '仅有原文件'
        else:
            g['state'] = '仅缓存或残缺数据'
    return dict(games=sorted(games.values(), key=lambda g: (not g['packages'],g['name'])),
                errors=errors,warnings=warnings,count=len(ipas))


def export(source, destination):
    """Create a new local copy, never replacing an existing game or a save."""
    import shutil
    import tempfile
    import hashlib
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not destination.is_dir() or destination.is_relative_to(source):
        raise ValueError('请选择源目录之外的目标文件夹')
    if source.is_file() and source.suffix.lower() == '.ipa':
        target = destination/source.name
        files = [(source, Path(source.name))]
    elif source.is_dir() and ID.fullmatch(source.name) and (source/'romfs.img').is_file():
        target = destination/'ns2ios'/'games'/source.name
        files = [(source/'romfs.img', Path('romfs.img'))]
        for name in ('msl','aoc'):
            d = source/name
            if d.is_symlink() or d.is_junction():
                raise ValueError('不导出链接目录')
            if d.is_dir():
                for base, dirs, items in os.walk(d, onerror=lambda e: sys.exit(str(e))):
                    if any((Path(base)/n).is_symlink() or (Path(base)/n).is_junction() for n in dirs):
                        raise ValueError('不导出链接目录')
                    files.extend((Path(base)/n, (Path(base)/n).relative_to(source)) for n in items)
    else:
        raise ValueError('请选择 IPA 或含 romfs.img 的游戏目录')
    if target.exists() or not target.resolve().is_relative_to(destination):
        raise ValueError('目标已存在或指向外部目录，请另选空目录')
    if any(p.is_symlink() or not p.is_file() for p, _ in files):
        raise ValueError('文件不可用或包含链接')
    if sum(p.stat().st_size for p,_ in files) > shutil.disk_usage(destination).free:
        raise ValueError('目标磁盘空间不足')
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        for p, rel in files:
            out = Path(temp)/rel
            out.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            with p.open('rb') as inp, out.open('xb') as dst:
                while block := inp.read(2**20):
                    digest.update(block)
                    dst.write(block)
            with out.open('rb') as check:
                if hashlib.file_digest(check,'sha256').digest() != digest.digest():
                    raise IOError('副本校验失败')
        # Windows rename fails if another process has created the target.
        (Path(temp)/source.name if source.is_file() else Path(temp)).rename(target)
    return str(target)


if __name__ == '__main__':
    import capstone, lz4.block, fontTools.ttLib, PIL.Image, compression.zstd
    if sys.argv[1:2] in (['--pack'],['--protected-pack'],['--archive'],['--import-history']):
        try:
            sys.path.insert(0,str(Path(__file__).resolve().parent))
            from vault import command
            print(json.dumps(command(sys.argv[1],sys.argv[2:])))
        except Exception as e:
            reason=str(e) or type(e).__name__
            data=dict(error=reason,errors=[reason],games=[],count=0)
            unknown=getattr(e,'unknown',None)
            if unknown:
                data['confirm']=list(unknown)
            print(json.dumps(data))
    elif sys.argv[1:2] == ['--export']:
        try:
            print(json.dumps(dict(path=export(*sys.argv[2:]))))
        except Exception as e:
            print(json.dumps(dict(error=str(e))))
    else:
        print(json.dumps(scan(sys.argv[1:]), ensure_ascii=True))
