"""Relaxed device game-folder classification: no opening of real devices or files."""
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import deploy
import vault

BASE = deploy.BASE
A = '01000000000000AA'
B = '01000000000000BB'


class TreeFS:
    def __init__(self):
        self.dirs = {'/Documents', BASE, BASE + '/games'}
        self.files = {}

    def add_dir(self, path):
        parts = path.strip('/').split('/')
        cur = ''
        for part in parts:
            cur += '/' + part
            self.dirs.add(cur)
        return self

    def add_file(self, path, data=b'x'):
        self.add_dir(path.rsplit('/', 1)[0])
        self.files[path] = data
        return self

    async def isdir(self, path):
        return path in self.dirs

    async def exists(self, path):
        return path in self.dirs or path in self.files

    async def stat(self, path):
        if path in self.dirs:
            return dict(st_ifmt='S_IFDIR', st_size=0)
        if path in self.files:
            return dict(st_ifmt='S_IFREG', st_size=len(self.files[path]))
        raise FileNotFoundError(path)

    async def listdir(self, path):
        if path not in self.dirs:
            raise FileNotFoundError(path)
        prefix = path.rstrip('/') + '/'
        names = set()
        for p in list(self.dirs) + list(self.files):
            if p != path and p.startswith(prefix):
                names.add(p[len(prefix):].split('/', 1)[0])
        return sorted(names)


def rejects_unknown(fs, ignore=()):
    try:
        result = asyncio.run(deploy.inventory_for(fs, {}, ignore))
    except deploy.UnknownFolders as e:
        return e.unknown
    raise AssertionError('expected UnknownFolders, got %r' % (result,))


# Standard Title ID with resources is protected; empty directories, plain files and unrelated folders are ignored.
fs = TreeFS()
fs.add_file(BASE + '/games/' + A + '/romfs.img', b'12345')
fs.add_file(BASE + '/games/' + A + '/msl/b-abc123.img', b'shader')
fs.add_dir(BASE + '/games/empty-standard-dir')
fs.add_file(BASE + '/games/' + B + '/only-notes.txt', b'not a game')
fs.add_file(BASE + '/games/random.txt', b'file')
fs.add_dir(BASE + '/games/unrelated/sub')
fs.add_dir(BASE + '/games/' + B)  # B only has the unrelated file above
fs.add_file(BASE + '/games/.hidden/romfs.img', b'hidden')
fs.add_file(BASE + '/games/' + '01000000000000CC', b'file named like an id')
got = asyncio.run(deploy.inventory_for(fs, {}))
assert got == {A: dict(size=5, chains=['abc123'])}, got
assert asyncio.run(deploy.inventory_for(TreeFS().add_dir(BASE + '/games/empty'), {})) == {}

# Non-standard folder with game resources requires confirmation; confirming ignores it without touching it.
fs = TreeFS()
fs.add_file(BASE + '/games/' + A + '/romfs.img', b'1')
fs.add_file(BASE + '/games/Mel/romfs.img', b'2')
fs.add_file(BASE + '/games/Other/msl/b-def12.img', b'3')
fs.add_file(BASE + '/games/only-msl/msl/b-fff.img', b'4')
fs.add_dir(BASE + '/games/only-msl/aoc')  # empty aoc folder is not a resource
fs.add_dir(BASE + '/games/empty-msl/msl')
fs.add_dir(BASE + '/games/aoc-dir/aoc')
fs.add_file(BASE + '/games/aoc-dir/aoc/content.bin', b'5')
assert rejects_unknown(fs) == ['Mel', 'Other', 'aoc-dir', 'only-msl'], rejects_unknown(fs)
assert rejects_unknown(fs, ['Mel', 'Other']) == ['aoc-dir', 'only-msl']
got = asyncio.run(deploy.inventory_for(fs, {}, ['Mel', 'Other', 'aoc-dir', 'only-msl']))
assert set(got) == {A}, got
# Case-insensitive confirmation.
assert asyncio.run(deploy.inventory_for(fs, {}, ['mel', 'OTHER', 'aoc-dir', 'only-msl'])) == {A: dict(size=1)}
# Non-standard folder without resources is ignored even when it has files.
fs2 = TreeFS().add_file(BASE + '/games/Notes/readme.txt', b'x')
assert asyncio.run(deploy.inventory_for(fs2, {})) == {}

# Legacy saves fallback: non-empty standard save folders count; empty/unrelated ones do not.
fs = TreeFS()
fs.add_dir(BASE + '/saves') if (BASE + '/saves') not in fs.dirs else None
fs.add_file(BASE + '/saves/' + A + '/save.dat', b'x')
fs.add_dir(BASE + '/saves/' + B)
fs.add_dir(BASE + '/saves/NotAGame')
fs.add_file(BASE + '/saves/NotAGame/file', b'x')
got = asyncio.run(deploy.inventory_for(fs, {}))
assert got == {A: {}}, got

# Empty documents with an old client no longer block: there are no old games to protect.
assert asyncio.run(deploy.inventory_for(TreeFS(), {})) == {}

# vault passes --ignore-unknown through to deploy.observe.
calls = []
async def fake_observe(cache, inventory=False, ignore_unknown=()):
    calls.append((inventory, tuple(ignore_unknown)))
    raise deploy.UnknownFolders(['Mel'])
old = deploy.observe
deploy.observe = fake_observe
try:
    try:
        vault.command('--protected-pack', ['/tmp/work', '--ignore-unknown=Mel', '--ignore-unknown=Other'])
    except deploy.UnknownFolders as e:
        assert e.unknown == ['Mel']
    else:
        raise AssertionError('expected UnknownFolders')
finally:
    deploy.observe = old
assert calls == [(True, ('Mel', 'Other'))], calls

print('PASS: empty folders, unrelated files, standard protection, non-standard confirmation, ignore passthrough, legacy saves')
