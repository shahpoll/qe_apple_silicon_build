#!/usr/bin/env python3
"""Build a deterministic manager archive and checksum files without publishing."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile

ROOT = Path(__file__).resolve().parents[1]
# The standalone bootstrap is also the source of the default publication target.
INSTALLER = (ROOT / 'install.sh').read_text(encoding='utf-8')
DEFAULT_TAG = re.search(r"^RELEASE_TAG = '([^']+)'$", INSTALLER, re.M)[1]
DEFAULT_REPO = re.search(r"^REPOSITORY = '([^']+)'$", INSTALLER, re.M)[1]
# Read the standalone bootstrap's inventory without executing the installer.
REQUIRED = frozenset(re.search(r'^REQUIRED_FILES = """(.*?)"""', INSTALLER, re.M | re.S)[1].split())
FOLDERS = {
    'scripts/qe_validation': '*.py',
    'profiles': '*',
    'cases/common/scripts': '*.py',
}
FILES = (
    # Offline references in the packaged guides. Do not glob the .github tree.
    '.github/ISSUE_TEMPLATE/mac-compatibility.md',
    '.github/workflows/hosted-install.yml', '.github/workflows/migration-check.yml',
    '.github/workflows/apple-install.sh',
    'scripts/compare_backends.py', 'scripts/review_case.py',
    'scripts/fetch_source.py', 'scripts/run_qe.py', 'scripts/run_qe.sh',
    'scripts/qe_manager.sh', 'scripts/ci_migration_check.sh',
    'scripts/setup/bootstrap.sh', 'scripts/setup/fetch_qe.sh',
    'scripts/setup/fetch_pwtk.sh',
    'docs/VALIDATION.md', 'docs/README.md', 'docs/Workflow_Basics.md',
    'docs/PP.md', 'docs/Command_Reference.md', 'docs/Troubleshooting.md',
    'docs/Release_Checklist.md', 'docs/COMPATIBILITY.md',
    'CMakePresets.json', 'CONTRIBUTING.md', 'CHANGELOG.md', 'README.md', 'LICENSE',
)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def members():
    paths = set(FILES) | REQUIRED
    for folder, pattern in FOLDERS.items():
        for path in (ROOT / folder).rglob(pattern):
            relative = path.relative_to(ROOT)
            if any(part.startswith('.') or part == '__pycache__' for part in relative.parts):
                continue
            if path.name.endswith(('~', '.bak', '.tmp', '.swp', '.log', '.pyc', '.pyo')):
                continue
            if path.is_file():
                paths.add(relative.as_posix())
    for name in sorted(paths):
        path = ROOT / name
        if (path.resolve() != path or not path.is_file()
                or (name in REQUIRED and not path.stat().st_size)):
            raise ValueError(f'Missing, empty or linked package member: {name}')
        yield name


def build_archive(archive, installer, paths):
    hashes = {}
    # No local paths, ownership, permissions or timestamps in either header.
    with archive.open('xb') as out, gzip.GzipFile(
        filename='', mode='wb', fileobj=out, mtime=0, compresslevel=9
    ) as compressed, tarfile.open(fileobj=compressed, mode='w') as tar:
        for name in paths:
            data = installer if name == 'install.sh' else (ROOT / name).read_bytes()
            member = tarfile.TarInfo('qe-manager/' + name)
            member.size = len(data)
            executable = (name.startswith('bin/') or name == 'install.sh'
                          or name == 'scripts/validate_build.py'
                          or (name.startswith('scripts/') and name.endswith('.sh')))
            member.mode = 0o755 if executable else 0o644
            tar.addfile(member, io.BytesIO(data))
            hashes[name] = hashlib.sha256(data).hexdigest()
    return hashes


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out-dir', type=Path, required=True)
    p.add_argument('--release-tag', default=DEFAULT_TAG)
    p.add_argument('--repository', default=DEFAULT_REPO)
    p.add_argument('--local-file', action='store_true',
                   help='Use the local archive file URI in manager.json for offline testing only')
    a = p.parse_args()
    if not re.fullmatch(r'v[0-9][A-Za-z0-9._-]*', a.release_tag):
        p.error(f'Use a version tag such as {DEFAULT_TAG}')
    if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*', a.repository):
        p.error('Repository must have owner/name form')
    try:
        paths = tuple(members())
    except ValueError as error:
        p.error(str(error))
    a.out_dir.mkdir(parents=True, exist_ok=False)
    archive = a.out_dir / 'qe-manager.tar.gz'
    installer = INSTALLER.replace(f"RELEASE_TAG = '{DEFAULT_TAG}'", f"RELEASE_TAG = '{a.release_tag}'")
    installer = installer.replace(f"REPOSITORY = '{DEFAULT_REPO}'", f"REPOSITORY = '{a.repository}'")
    installer = installer.encode('utf-8')
    hashes = build_archive(archive, installer, paths)
    script = a.out_dir / 'install.sh'
    script.write_bytes(installer)
    script.chmod(0o755)
    url = f'https://github.com/{a.repository}/releases/download/{a.release_tag}/qe-manager.tar.gz'
    manifest = {
        'schema': 1, 'kind': 'qe-manager', 'version': a.release_tag,
        'source_url': archive.resolve().as_uri() if a.local_file else url,
        'source_sha256': sha256(archive),
        'scope': 'Manager preview. QE is built and qualified separately.',
    }
    (a.out_dir / 'manager.json').write_text(json.dumps(manifest, indent=2) + '\n')
    assets = ('install.sh', 'manager.json', 'qe-manager.tar.gz')
    (a.out_dir / 'SHA256SUMS').write_text(''.join(
        sha256(a.out_dir / name) + '  ' + name + '\n' for name in assets))
    (a.out_dir / 'release.json').write_text(json.dumps({
        'archive': archive.name, 'sha256': manifest['source_sha256'],
        'publication': 'NOT_PUBLISHED', 'version': a.release_tag,
        'scope': manifest['scope'], 'files': hashes,
    }, indent=2) + '\n')
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
