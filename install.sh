#!/usr/bin/env bash
# Download to a file with curl, inspect if desired, then run with bash.
# The standalone bootstrap needs no imports from a source checkout.
set -euo pipefail
exec "${QE_PYTHON:-python3}" - "$@" <<'PY'
import argparse
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from urllib.parse import urlsplit
import uuid

RELEASE_TAG = 'v2.0.0-rc.2'
REPOSITORY = 'shahpoll/qe_apple_silicon_build'
DEFAULT_MANIFEST = f'https://github.com/{REPOSITORY}/releases/download/{RELEASE_TAG}/manager.json'
COMMAND = 'qe-apple-silicon-build'

# Shared with scripts/package_release.py. Required even if a module isn't
# imported by a help command or an input is only opened during a calculation.
REQUIRED_FILES = """
install.sh bin/qe-apple-silicon-build docs/INSTALL.md
scripts/install_qe.py scripts/doctor.py scripts/smoke_test.py
scripts/validate_build.py scripts/workflow.py scripts/upstream_validation.py
scripts/compare_runs.py scripts/physical_checks.py scripts/example_validation.py
scripts/davidson_validation.py scripts/activate_qe.py scripts/status.py
scripts/qe_validation/__init__.py scripts/qe_validation/analysis.py
scripts/qe_validation/bands.py scripts/qe_validation/campaign.py
scripts/qe_validation/convergence.py scripts/qe_validation/core.py
scripts/qe_validation/evidence.py scripts/qe_validation/inputs.py
scripts/qe_validation/install.py scripts/qe_validation/linkage.py
scripts/qe_validation/prereqs.py scripts/qe_validation/silicon.py
scripts/qe_validation/smoke.py scripts/qe_validation/sources.py
scripts/qe_validation/upstream.py
profiles/sources.json profiles/silicon-smoke.json
profiles/silicon-workflow.json profiles/upstream-seed.json
inputs/Si.scf.in inputs/Si.bands.in inputs/Si.bands_post.in
inputs/Si.nscf.in inputs/Si.dos.in inputs/Si.projwfc.in
fixtures/upstream-qe75/pw_scf/UPSTREAM_LICENSE
fixtures/upstream-qe75/pw_scf/Si.pz-vbc.UPF
fixtures/upstream-qe75/pw_scf/benchmark.out.git.inp=scf.in
fixtures/upstream-qe75/pw_scf/scf.in
cases/common/pp/Si.pbe-n-rrkjus_psl.1.0.0.UPF
cases/si/convergence/run_convergence.py
""".split()


def valid_digest(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value)


def valid_url(value, local):
    if not isinstance(value, str):
        return False
    parsed = urlsplit(value)
    if parsed.scheme == 'file':
        return local and not parsed.netloc and parsed.path.startswith('/')
    return parsed.scheme == 'https' and bool(parsed.hostname)


def parse_args():
    p = argparse.ArgumentParser(description='Install the QE manager from a checksum-pinned archive')
    p.add_argument('--manifest-url', help=f'Versioned manager manifest (default {DEFAULT_MANIFEST})')
    p.add_argument('--source-url', help='Explicit archive URL. Requires --source-sha256.')
    p.add_argument('--source-sha256', help='Expected archive SHA256. Requires --source-url.')
    p.add_argument('--manager-prefix', type=Path, default=Path.home()/'.local/share/qe-manager')
    p.add_argument('--bin-dir', type=Path, default=Path.home()/'.local/bin')
    p.add_argument('--local-file', action='store_true', help='Allow file:// URLs for local installation')
    args = p.parse_args()
    if sys.version_info < (3, 12) or not hasattr(tarfile, 'data_filter'):
        p.error('Python 3.12+ is required. Install it or select QE_PYTHON.')
    if bool(args.source_url) != bool(args.source_sha256):
        p.error('Supply both --source-url and --source-sha256, or neither to use the release manifest')
    if args.manifest_url and args.source_url:
        p.error('Choose --manifest-url or the explicit archive/checksum pair')
    if args.source_url and not valid_digest(args.source_sha256):
        p.error('An expected lowercase SHA256 is required')
    if not args.source_url:
        args.manifest_url = args.manifest_url or DEFAULT_MANIFEST
    if not valid_url(args.source_url or args.manifest_url, args.local_file):
        p.error('HTTPS required. file:// requires --local-file')
    args.manager_prefix = args.manager_prefix.expanduser().resolve()
    args.bin_dir = args.bin_dir.expanduser().resolve()
    if args.manager_prefix in (Path('/'), Path.home().resolve()):
        p.error('Select a dedicated manager prefix')
    if any(args.bin_dir.is_relative_to(args.manager_prefix / sub)
           for sub in ('current', 'releases', 'attempts')):
        p.error('Select a bin directory outside the managed releases and attempts')
    return args


def save(path, data):
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(data, indent=2) + '\n')
    os.replace(temporary, path)


def download(url, destination, label):
    protocol = '=file' if urlsplit(url).scheme == 'file' else '=https'
    command = ['curl', '--disable', '--fail', '--location', '--show-error', '--silent',
               '--globoff', '--proto', protocol, '--proto-redir', protocol, '--tlsv1.2',
               '--connect-timeout', '20', '--max-time', '300', '--output', str(destination), url]
    attempt = destination.parent
    with (attempt / (label + '.stdout.log')).open('w') as out, (attempt / (label + '.stderr.log')).open('w') as err:
        proc = subprocess.run(command, stdout=out, stderr=err, timeout=330)
    if proc.returncode:
        raise RuntimeError('CURL_DOWNLOAD_FAILED: inspect ' + str(attempt))


def read_manifest(args, attempt, record):
    manifest_file = attempt / 'manager.json'
    download(args.manifest_url, manifest_file, 'manifest-curl')
    data = json.loads(manifest_file.read_text())
    if (not isinstance(data, dict) or data.get('schema') != 1 or data.get('kind') != 'qe-manager'
            or not valid_url(data.get('source_url'), args.local_file)
            or not valid_digest(data.get('source_sha256'))):
        raise RuntimeError('MANAGER_MANIFEST_INVALID: archive URL and SHA256 are required')
    if args.manifest_url == DEFAULT_MANIFEST:
        expected = DEFAULT_MANIFEST.rsplit('/', 1)[0] + '/qe-manager.tar.gz'
        if data.get('version') != RELEASE_TAG or data['source_url'] != expected:
            raise RuntimeError('MANAGER_RELEASE_MISMATCH: unexpected release tag or archive URL')
    record.update(source_url=data['source_url'], expected_sha256=data['source_sha256'],
                  version=data.get('version'), manifest_sha256=hashlib.sha256(manifest_file.read_bytes()).hexdigest())
    save(attempt / 'manifest.json', record)


def checked_source(attempt, record):
    archive = attempt / 'manager.tar.gz'
    download(record['source_url'], archive, 'curl')
    actual = hashlib.sha256(archive.read_bytes()).hexdigest()
    record['archive_sha256'] = actual
    if actual != record['expected_sha256']:
        raise RuntimeError('DOWNLOAD_HASH_MISMATCH')
    extraction = attempt / 'extracted'
    extraction.mkdir()
    with tarfile.open(archive) as tar:
        if any(not (member.isfile() or member.isdir()) for member in tar):
            raise RuntimeError('ARCHIVE_LAYOUT: expected regular files and directories')
        tar.extractall(extraction, filter='data')
    contents = list(extraction.iterdir())
    if len(contents) != 1 or not contents[0].is_dir():
        raise RuntimeError('ARCHIVE_LAYOUT')
    source = contents[0]
    cli = source / 'bin' / COMMAND
    if not cli.is_file() or not os.access(cli, os.X_OK):
        raise RuntimeError('PACKAGE_ENTRYPOINT_MISSING')
    for name in REQUIRED_FILES:
        path = source / name
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f'PACKAGE_INCOMPLETE: missing or empty {name}')
    tag = re.search(r"^RELEASE_TAG = '([^']+)'$", (source/'install.sh').read_text(), re.M)
    if not tag or (record.get('version') and tag[1] != record['version']):
        raise RuntimeError('MANAGER_RELEASE_MISMATCH: manifest and package versions differ')
    with (attempt/'dispatch.stdout.log').open('w') as out, (attempt/'dispatch.stderr.log').open('w') as err:
        for command in ('install', 'check', 'smoke'):
            check = subprocess.run([str(cli), command, '--help'], cwd=source,
                                   stdout=out, stderr=err, timeout=30)
            if check.returncode:
                raise RuntimeError(f'PACKAGE_DISPATCH_FAILED: {command} --help')
    return source


def inventory(root):
    result = {}
    for path in root.rglob('*'):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise RuntimeError('RELEASE_CONFLICT: unexpected file type in stored release')
        result[path.relative_to(root)] = None if path.is_dir() else (
            hashlib.sha256(path.read_bytes()).hexdigest(), os.access(path, os.X_OK))
    return result


def link_target(path):
    # Compare the immediate link destination, without traversing "current".
    return Path(os.path.abspath(path.parent / path.readlink()))


def inside_qe_release(path):
    # Recognize a damaged managed release even when its receipt is missing.
    if path.is_relative_to((Path.home()/'.local/share/qe/releases').resolve()):
        return True
    for directory in (path, *path.parents):
        manifest = directory / 'release.json'
        if manifest.exists() or manifest.is_symlink():
            return True
        if directory.parent.name == 'releases' and (
                directory.name.startswith('qe-') or (directory/'bin/pw.x').exists()
                or (directory.parent.parent/'activation-history.jsonl').exists()):
            return True
    return False


def check_manager_paths(prefix, bin_dir):
    # Both paths were resolved during argument parsing. A directory may have
    # been replaced by a link while the archive was being downloaded.
    if prefix.resolve() != prefix or bin_dir.resolve() != bin_dir:
        raise RuntimeError('PREFIX_CONFLICT: installation destination changed')
    if inside_qe_release(bin_dir):
        raise RuntimeError('PREFIX_CONFLICT: select a public --bin-dir outside QE releases')
    # Both products have a 'current' pointer. Never claim a QE installation,
    # even if a build is inactive or has not yet recorded its first switch.
    releases = prefix / 'releases'
    markers = [prefix / name for name in ('.activation-lock', 'activation-history.jsonl',
                                           'current/bin/pw.x', 'release.json')]
    if (prefix == (Path.home()/'.local/share/qe').resolve() or inside_qe_release(prefix)
            or any(path.exists() or path.is_symlink() for path in markers)
            or (not releases.is_symlink() and any(releases.glob('*/release.json')))):
        raise RuntimeError('PREFIX_CONFLICT: select separate manager and QE installation roots')


def activate(prefix, bin_dir, source, record):
    check_manager_paths(prefix, bin_dir)
    releases = prefix / 'releases'
    release = releases / record['archive_sha256']
    current = prefix / 'current'
    public = bin_dir / COMMAND
    entry = current / 'bin' / COMMAND

    # Check ownership *before* moving the candidate or touching either pointer.
    previous = None
    if current.is_symlink():
        previous = link_target(current)
        if previous.parent != releases or not valid_digest(previous.name) or previous.is_symlink():
            raise RuntimeError('ACTIVATION_CONFLICT: existing unrelated current link preserved')
    elif current.exists():
        raise RuntimeError('ACTIVATION_CONFLICT: existing current path preserved')
    if public.exists() or public.is_symlink():
        if not public.is_symlink() or link_target(public) != entry:
            raise RuntimeError('PUBLIC_ENTRYPOINT_CONFLICT: existing unrelated command preserved')
    if releases.is_symlink() or release.is_symlink():
        raise RuntimeError('RELEASE_CONFLICT: linked release storage')
    releases.mkdir(exist_ok=True)
    bin_dir.mkdir(parents=True, exist_ok=True)
    reused = release.exists()
    if reused:
        if not release.is_dir() or inventory(release) != inventory(source):
            raise RuntimeError('RELEASE_CONFLICT: stored release differs from verified archive')
    else:
        source.rename(release)

    # The public link is stable across upgrades. Create it without overwriting
    # an existing command. The only activation commit is the current rename.
    pending = prefix / ('.current-' + uuid.uuid4().hex)
    created = False
    try:
        if not public.is_symlink():
            public.symlink_to(entry)
            created = True
        if previous != release:
            pending.symlink_to(release.relative_to(prefix))
            os.replace(pending, current)
    except BaseException:
        if created and public.is_symlink() and link_target(public) == entry:
            public.unlink()
        raise
    finally:
        pending.unlink(missing_ok=True)
    record.update(state='PASS', release=str(release), previous=str(previous) if previous else None,
                  command=str(public), reused=reused)


def main():
    args = parse_args()
    prefix = args.manager_prefix
    try:
        check_manager_paths(prefix, args.bin_dir)
    except RuntimeError as exc:
        sys.exit(str(exc))
    attempts = prefix / 'attempts'
    if attempts.is_symlink():
        sys.exit('ATTEMPTS_CONFLICT: linked attempt storage')
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S')
    attempt = attempts / ('install-' + stamp + '-' + uuid.uuid4().hex[:8])
    attempt.mkdir(parents=True)
    record = dict(state='RUNNING', manifest_url=args.manifest_url, source_url=args.source_url,
                  expected_sha256=args.source_sha256, prefix=str(prefix), bin_dir=str(args.bin_dir))
    save(attempt / 'manifest.json', record)
    try:
        if args.manifest_url:
            read_manifest(args, attempt, record)
        source = checked_source(attempt, record)
        # The kernel releases the advisory lock on exit, including a crash.
        # Respect the directory lock used by older installers.
        with (prefix / '.manager.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError('INSTALL_LOCKED: another installer is active') from None
            if (prefix / '.install-lock').exists():
                raise RuntimeError('INSTALL_LOCKED: inspect legacy installer lock')
            activate(prefix, args.bin_dir, source, record)
    except BaseException as exc:
        record.update(state='FAIL', reason=str(exc) or type(exc).__name__)
        print(record['reason'], file=sys.stderr)
    finally:
        save(attempt / 'result.json', record)
        print('Evidence: ' + str(attempt))
    if record['state'] != 'PASS':
        return 1
    print('Installed manager: ' + record['command'])
    print('Next: add ' + str(args.bin_dir) + ' to PATH, then run ' + COMMAND + ' doctor')
    return 0


sys.exit(main())
PY
