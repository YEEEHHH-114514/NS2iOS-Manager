"""Convert a user-supplied XCI/NSP into the library layout, using the local ns2ios packer engine.

The conversion engine (scripts, shell zip, prebuilt tools) is discovered under
<root>\\ns2ios-packer-data\\versions\\v*; nothing from it is copied into this app's
output.  Decryption keys are never bundled, read or logged here: the path the user
chooses is only handed to nxn_pack.py, which passes it to nx_extract.exe.

Two steps, the same split the original packer's library mode uses:

  1. nxn_pack.py <shell.zip> <game dir> -k <prod.keys> --tools <tools>
                 -o <out>/<name>.ipa --stop-after assemble --keep-work [options]
  2. shell_game_pack.py <game dir>/<tid>_pack <out>/ns2ios --library <library>
                        --shell <shell.zip>     (run in a hidden staging folder)
     The finished framework and game data are then moved into place in one rename,
     so an interrupted reconversion never destroys the previous result.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

WORK = re.compile(r'\[[0-9:]+\]\s+work folder:\s*(.+?)\s*$')
GAME = re.compile(r'\[[0-9:]+\]\s+game:\s*(.*)\s+\(([0-9A-Fa-f]{16})\)\s*$')
TID = re.compile(r'^([0-9A-Fa-f]{16})_pack$')
VERSION = re.compile(r'\d+')


def say(s):
    print('[%s] %s' % (time.strftime('%H:%M:%S'), s), flush=True)


def version_key(name):
    return tuple(map(int, VERSION.findall(name)))


def engine_in(version_dir):
    """The parts of one ns2ios-packer-data/versions/v* folder, or (None, why)."""
    if not version_dir.is_dir():
        return None, '版本目录不存在'
    shells = sorted(p for p in version_dir.glob('ns2ios-*.zip') if p.is_file())
    if not shells:
        return None, '缺少应用壳 ns2ios-*.zip'
    shell = max(shells, key=lambda p: p.stat().st_mtime_ns)
    sources = sorted((version_dir / 'src').glob('*/scripts/nxn_pack.py')) if (version_dir / 'src').is_dir() else []
    source = None
    for script in sources:
        root = script.parent.parent
        if (script.parent / 'shell_game_pack.py').is_file() and (root / 'dm' / 'games').is_dir():
            source = root
            break
    if source is None:
        return None, '缺少转换脚本源码（src/*/scripts/nxn_pack.py 与 dm/）'
    tools = version_dir / 'tools'
    if not tools.is_dir() or not (tools / 'nx_extract.exe').is_file():
        return None, '缺少预编译工具（tools/nx_extract.exe）'
    if not (tools / 'dmsh_xlate.exe').is_file():
        return None, '缺少预编译工具（tools/dmsh_xlate.exe）'
    return dict(version=version_dir.name, base=str(version_dir.parent.parent),
                shell=str(shell), source=str(source), tools=str(tools)), None


def find_engine(roots):
    """Pick the newest complete engine: given roots plus the engine bundled in this runtime."""
    best, problems = None, []
    seen = set()
    roots = list(roots or [])
    bundled = str(Path(__file__).resolve().parent)
    if not any(str(r).rstrip('\\/').lower() == bundled.rstrip('\\/').lower() for r in roots if r):
        roots.append(bundled)
    for root in roots:
        if not root:
            continue
        r = Path(root)
        if not r.is_dir():
            continue
        base = r
        if r.name.lower() == 'ns2ios-packer-data' and (r / 'versions').is_dir():
            base = r
        elif (r / 'ns2ios-packer-data').is_dir():
            base = r / 'ns2ios-packer-data'
        versions = base / 'versions'
        if not versions.is_dir():
            continue
        try:
            dirs = sorted((d for d in versions.iterdir() if d.is_dir()), key=lambda p: version_key(p.name), reverse=True)
        except OSError as e:
            problems.append('%s：%s' % (versions, e))
            continue
        for vdir in dirs:
            key = str(vdir.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            found, why = engine_in(vdir)
            if found:
                if best is None or version_key(found['version']) > version_key(best['version']):
                    best = found
            else:
                problems.append('%s（%s）' % (vdir, why))
    if best:
        return best
    detail = '；'.join(problems[:3])
    msg = '未找到转换引擎。请重新安装管理器（应自带 Runtime\\ns2ios-packer-data），或添加包含 ns2ios-packer-data 的目录（可先用 ns2ios-packer 下载一次版本与工具）'
    if detail:
        msg += '。已检查：' + detail
    return dict(error=msg)


def check_runtime():
    missing = []
    for name, label in (('lz4.block', 'lz4'), ('capstone', 'capstone'), ('fontTools.ttLib', 'fonttools'),
                        ('PIL.Image', 'pillow')):
        try:
            __import__(name)
        except Exception:
            missing.append(label)
    try:
        import compression.zstd  # noqa: F401  built in from Python 3.14
    except Exception:
        try:
            __import__('backports.zstd')
        except Exception:
            missing.append('zstd')
    if missing:
        raise ValueError('运行环境缺少依赖：' + ', '.join(missing))


def remove_path(path):
    path = Path(path)
    if not path.exists() and not path.is_symlink():
        return
    try:
        if path.is_symlink():
            path.unlink()
            return
        if getattr(path, 'is_junction', lambda: False)():
            os.rmdir(path)
            return
    except OSError:
        pass
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def folder_size(path):
    total = 0
    for base, dirs, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                total += os.lstat(os.path.join(base, name)).st_size
            except OSError:
                pass
    return total


def tidy_work(work):
    """Remove everything an earlier run can rebuild, leaving logs/ (mirrors nxn_pack.tidy)."""
    freed = 0
    root = work.resolve()
    for child in sorted(work.iterdir()):
        if child.name == 'logs':
            continue
        try:
            if child.parent.resolve() != root:
                continue
            size = 0
            if getattr(child, 'is_junction', lambda: False)():
                os.rmdir(child)
            elif child.is_symlink():
                child.unlink()
            elif child.is_dir():
                size = folder_size(child)
                shutil.rmtree(child)
            else:
                size = child.stat().st_size
                child.unlink()
        except OSError as e:
            print('[!] 无法移除 %s：%s' % (child.name, e), flush=True)
            continue
        freed += size
        say('已移除临时文件 %-12s %9.1f MB' % (child.name + ('/' if child.is_dir() else ''), size / 1048576))
    return freed


def run_stream(cmd, env):
    """Run a child with its combined output echoed live. Returns (code, work folder, error text, tail lines)."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            text=True, encoding='utf-8', errors='replace', bufsize=1, env=env)
    work, tid, name = None, None, None
    error, appending, tail = '', False, []
    for raw in proc.stdout:
        line = raw.rstrip('\r\n')
        print(line, flush=True)
        if line.strip():
            tail.append(line)
            if len(tail) > 8:
                tail.pop(0)
        m = WORK.match(line)
        if m:
            work = m.group(1)
        m = GAME.match(line)
        if m:
            name, tid = m.group(1).strip(), m.group(2).upper()
        t = TID.match(line.strip())
        if t:
            tid = t.group(1).upper()
        if line.startswith('[x] '):
            error = line[4:].strip()
            appending = True
        elif appending and line and not line.startswith(('[', '[!]')):
            error += '\n' + line
        elif line.startswith('['):
            appending = False
    code = proc.wait()
    return code, work, tid, name, error, tail


def write_result(path, data):
    if not path:
        return
    try:
        text = json.dumps({k: ('' if v is None else str(v)) for k, v in data.items()}, ensure_ascii=False, indent=1)
        Path(path).write_text(text, encoding='utf-8')
    except Exception as e:
        print('[!] 无法写入结果文件：%s' % e, flush=True)


def convert(game, keys, out, roots, result_path, options):
    result = {'ok': 'false'}
    work = None
    stage = None
    try:
        check_runtime()
        eng = find_engine(roots)
        if 'error' in eng:
            raise ValueError(eng['error'])
        say('转换引擎：%s（%s）' % (eng['version'], eng['base']))

        game = Path(game).resolve()
        if game.is_file():
            if game.suffix.lower() == '.nsz':
                raise ValueError('暂不支持 NSZ，请先解包为 NSP。')
            if game.suffix.lower() not in ('.xci', '.nsp'):
                raise ValueError('请选择 .xci / .nsp 文件或游戏文件夹：%s' % game)
            folder = game.parent
        elif game.is_dir():
            folder = game
        else:
            raise ValueError('找不到游戏文件或文件夹：%s' % game)
        keys = Path(keys).resolve()
        if not keys.is_file() or keys.stat().st_size == 0:
            raise ValueError('找不到有效的 prod.keys，请选择你自己准备的密钥文件：%s' % keys)
        out = Path(out).resolve()
        if out.exists() and not out.is_dir():
            raise ValueError('输出路径不是文件夹：%s' % out)
        out.mkdir(parents=True, exist_ok=True)

        shell_game = Path(eng['source']) / 'scripts' / 'shell_game_pack.py'
        nxn = Path(eng['source']) / 'scripts' / 'nxn_pack.py'
        env = dict(os.environ)
        env['PYTHONUTF8'] = '1'
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        env['PYTHONIOENCODING'] = 'utf-8'

        cmd = [sys.executable, '-B', '-X', 'utf8', str(nxn), eng['shell'], str(folder), '-k', str(keys),
               '--tools', eng['tools'], '-o', str(out / (folder.name + '.ipa')),
               '--stop-after', 'assemble', '--keep-work']
        for flag in ('force', 'no_shaders', 'allow_damaged', 'skip_oodle_check'):
            if options.get(flag):
                cmd.append('--' + flag.replace('_', '-'))
        say('第 1 步：解密并提取游戏，生成程序与数据（可能需要较长时间）…')
        code, work_text, tid, name, error, tail = run_stream(cmd, env)
        if code != 0:
            detail = error or '\n'.join(tail[-6:]) or ('退出码 %d' % code)
            raise ValueError('转换步骤失败：\n' + detail)
        if not work_text or not Path(work_text).is_dir():
            raise ValueError('转换脚本未报告工作目录，无法继续安装到游戏库。')
        work = Path(work_text)
        if not tid:
            m = TID.match(work.name)
            tid = m.group(1).upper() if m else ''
        if not tid:
            raise ValueError('无法从工作目录读取 Title ID：%s' % work.name)
        work = folder / (tid + '_pack') if work.name != tid + '_pack' else work
        if not (work / 'build' / 'patched' / 'main.patched.bin').is_file() or not list(work.glob('stage/Payload/*.app')):
            raise ValueError('转换没有生成完整的游戏程序：%s' % work)

        # Build into a hidden staging folder under the output, then publish with renames.
        stage = out / ('.ns2ios-convert-' + tid)
        remove_path(stage)
        stage.mkdir(parents=True)
        say('[stage] 6 library')
        say('第 2 步：把游戏写入本地游戏库与资源目录…')
        env2 = dict(env)
        cmd2 = [sys.executable, '-B', '-X', 'utf8', str(shell_game), str(work), str(stage),
                '--library', str(stage / 'ns2ios-library'), '--shell', eng['shell']]
        code2, work2, tid2, name2, error2, tail2 = run_stream(cmd2, env2)
        if code2 != 0:
            detail = error2 or '\n'.join(tail2[-6:]) or ('退出码 %d' % code2)
            raise ValueError('写入游戏库失败：\n' + detail)
        if tid2:
            tid = tid2
        if name2:
            name = name2
        fw_src = stage / 'ns2ios-library' / ('DmGame%s.framework' % tid)
        data_src = stage / 'ns2ios' / 'games' / tid
        if not fw_src.is_dir() or not data_src.is_dir():
            raise ValueError('写入游戏库后缺少程序模块或资源目录。')
        library = out / 'ns2ios-library'
        library.mkdir(parents=True, exist_ok=True)
        data_parent = out / 'ns2ios' / 'games'
        data_parent.mkdir(parents=True, exist_ok=True)
        fw_dst = library / fw_src.name
        data_dst = data_parent / tid
        remove_path(data_dst)
        os.replace(str(data_src), str(data_dst))
        remove_path(fw_dst)
        os.replace(str(fw_src), str(fw_dst))
        remove_path(stage)

        result.update(ok='true', title_id=tid, name=name or tid, version=eng['version'],
                      out=str(out), library=str(library), framework=str(fw_dst),
                      data=str(data_dst), work=str(work), logs=str(work / 'logs'))
        say('转换完成：%s（%s）' % (name or tid, tid))
        say('游戏程序：%s' % fw_dst)
        say('游戏数据：%s' % data_dst)

        if options.get('keep_work'):
            say('已保留中间文件：%s（下次转换可复用）' % work)
            result['kept'] = 'true'
        else:
            say('正在清理中间文件（只保留 logs 文件夹）…')
            freed = tidy_work(work)
            say('已清理 %.1f MB；日志保留在 %s' % (freed / 1048576, work / 'logs'))
            result['kept'] = 'false'
    except Exception as e:
        msg = str(e) or type(e).__name__
        if stage is not None and stage.exists():
            try:
                remove_path(stage)
            except OSError:
                pass
        result.update(ok='false', error=msg)
        if work is not None:
            result.update(work=str(work), logs=str(work / 'logs'))
            print('[x] ' + msg, flush=True)
            print('[!] 中间文件保留在 %s，修正后重新转换可直接复用。' % work, flush=True)
        else:
            print('[x] ' + msg, flush=True)
        write_result(result_path, result)
        return 1
    write_result(result_path, result)
    return 0


def main():
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors='replace')
        except Exception:
            pass
    ap = argparse.ArgumentParser(description='NS2iOS Manager conversion helper')
    ap.add_argument('--engine', nargs=argparse.REMAINDER, default=[], help='report the conversion engine found in these roots')
    ap.add_argument('--convert', default='', metavar='GAME', help='XCI/NSP file, or a folder holding the game files')
    ap.add_argument('--keys', default='', help="the user's prod.keys")
    ap.add_argument('--out', default='', help='output folder (gets ns2ios-library and ns2ios/games)')
    ap.add_argument('--result', default='', help='write the JSON result here')
    ap.add_argument('--root', action='append', default=[], help='scan root that may hold ns2ios-packer-data')
    ap.add_argument('--keep-work', action='store_true')
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--no-shaders', action='store_true')
    ap.add_argument('--allow-damaged', action='store_true')
    ap.add_argument('--skip-oodle-check', action='store_true')
    a = ap.parse_args()
    if a.engine or (a.engine == [] and not a.convert and sys.argv[1:2] == ['--engine']):
        roots = a.root or a.engine
        print(json.dumps(find_engine(roots), ensure_ascii=True))
        return 0
    if not a.convert:
        print('usage: convert.py --convert <game> --keys <prod.keys> --out <dir> --result <json> --root <dir>', file=sys.stderr)
        return 2
    options = dict(keep_work=a.keep_work, force=a.force, no_shaders=a.no_shaders,
                   allow_damaged=a.allow_damaged, skip_oodle_check=a.skip_oodle_check)
    return convert(a.convert, a.keys, a.out, a.root, a.result, options)


if __name__ == '__main__':
    sys.exit(main())
