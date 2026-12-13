"""Inspect native Mach-O slices, resolving search paths for each executable."""
from pathlib import Path
import re
import subprocess

from .core import ValidationError, sha256


def _load(path, cache):
    # Cache raw metadata per inventory, never a resolved @rpath or a result
    # from a previous activation. Check the input inode before reusing it.
    stat = path.stat()
    key = path, stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns
    if key not in cache:
        def output(*args):
            return subprocess.run([*args, str(path)], check=True, capture_output=True,
                                  text=True, timeout=30).stdout
        try:
            arch = output('lipo', '-archs').split()
            if 'arm64' not in arch:
                raise ValidationError('ARCHITECTURE_MISMATCH', str(path), 'BLOCKED')
            listing = output('otool', '-arch', 'arm64', '-L').splitlines()[1:]
            load = output('otool', '-arch', 'arm64', '-l')
        except (OSError, subprocess.SubprocessError) as error:
            raise ValidationError('LINKAGE_INSPECTION', f'{path}: {error}', 'BLOCKED') from error
        rpaths = re.findall(r'cmd LC_RPATH\s+cmdsize \d+\s+path (.+?) \(offset', load)
        names = [s.strip().split(' (compatibility')[0] for s in listing if s.strip()]
        cache[key] = sha256(path), ' '.join(arch), rpaths, names
    return cache[key]


def inspect_binary(exe: Path, cache=None) -> dict:
    root = exe.resolve()
    closure = {}
    if cache is None:
        cache = {}

    def inspect(path, inherited):
        path = path.resolve()
        if str(path) in closure:
            return
        digest, architecture, raw_rpaths, names = _load(path, cache)

        def expand(name):
            return name.replace('@loader_path', str(path.parent)).replace('@executable_path', str(root.parent))

        rpaths = [Path(expand(p)) for p in raw_rpaths] + inherited
        deps = []
        closure[str(path)] = {'sha256': digest, 'architecture': architecture, 'dependencies': deps}
        for name in names:
            if name.startswith(('/usr/lib/', '/System/Library/')):
                deps.append({'install_name': name, 'resolution': 'system shared cache'})
                continue
            if name.startswith('@rpath/'):
                candidates = [p / name[len('@rpath/'):] for p in rpaths]
            else:
                candidates = [Path(expand(name))]
            resolved = next((p.resolve() for p in candidates if p.is_file()), None)
            if resolved is None:
                raise ValidationError('DYLIB_UNRESOLVED', f'{path}: {name}', 'BLOCKED')
            deps.append({'install_name': name, 'resolved': str(resolved)})
            inspect(resolved, rpaths)

    inspect(root, [])
    return {'executable': str(root), 'closure': closure,
            'scope': 'Resolved arm64 dependencies. Numerical cases exercise the loader separately.'}
