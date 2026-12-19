"""Build a source archive with an explicit allowlist and stable ZIP metadata."""
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parent
PROJECT = 'obs-echo-repair'
FILES = (
    '.gitignore', 'LICENSE', 'README.md', 'RUNBOOK.zh-CN.md', 'requirements.txt',
    'repair.py', 'test_repair.py', 'filter-a.txt', 'filter-b.txt',
    'scan.cmd', 'repair.cmd', 'build_release.py',
)


def build():
    archive = Path.cwd() / (PROJECT+'-source.zip')
    contents = {}
    for name in FILES:
        path = ROOT / name
        if path.is_symlink() or not path.is_file() or path.resolve().parent != ROOT:
            raise ValueError('Expected regular source file: '+name)
        data = path.read_bytes()
        data.decode('utf-8')
        if b'\0' in data:
            raise ValueError('Unexpected binary data: '+name)
        contents[PROJECT+'/'+name] = data
    with ZipFile(archive, 'x') as z:
        for name, data in sorted(contents.items()):
            info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(archive) as z:
        if z.testzip() or sorted(contents) != sorted(z.namelist()):
            raise RuntimeError('Archive integrity check failed')
        for name, data in contents.items():
            if z.read(name) != data:
                raise RuntimeError('Archive differs from source')
    print(hashlib.sha256(archive.read_bytes()).hexdigest(), archive.name)


if __name__ == '__main__':
    build()
