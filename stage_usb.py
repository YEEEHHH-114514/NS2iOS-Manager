"""Stage only the libraries needed for paired USB file sharing, not CLI tools."""
from pathlib import Path
import shutil
import re
import importlib.metadata

src=Path('build/Transfer')
dest=Path('build/App/Runtime/Transfer')
if not (src/'pymobiledevice3-11.83.0.dist-info').is_dir():
    raise SystemExit('Restore dependencies into build/Transfer first (see README)')
dest.mkdir(exist_ok=True,parents=True)
names='''arrow bytestruct certifi cffi chardet charset_normalizer click colorama cryptography dateutil
idna ifaddr opack2 packaging prompt_toolkit pycparser pygments pygnuutils pymobiledevice3 questionary
requests rich urllib3 wcwidth typing_extensions.py pywin32.pth pywin32_system32/pywintypes314.dll
win32/lib/pywin32_bootstrap.py win32/License.txt win32/win32security.pyd markdown_it mdurl tzdata'''.split()
names.extend(p.name for p in src.glob('_cffi_backend*.pyd'))
packages={n.split('.')[0] for n in names}|{'pywin32','python_dateutil','markdown_it_py'}
record=[]
for dist in importlib.metadata.distributions(path=[str(src)]):
    if re.sub('[-.]','_',dist.name.lower()) in packages:
        record.append(dist.name+'=='+dist.version)
        names.append(dist._path.name)
for name in names:
    s,d=src/name,dest/name
    if s.is_dir():
        shutil.copytree(s,d,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    else:
        d.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(s,d)
(dest/'packages.txt').write_text('\n'.join(sorted(record))+'\n',encoding='utf8')
