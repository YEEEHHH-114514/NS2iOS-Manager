"""Inspect the user's Keys-Firmware folder: presence and structural validity only.

This check never decrypts anything and never prints key values.  It looks for
prod.keys, title.keys and a firmware set (a folder of .nca files or a .zip that
contains them), validates their format / required entries / NCA file-name
hashes, and reports a flat JSON dictionary for the Manager UI.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile, BadZipFile

HEX = re.compile(r'^[0-9a-fA-F]+$')
KEY_NAME = re.compile(r'^[a-z0-9_]+$')
NCA_NAME = re.compile(r'^([0-9a-fA-F]{32})(\.cnmt)?\.nca$', re.IGNORECASE)
VERSION = re.compile(r'(\d+\.\d+(?:\.\d+)?)')
MAX_FILE = 2 * 1024 * 1024

# Keys needed by the common Switch NCA decryption paths.  Derived per-generation
# keys are checked separately below.
CORE_KEYS = ['header_key', 'aes_kek_generation_source', 'aes_key_generation_source',
             'key_area_key_application_source', 'titlekek_source',
             'master_key_00', 'key_area_key_application_00', 'titlekek_00']
GEN_PARTS = ('master_key_', 'key_area_key_application_', 'titlekek_')
STATE_WORD = {'ok': '正常', 'missing': '缺失', 'invalid': '无效'}


def expected_len(name):
    if name in ('header_key', 'header_key_source'):
        return 32
    if re.fullmatch(r'bis_key(_source)?_0[0-3]', name):
        return 32
    if name == 'eticket_rsa_keypair':
        return 528
    if name == 'ssl_rsa_key':
        return 256
    if name in ('sd_card_custom_storage_key_source', 'sd_card_nca_key_source', 'sd_card_save_key_source'):
        return 32
    if name.startswith(('mariko_master_kek_source_', 'master_kek_source_')):
        return 17
    return 16


def find_files(base, filename):
    hits = []
    try:
        for cur, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d.lower() != '$recycle.bin']
            for f in files:
                if f.lower() == filename:
                    hits.append(Path(cur) / f)
    except OSError:
        pass
    return sorted(hits, key=lambda p: (len(p.parts), str(p).lower()))


def check_prod(base):
    hits = find_files(base, 'prod.keys')
    out = dict(state='missing', info='未找到 prod.keys', brief='缺失', warnings=[])
    if not hits:
        return out
    path = hits[0]
    if len(hits) > 1:
        out['warnings'].append('发现多份 prod.keys，已检查：%s' % path.name)
    try:
        raw = path.read_bytes()
    except OSError as e:
        out.update(state='invalid', info='无法读取 prod.keys：%s' % e, brief='无法读取')
        return out
    if not raw:
        out.update(state='invalid', info='prod.keys 是空文件', brief='空文件')
        return out
    if len(raw) > MAX_FILE or b'\x00' in raw:
        out.update(state='invalid', info='prod.keys 不是有效的文本密钥文件', brief='格式错误')
        return out
    text = raw.decode('utf-8-sig', errors='replace')
    entries, bad, dups = set(), [], 0
    for no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if '=' not in line:
            bad.append('第 %d 行缺少 =' % no)
            continue
        name, value = line.split('=', 1)
        name, value = name.strip().lower(), value.strip()
        if not KEY_NAME.fullmatch(name):
            bad.append('第 %d 行密钥名无效' % no)
            continue
        if not HEX.fullmatch(value) or len(value) % 2:
            bad.append('第 %d 行 %s 的值不是有效的十六进制' % (no, name))
            continue
        size = len(value) // 2
        want = expected_len(name)
        if size != want:
            bad.append('第 %d 行 %s 长度应为 %d 字节，实际 %d 字节' % (no, name, want, size))
            continue
        if name in entries:
            dups += 1
        entries.add(name)
    gens = []
    for gen in range(64):
        tag = '%02x' % gen
        if all(p + tag in entries for p in GEN_PARTS):
            gens.append(gen)
    maxgen = max(gens) if gens else None
    missing = [k for k in CORE_KEYS if k not in entries]
    out['path'] = str(path)
    out['count'] = str(len(entries))
    out['maxgen'] = '' if maxgen is None else '0x%02x' % maxgen
    if bad:
        out.update(state='invalid', brief='格式错误',
                   info='prod.keys 有 %d 处格式问题：%s' % (len(bad), '；'.join(bad[:3])))
        return out
    if not entries:
        out.update(state='invalid', info='prod.keys 中没有任何密钥', brief='无密钥')
        return out
    if missing:
        out.update(state='invalid', brief='缺少必需项',
                   info='prod.keys 缺少必需密钥：%s' % ', '.join(missing))
        return out
    if maxgen is None:
        out.update(state='invalid', brief='缺少密钥代',
                   info='prod.keys 中没有完整的密钥代（master_key / key_area_key_application / titlekek）')
        return out
    note = '；最高完整密钥代 0x%02x' % maxgen
    if dups:
        note += '；忽略 %d 个重复项' % dups
    out.update(state='ok', brief='0x%02x' % maxgen,
               info='%d 项密钥，格式与必需项检查通过%s' % (len(entries), note))
    return out


def check_title(base):
    hits = find_files(base, 'title.keys')
    out = dict(state='missing', info='未找到 title.keys', brief='缺失', warnings=[])
    if not hits:
        return out
    path = hits[0]
    if len(hits) > 1:
        out['warnings'].append('发现多份 title.keys，已检查：%s' % path.name)
    try:
        raw = path.read_bytes()
    except OSError as e:
        out.update(state='invalid', info='无法读取 title.keys：%s' % e, brief='无法读取')
        return out
    if not raw:
        out.update(state='invalid', info='title.keys 是空文件', brief='空文件')
        return out
    if len(raw) > MAX_FILE or b'\x00' in raw:
        out.update(state='invalid', info='title.keys 不是有效的文本密钥文件', brief='格式错误')
        return out
    text = raw.decode('utf-8-sig', errors='replace')
    entries, bad, dups = set(), [], 0
    for no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if '=' not in line:
            bad.append('第 %d 行缺少 =' % no)
            continue
        left, right = line.split('=', 1)
        left, right = left.strip(), right.strip()
        if not re.fullmatch(r'[0-9a-fA-F]{32}', left):
            bad.append('第 %d 行左侧不是 32 位十六进制票据标识' % no)
            continue
        if not re.fullmatch(r'[0-9a-fA-F]{32}', right):
            bad.append('第 %d 行右侧不是 32 位十六进制密钥' % no)
            continue
        key = left.lower()
        if key in entries:
            dups += 1
        entries.add(key)
    out['path'] = str(path)
    out['count'] = str(len(entries))
    if bad:
        out.update(state='invalid', brief='格式错误',
                   info='title.keys 有 %d 处格式问题：%s' % (len(bad), '；'.join(bad[:3])))
        return out
    if not entries:
        out.update(state='invalid', info='title.keys 中没有任何票据密钥', brief='无密钥')
        return out
    info = '%d 条票据密钥，格式检查通过' % len(entries)
    if dups:
        info += '（忽略 %d 个重复项）' % dups
    out.update(state='ok', brief='%d 条' % len(entries), info=info)
    return out


def nca_digest(name, reader):
    """Read a stream once; return (size, sha256 first 32 hex) or raise."""
    digest = hashlib.sha256()
    size = 0
    while True:
        block = reader(1 << 20)
        if not block:
            break
        size += len(block)
        digest.update(block)
    return size, digest.hexdigest()[:32]


def check_firmware(base):
    out = dict(state='missing', info='未找到固件（Keys-Firmware 中没有 .nca 文件夹或含 .nca 的 .zip）',
               brief='缺失', warnings=[])
    candidates = []
    try:
        for cur, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d.lower() != '$recycle.bin']
            if any(f.lower().endswith('.nca') for f in files):
                candidates.append(('dir', Path(cur)))
        for p in sorted(Path(base).rglob('*.zip')):
            if not p.is_file():
                continue
            try:
                with ZipFile(p) as z:
                    if any(not i.is_dir() and i.filename.lower().endswith('.nca') for i in z.infolist()):
                        candidates.append(('zip', p))
            except (BadZipFile, OSError):
                continue
    except OSError:
        pass
    if not candidates:
        return out
    candidates.sort(key=lambda item: (0 if item[0] == 'dir' else 1, str(item[1]).lower()))
    kind, path = candidates[0]
    if len(candidates) > 1:
        out['warnings'].append('发现 %d 处固件，已检查：%s' % (len(candidates), path.name))
    names, total, bad_name, bad_hash, empty = [], 0, [], [], []
    cnmt = normal = 0
    try:
        if kind == 'dir':
            files = sorted(p for p in path.iterdir() if p.is_file() and p.name.lower().endswith('.nca'))
            for p in files:
                m = NCA_NAME.fullmatch(p.name)
                if not m:
                    bad_name.append(p.name)
                    continue
                with p.open('rb') as fh:
                    size, digest = nca_digest(p.name, fh.read)
                if size == 0:
                    empty.append(p.name)
                if digest.lower() != m.group(1).lower():
                    bad_hash.append(p.name)
                total += size
                if m.group(2):
                    cnmt += 1
                else:
                    normal += 1
                names.append(p.name)
        else:
            with ZipFile(path) as z:
                infos = sorted((i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith('.nca')),
                               key=lambda i: i.filename.lower())
                for info in infos:
                    base_name = info.filename.replace('\\', '/').rsplit('/', 1)[-1]
                    m = NCA_NAME.fullmatch(base_name)
                    if not m:
                        bad_name.append(base_name)
                        continue
                    with z.open(info) as fh:
                        size, digest = nca_digest(base_name, fh.read)
                    if size == 0:
                        empty.append(base_name)
                    if digest.lower() != m.group(1).lower():
                        bad_hash.append(base_name)
                    total += size
                    if m.group(2):
                        cnmt += 1
                    else:
                        normal += 1
                    names.append(base_name)
    except (OSError, BadZipFile, RuntimeError) as e:
        out.update(state='invalid', info='无法读取固件：%s' % e, brief='无法读取')
        return out
    version = VERSION.search(path.name)
    ver = version.group(1) if version else ''
    total_nca = cnmt + normal
    out['path'] = str(path)
    out['kind'] = 'zip' if kind == 'zip' else 'folder'
    out['version'] = ver
    out['count'] = str(total_nca)
    out['cnmt'] = str(cnmt)
    out['size'] = str(total)
    if total_nca == 0:
        out.update(state='invalid', info='固件中没有任何 .nca 文件', brief='无 NCA')
        return out
    problems = []
    if bad_name:
        problems.append('%d 个文件名不符合 32 位哈希 + .nca' % len(bad_name))
    if bad_hash:
        problems.append('%d 个文件的 SHA-256 前缀与文件名不一致' % len(bad_hash))
    if empty:
        problems.append('%d 个文件为空' % len(empty))
    if cnmt == 0:
        problems.append('缺少 .cnmt.nca')
    if normal == 0:
        problems.append('缺少普通 .nca')
    label = (('Firmware ' + ver + ' · ') if ver else '') + '%d 个 NCA（cnmt %d）· %.1f MB' % (
        total_nca, cnmt, total / 1048576.0)
    if problems:
        out.update(state='invalid', brief='损坏或不完整', info=label + '；' + '；'.join(problems))
        return out
    out.update(state='ok', brief=(ver or '%d NCA' % total_nca),
               info=label + '；文件名与 SHA-256 前缀全部匹配')
    return out


def inspect(base):
    base = Path(base)
    result = dict(ok='true', dir=str(base), ready='false')
    warnings = []
    if not base.is_dir():
        prod = dict(state='missing', info='未找到 Keys-Firmware 目录：%s' % base, brief='缺失', warnings=[])
        title = dict(state='missing', info='未找到 title.keys', brief='缺失', warnings=[])
        fw = dict(state='missing', info='未找到固件', brief='缺失', warnings=[])
    else:
        prod, title, fw = check_prod(base), check_title(base), check_firmware(base)
    for item in (prod, title, fw):
        warnings.extend(item.pop('warnings', []))
    parts = []
    for label, item in (('prod.keys', prod), ('title.keys', title), ('固件', fw)):
        mark = '✓' if item['state'] == 'ok' else ('✗' if item['state'] == 'missing' else '!')
        parts.append('%s %s %s' % (label, mark, item['brief']))
    all_ok = prod['state'] == 'ok' and title['state'] == 'ok' and fw['state'] == 'ok'
    if all_ok:
        tail = '结构校验通过'
    elif prod['state'] != 'ok':
        tail = '无法确认可用于解密'
    else:
        tail = '解密文件不完整'
    summary = '密钥固件：' + ' · '.join(parts) + ' · ' + tail
    lines = ['Keys-Firmware 目录：' + str(base)]
    if warnings:
        lines.append('')
        for w in warnings:
            lines.append('提示：' + w)
    for label, item in (('prod.keys', prod), ('title.keys', title), ('固件', fw)):
        lines.append('')
        lines.append('[%s] %s' % (STATE_WORD[item['state']], label))
        if item.get('path'):
            lines.append('  文件：' + item['path'])
        lines.append('  ' + item['info'])
        if label == 'prod.keys' and item['state'] == 'ok':
            lines.append('  说明：只检查了密钥格式、必需项和密钥代，未实际解密游戏包。')
        if label == 'title.keys' and item['state'] == 'ok':
            lines.append('  说明：只检查了文件格式；没有对应票据时无法验证密钥本身是否正确。')
        if label == '固件' and item['state'] == 'ok':
            lines.append('  说明：逐文件计算 SHA-256 并核对文件名前缀，NCA 结构未做实际解密。')
    lines.append('')
    if all_ok:
        lines.append('结论：prod.keys、title.keys 和固件均存在且结构与格式校验通过。')
    elif prod['state'] != 'ok':
        lines.append('结论：prod.keys 缺失或无效，无法确认这些文件可用于解密。')
    else:
        gaps = [label for label, item in (('prod.keys', prod), ('title.keys', title), ('固件', fw)) if item['state'] != 'ok']
        lines.append('结论：prod.keys 结构有效，但 %s 缺失或无效，解密文件不完整。' % '、'.join(gaps))
    lines.append('')
    lines.append('注：本检测只做结构与格式校验，不读取游戏包、不进行实际解密试解，也不输出密钥内容。')
    lines.append('    当前 ns2ios 转换步骤实际使用 prod.keys；title.keys 与固件在此用于完整性检查。')
    result.update(ready='true' if all_ok else 'false', summary=summary,
                  detail='\n'.join(lines), warnings='\n'.join(warnings))
    for prefix, item in (('prod', prod), ('title', title), ('fw', fw)):
        for key, value in item.items():
            result[prefix + '_' + key] = str(value)
    result['keys_ready'] = 'true' if prod['state'] == 'ok' else 'false'
    return result


def main():
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors='replace')
        except Exception:
            pass
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(sys.argv[0]).resolve().parent.parent / 'Keys-Firmware'
    try:
        result = inspect(base)
    except Exception as e:
        result = dict(ok='true', ready='false', error=str(e) or type(e).__name__,
                      summary='密钥固件检测失败', detail='检测出错：%s' % (str(e) or type(e).__name__),
                      dir=str(base))
    print(json.dumps(result, ensure_ascii=True))


if __name__ == '__main__':
    main()
